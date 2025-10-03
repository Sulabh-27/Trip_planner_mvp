import os
import json
import asyncio
from datetime import datetime
import streamlit as st

from config.gcloud_config import get_calendar_service
from agents.calendar_agent import get_upcoming_trip
from agents.data_fetch_agent import DataFetchAgent
from agents.research_agent import ResearchAgent, save_itineraries
from generate_itinerary import build_itinerary_async
from utils.llm_utils import call_llm

# -----------------------------
# Streamlit Config
# -----------------------------
st.set_page_config(
    page_title="Trip Planner MVP",
    page_icon="🧳",
    layout="wide"
)

st.title("🧳 AI Trip Planner Agent")

# -----------------------------
# Step 1: Google Auth
# -----------------------------
st.header("Step 1: Google Authentication")

if "auth_done" not in st.session_state:
    st.session_state["auth_done"] = False

if st.button("🔑 Authenticate with Google"):
    try:
        service = get_calendar_service()
        st.session_state["auth_done"] = True
        st.success("✅ Google Authentication Successful!")
    except Exception as e:
        st.error(f"Google Auth Failed: {e}")

# -----------------------------
# Step 2: Fetch Calendar
# -----------------------------
if st.session_state["auth_done"]:
    st.header("Step 2: Fetch Upcoming Trips from Calendar")

    if st.button("📅 Fetch Trips"):
        with st.spinner("Fetching calendar events..."):
            found = get_upcoming_trip()
        if not found:
            st.warning("⚠ No upcoming trip events found in your calendar.")
        else:
            st.success(f"📌 Trip Found: destination {found['destination']} on {found['date']}")
            st.session_state["trip"] = found

# -----------------------------
# Step 3: Base Location (User Input)
# -----------------------------
if "trip" in st.session_state:
    trip = st.session_state["trip"]
    st.header("Step 3: Confirm Your Base Location")
    base_loc = st.text_input("Enter your base location (city):", value=os.getenv("DEFAULT_BASE_LOCATION", ""))
    st.session_state["trip"]["origin"] = base_loc

# -----------------------------
# Step 4: Fetch Transport & Hotels
# -----------------------------
if "trip" in st.session_state and st.button("🔎 Fetch Travel & Stay Options"):
    with st.spinner("Fetching bus, train, flight, hotel data..."):
        t = st.session_state["trip"]
        # Build arguments for itinerary generation
        args = {"origin": t.get("origin"), "destination": t.get("destination"), "date": t.get("date"), "modes": ["bus","train","flight"]}
        result = asyncio.run(build_itinerary_async(args))
        st.session_state["options"] = result
    if result.get("error"):
        st.error(result["error"])
    else:
        st.success("✅ Options fetched successfully!")

