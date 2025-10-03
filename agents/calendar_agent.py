"""
CalendarAgent
- fetches upcoming Google Calendar events for the NEXT 7 DAYS
- asks the LLM to extract destination + date in STRICT JSON:
    { "destination": "CityName", "date": "YYYY-MM-DD" }
- returns a tuple: (destination: str, date: str)
"""

from googleapiclient.discovery import Resource
from utils.llm_utils import call_llm
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Tuple, Any, Optional, Dict

class CalendarAgent:
    def __init__(self, calendar_service: Resource, calendar_id: str = 'primary', lookahead_days: int = 7):
        """
        :param calendar_service: googleapiclient discovery service for calendar
        :param calendar_id: calendar id to query (default 'primary')
        :param lookahead_days: how many days into the future to fetch events
        """
        self.calendar_service = calendar_service
        self.calendar_id = calendar_id
        self.lookahead_days = int(lookahead_days)

    async def _fetch_upcoming_events(self) -> Any:
        """
        Perform blocking calendar API call in thread executor and return raw events list.
        """
        now_utc = datetime.now(timezone.utc)
        time_min = now_utc.isoformat()
        time_max = (now_utc + timedelta(days=self.lookahead_days)).isoformat()

        loop = asyncio.get_running_loop()

        def blocking_call():
            return self.calendar_service.events().list(
                calendarId=self.calendar_id,
                timeMin=time_min,
                timeMax=time_max,
                maxResults=50,
                singleEvents=True,
                orderBy='startTime'
            ).execute()

        events_resp = await loop.run_in_executor(None, blocking_call)
        return events_resp.get('items', [])

    def _normalize_llm_response(self, resp: Any) -> Tuple[str, str]:
        """
        Normalize the LLM response to extract destination and date.
        Accepts:
            - dict (already parsed JSON)
            - {'result': ...}
            - raw string (attempt json.loads or extract JSON snippet)
        Returns (destination, date) or ("", "") if not found.
        """
        # If it's a dict and contains destination/date directly
        if isinstance(resp, dict):
            # support cases where LLM returned parsed JSON or wrapped under 'result'
            if 'destination' in resp or 'date' in resp:
                dest = str(resp.get('destination', '') or '')
                date = str(resp.get('date', '') or '')
                return dest, date
            if 'result' in resp:
                inner = resp.get('result')
                return self._normalize_llm_response(inner)

        # If resp is already a string, try parse JSON
        if isinstance(resp, str):
            text = resp.strip()
            # Try strict json parse
            try:
                parsed = json.loads(text)
                return self._normalize_llm_response(parsed)
            except Exception:
                # Try to extract first JSON object in text
                m = re.search(r"(\{[\s\S]*?\})", text)
                if m:
                    try:
                        parsed = json.loads(m.group(1))
                        return self._normalize_llm_response(parsed)
                    except Exception:
                        pass

        # If resp is a list or other, fail gracefully
        return "", ""

    async def execute(self) -> Tuple[str, str]:
        """
        Main execution:
        1) fetch upcoming events in next `lookahead_days`
        2) try heuristic extraction (location/summary) without LLM
        3) if heuristic fails, send events JSON to LLM and ask for strict JSON with destination/date
        4) normalize and return (destination, date) or ("", "") if none
        """
        try:
            items = await self._fetch_upcoming_events()
        except Exception as e:
            # on any fetch error return empty result
            print("CalendarAgent: failed to fetch events:", e)
            return "", ""

        if not items:
            return "", ""

        # ---------- Heuristic fallback (no LLM required) ----------
        def pick_date(ev):
            start = ev.get("start", {})
            # dateTime or date
            dt = start.get("dateTime") or start.get("date") or ""
            m = re.match(r"(\d{4}-\d{2}-\d{2})", str(dt))
            return m.group(1) if m else ""

        def extract_city_name(location):
            """Extract just the city name from a potentially long location string"""
            if not location:
                return location
            # If it's already a simple name, return as is
            if "," not in location:
                return location.strip()
            
            # Split by commas and look for the city name
            parts = [part.strip() for part in location.split(",")]
            
            # Common patterns for city names in Indian context
            indian_cities = [
                "Mumbai", "Delhi", "Bangalore", "Hyderabad", "Ahmedabad", "Chennai", "Kolkata", 
                "Surat", "Pune", "Jaipur", "Lucknow", "Kanpur", "Nagpur", "Indore", "Thane", 
                "Bhopal", "Visakhapatnam", "Patna", "Vadodara", "Ghaziabad", "Ludhiana", 
                "Agra", "Nashik", "Faridabad", "Meerut", "Rajkot", "Kalyan", "Varanasi"
            ]
            
            # Look for known city names in the parts
            for city in indian_cities:
                for part in parts:
                    # Check if the part contains the city name (case insensitive)
                    if city.lower() in part.lower():
                        return city
            
            # If no known city found, try to identify the city part
            # Usually it's one of the last few parts before state/zip/country
            # Remove common non-city parts
            filtered_parts = []
            skip_keywords = ["airport", "area", "road", "rd", "nagar", "colony", "sector", 
                             "maharashtra", "karnataka", "tamil nadu", "delhi", "up", "india",
                             "international", "domestic", "terminal", "building", "complex"]
            
            for part in parts:
                # Skip if it contains any of the skip keywords
                skip = False
                for keyword in skip_keywords:
                    if keyword.lower() in part.lower():
                        skip = True
                        break
                if not skip and len(part) > 1:  # Skip single characters
                    filtered_parts.append(part)
            
            # If we have filtered parts, return the last one (usually the city)
            if filtered_parts:
                # If the last part looks like a postal code or state, try the one before it
                last_part = filtered_parts[-1].lower()
                if any(char.isdigit() for char in last_part) or last_part in ["maharashtra", "karnataka", "tamil nadu", "delhi", "up"]:
                    if len(filtered_parts) >= 2:
                        return filtered_parts[-2]
                return filtered_parts[-1]
            
            # Fallback: return the first part if it doesn't contain skip keywords
            for part in parts:
                skip = False
                for keyword in skip_keywords:
                    if keyword.lower() in part.lower():
                        skip = True
                        break
                if not skip:
                    return part
            
            # Final fallback: return the original location
            return location

        # Prefer events that have a 'location' field
        for ev in items:
            loc = (ev.get("location") or "").strip()
            if loc:
                # Extract just the city name
                city_name = extract_city_name(loc)
                d = pick_date(ev)
                if d:
                    return city_name, d

        # Otherwise, try to extract a destination from the summary (e.g., "Trip: Indore -> Bhopal")
        for ev in items:
            summary = (ev.get("summary") or "").strip()
            if summary:
                # patterns: "A -> B", "to B", "Trip to B"
                m = re.search(r"->\s*([A-Za-z\s]+)$", summary)
                candidate = None
                if m:
                    candidate = m.group(1).strip()
                else:
                    m2 = re.search(r"to\s+([A-Za-z\s]+)$", summary, flags=re.IGNORECASE)
                    if m2:
                        candidate = m2.group(1).strip()
                if candidate:
                    d = pick_date(ev)
                    if d:
                        return candidate, d

        # Prepare prompt: ask for strict JSON only
        prompt = (
            "You are a precise JSON-only parser. Given the following list of upcoming Google Calendar events (JSON):\n\n"
            f"{items}\n\n"
            "Identify if any of these events represent a trip or travel invitation. "
            "If yes, return STRICT JSON only with the fields:\n"
            '{ "destination": "CityName", "date": "YYYY-MM-DD" }\n'
            "IMPORTANT: The destination should be ONLY the city name (e.g., 'Pune', 'Mumbai'), "
            "NOT the full address or airport name. Extract just the city name from locations like "
            "'Pune International Airport, New Airport Rd, Pune International Airport Area, Lohegaon, Pune, Maharashtra 411032, India' "
            "-> should be extracted as 'Pune'.\n"
            "The date should be the travel start date (YYYY-MM-DD). "
            "If there is no trip event, return { \"destination\": \"\", \"date\": \"\" }."
        )

        try:
            llm_resp = await call_llm(prompt)
        except Exception as e:
            print("CalendarAgent: LLM call failed:", e)
            return "", ""

        dest, date = self._normalize_llm_response(llm_resp)
        # final normalization: ensure date is YYYY-MM-DD if present (trim time)
        if date:
            # sometimes LLM returns full ISO datetime; extract date part
            date = date.strip()
            m = re.match(r"(\d{4}-\d{2}-\d{2})", date)
            if m:
                date = m.group(1)
            else:
                # fallback: leave as-is
                pass

        return dest or "", date or ""


# -------- Convenience wrapper for Streamlit/main usage --------
def get_upcoming_trip(calendar_id: Optional[str] = None, lookahead_days: Optional[int] = None) -> Optional[Dict[str, str]]:
    """
    Synchronous helper that initializes Google Calendar service and runs the agent
    to extract destination and date from upcoming events.

    Returns a dict: {"destination": str, "date": "YYYY-MM-DD"} or None if not found.

    Note: Base/origin location should be provided by the user in the UI; we do not
    infer origin from the calendar.
    """
    try:
        from config.gcloud_config import get_calendar_service
        service = get_calendar_service()
    except Exception as e:
        print("get_upcoming_trip: failed to initialize calendar service:", e)
        return None

    cal_id = calendar_id or 'primary'
    days = int(lookahead_days or 7)

    agent = CalendarAgent(service, calendar_id=cal_id, lookahead_days=days)
    try:
        dest, date = asyncio.run(agent.execute())
    except RuntimeError:
        # If already in event loop (e.g., certain environments), fallback to new loop
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            dest, date = loop.run_until_complete(agent.execute())
        finally:
            loop.close()
    except Exception as e:
        print("get_upcoming_trip: execution failed:", e)
        return None

    if dest and date:
        return {"destination": dest, "date": date}
    return None