# -----------------------------
# Step 5: Research Agent → 2 Itineraries
# -----------------------------
if "options" in st.session_state:
    st.header("Step 4: AI Itinerary Suggestions")
    data = st.session_state["options"]
    itineraries = data.get("itineraries")
    results = data.get("results")
    trip = data.get("input", {})

    if not itineraries:
        st.warning("No itineraries generated.")
    else:
        # Display transport/hotel tables
        st.subheader("Transport Options")
        cols1 = st.columns(3)
        for idx, mode in enumerate(["bus","train","flight"]):
            with cols1[idx]:
                st.caption(mode.title())
                st.dataframe(results.get(mode, []))
        st.subheader("Hotels")
        st.dataframe(results.get("hotel", []))

        # Display summaries
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("💰 Cost Optimized")
            cost_itinerary = itineraries.get("cost_efficient", {})
            st.text_area("Cost Optimized Itinerary", value=cost_itinerary.get("summary", "No cost-optimized itinerary available."), height=300, key="cost_summary")
        with col2:
            st.subheader("⏱ Time Optimized")
            time_itinerary = itineraries.get("time_optimized", {})
            st.text_area("Time Optimized Itinerary", value=time_itinerary.get("summary", "No time-optimized itinerary available."), height=300, key="time_summary")

        # Show grouped options with highlights
        st.subheader("📋 All Available Options")
        grouped_options_text = itineraries.get("grouped_options_text", "No options available.")
        st.text_area("Available Options", value=grouped_options_text, height=400, key="grouped_options")

        # Save out file (already saved by builder, but allow another save of just itineraries)
        saved_path = save_itineraries(itineraries, origin=trip.get("origin",""), destination=trip.get("destination",""))
        st.success(f"✅ Saved itinerary JSON: {saved_path}")

        # Download button
        st.download_button(
            label="⬇ Download Itineraries JSON",
            data=json.dumps(itineraries, indent=2, ensure_ascii=False),
            file_name="trip_itineraries.json",
            mime="application/json"
        )

        # -----------------------------
        # Optional: AI Insights (LLM)
        # -----------------------------
        st.markdown("---")
        st.subheader("🤖 AI Insights (optional)")
        enable_ai = st.checkbox("Enable AI insights (requires OPENAI_API_KEY)", value=False)

        with st.expander("Preferences (optional)"):
            colp1, colp2, colp3 = st.columns(3)
            with colp1:
                max_budget = st.number_input("Max budget (INR)", min_value=0, value=0, help="0 to ignore")
            with colp2:
                max_minutes = st.number_input("Max travel time (minutes)", min_value=0, value=0, help="0 to ignore")
            with colp3:
                earliest_dep = st.text_input("Earliest departure (HH:MM)", value="")
            latest_dep = st.text_input("Latest departure (HH:MM)", value="")
            comfort = st.selectbox("Comfort preference", ["any","bus","train","flight"], index=0)

        if enable_ai and st.button("Generate AI Insights"):
            # Prepare inputs for LLM (keep compact)
            legs = []
            for m in ("bus","train","flight"):
                legs.extend(results.get(m, [])[:5])
            hotels = results.get("hotel", [])[:5]
            highlights = {
                "time_choice_id": itineraries.get("highlights", {}).get("time_choice"),
                "cost_choice_id": itineraries.get("highlights", {}).get("cost_choice"),
            }
            prefs = {
                "max_budget_in_inr": max_budget or None,
                "max_travel_minutes": max_minutes or None,
                "earliest_departure": earliest_dep or None,
                "latest_departure": latest_dep or None,
                "comfort_preference": comfort,
            }

            prompt = (
                "You are a travel planner. Given normalized legs, hotels, highlights, and user preferences, "
                "return STRICT JSON with keys: insights [str], personalized_recommendation {leg_id, hotel_name, reason}, "
                "tradeoffs [str], caveats [str], notes_for_user [str]. Keep outputs concise.\n\n"
                f"legs: {json.dumps(legs, ensure_ascii=False)}\n"
                f"hotels: {json.dumps(hotels, ensure_ascii=False)}\n"
                f"highlights: {json.dumps(highlights, ensure_ascii=False)}\n"
                f"preferences: {json.dumps(prefs, ensure_ascii=False)}\n"
            )

            try:
                ai_resp = asyncio.run(call_llm(prompt))
            except RuntimeError:
                loop = asyncio.new_event_loop()
                try:
                    asyncio.set_event_loop(loop)
                    ai_resp = loop.run_until_complete(call_llm(prompt))
                finally:
                    loop.close()
            except Exception as e:
                ai_resp = {"error": str(e)}

            # ---------- Normalize output (robust to {"result": "..."} and strings) ----------
            import json as _json

            def _parse_result(obj):
                if not isinstance(obj, dict):
                    return {}
                if {"insights","personalized_recommendation","tradeoffs","caveats","notes_for_user"}.issubset(set(obj.keys())):
                    return obj
                res = obj.get("result")
                if isinstance(res, dict):
                    return res
                if isinstance(res, str):
                    try:
                        parsed = _json.loads(res)
                        if isinstance(parsed, dict):
                            return parsed
                    except Exception:
                        return {}
                return {}

            def _coerce_list(val):
                if val is None:
                    return []
                if isinstance(val, list):
                    return [str(x) for x in val]
                if isinstance(val, str):
                    return [val]
                return [str(val)]

            parsed = _parse_result(ai_resp) if isinstance(ai_resp, dict) else {}
            insights = _coerce_list(parsed.get("insights"))
            recommendation = parsed.get("personalized_recommendation")
            recommendation = recommendation if isinstance(recommendation, dict) else {}
            tradeoffs = _coerce_list(parsed.get("tradeoffs"))
            caveats = _coerce_list(parsed.get("caveats"))
            notes = _coerce_list(parsed.get("notes_for_user"))

            st.markdown("### AI Summary")
            if insights:
                st.markdown("\n".join([f"- {i}" for i in insights]))
            else:
                st.info("No insights returned.")

            st.markdown("### Personalized Pick")
            st.json(recommendation)

            colx, coly = st.columns(2)
            with colx:
                st.markdown("#### Trade-offs")
                if tradeoffs:
                    st.markdown("\n".join([f"- {t}" for t in tradeoffs]))
                else:
                    st.write("(none)")
            with coly:
                st.markdown("#### Caveats")
                if caveats:
                    st.markdown("\n".join([f"- {c}" for c in caveats]))
                else:
                    st.write("(none)")
            if notes:
                st.markdown("#### Notes for you")
                st.markdown("\n".join([f"- {n}" for n in notes]))










# from langgraph.graph import StateGraph, END
# from typing import TypedDict
# from config.gcloud_config import setup_gcloud_auth
# from agents.calendar_agent import CalendarAgent
# from agents.user_input_agent import UserInputAgent
# from agents.data_fetch_agent import DataFetchAgent
# from agents.research_agent import ResearchAgent

# class TripState(TypedDict):
#     base_location: str
#     destination: str
#     date: str
#     travel_data: dict
#     itineraries: dict

# workflow = StateGraph(TripState)

# calendar_service = setup_gcloud_auth()
# calendar_agent = CalendarAgent(calendar_service)
# user_input_agent = UserInputAgent()
# data_fetch_agent = DataFetchAgent()
# research_agent = ResearchAgent()

# async def get_user_input(state: TripState) -> TripState:
#     state['base_location'] = await user_input_agent.execute()
#     return state

# async def get_calendar_data(state: TripState) -> TripState:
#     destination, date = await calendar_agent.execute()
#     state['destination'] = destination
#     state['date'] = date
#     return state

# async def fetch_travel_data(state: TripState) -> TripState:
#     state['travel_data'] = await data_fetch_agent.execute(
#         state['base_location'], state['destination'], state['date']
#     )
#     return state

# async def generate_itineraries(state: TripState) -> TripState:
#     state['itineraries'] = await research_agent.execute(state['travel_data'])
#     return state

# workflow.add_node("user_input", get_user_input)
# workflow.add_node("calendar_data", get_calendar_data)
# workflow.add_node("fetch_travel_data", fetch_travel_data)
# workflow.add_node("generate_itineraries", generate_itineraries)

# workflow.set_entry_point("user_input")
# workflow.add_edge("user_input", "calendar_data")
# workflow.add_edge("calendar_data", "fetch_travel_data")
# workflow.add_edge("fetch_travel_data", "generate_itineraries")
# workflow.add_edge("generate_itineraries", END)

# app = workflow.compile()

# async def main():
#     result = await app.ainvoke({"base_location": "", "destination": "", "date": "", "travel_data": {}, "itineraries": {}})
#     print("Time-Optimized Itinerary:\n", result['itineraries']['time_optimized'])
#     print("\nCost-Efficient Itinerary:\n", result['itineraries']['cost_efficient'])

# if __name__ == "__main__":
#     import asyncio
#     asyncio.run(main())
