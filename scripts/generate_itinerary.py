# import json
# import sys
# import os
# from datetime import datetime, timedelta

# # Ensure project root is in path
# sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# TRIP_RESULTS_FILE = "trip_results.json"
# ITINERARY_FILE = "trip_itinerary.json"


# def parse_time(time_str):
#     """Convert time string into datetime.time for comparison (if possible)."""
#     if not time_str:
#         return None
#     try:
#         return datetime.strptime(time_str.strip(), "%I:%M %p").time()
#     except Exception:
#         try:
#             return datetime.strptime(time_str.strip(), "%H:%M").time()
#         except Exception:
#             return None


# def parse_duration(duration_str):
#     """Convert duration like '2h 30m' into timedelta."""
#     if not duration_str:
#         return None
#     hours, minutes = 0, 0
#     try:
#         if "h" in duration_str:
#             parts = duration_str.split("h")
#             hours = int(parts[0].strip())
#             if "m" in parts[1]:
#                 minutes = int(parts[1].replace("m", "").strip())
#         elif "m" in duration_str:
#             minutes = int(duration_str.replace("m", "").strip())
#         return timedelta(hours=hours, minutes=minutes)
#     except Exception:
#         return None


# def pick_best_option(options, preference="cheapest"):
#     """Select best option from bus/train/flight based on preference."""
#     if not options:
#         return None

#     if preference == "cheapest":
#         def get_cost(opt):
#             cost_str = opt.get("cost") or opt.get("cost_per_night")
#             if not cost_str:
#                 return float("inf")
#             cost_str = cost_str.replace("₹", "").replace("$", "").replace(",", "").strip()
#             try:
#                 return float(cost_str)
#             except:
#                 return float("inf")
#         return min(options, key=get_cost)

#     elif preference == "fastest":
#         def get_duration(opt):
#             dur = parse_duration(opt.get("duration"))
#             return dur if dur else timedelta.max
#         return min(options, key=get_duration)

#     return options[0]


# def build_itinerary(results, preference="cheapest"):
#     itinerary = []

#     for trip in results:
#         route = f"{trip['from']} -> {trip['to']}"
#         date = trip["date"]

#         # Pick transport
#         bus = pick_best_option(trip.get("bus", []), preference)
#         train = pick_best_option(trip.get("train", []), preference)
#         flight = pick_best_option(trip.get("flights", []), preference)

#         # Choose the fastest overall among bus/train/flight
#         candidates = [opt for opt in [bus, train, flight] if opt]
#         chosen_transport = pick_best_option(candidates, preference)

#         # Estimate arrival time
#         dep_time = parse_time(chosen_transport.get("departure_time"))
#         duration = parse_duration(chosen_transport.get("duration"))
#         arrival_time = None
#         if dep_time and duration:
#             today = datetime.strptime(date, "%Y-%m-%d")
#             dt_dep = datetime.combine(today, dep_time)
#             dt_arr = dt_dep + duration
#             arrival_time = dt_arr.strftime("%I:%M %p")

#         # Pick hotel
#         hotel = pick_best_option(trip.get("hotels", []), preference)

#         itinerary.append({
#             "route": route,
#             "date": date,
#             "transport": chosen_transport,
#             "arrival_time": arrival_time,
#             "hotel": hotel
#         })

#     return itinerary


# def main(preference="cheapest"):
#     # Load trip results
#     with open(TRIP_RESULTS_FILE, "r", encoding="utf-8") as f:
#         results = json.load(f)

#     itinerary = build_itinerary(results, preference=preference)

#     # Save itinerary
#     with open(ITINERARY_FILE, "w", encoding="utf-8") as f:
#         json.dump(itinerary, f, indent=2, ensure_ascii=False)

#     print(f"✅ Trip itinerary saved to {ITINERARY_FILE}")


# if __name__ == "__main__":
#     # Run with: python scripts/generate_itinerary.py cheapest
#     preference = sys.argv[1] if len(sys.argv) > 1 else "cheapest"
#     main(preference)








# scripts/generate_itinerary.py
# from __future__ import annotations
# import asyncio
# import json
# import sys
# import os
# from dataclasses import dataclass, asdict
# from typing import Any, Dict, List, Optional, Tuple

# from dotenv import load_dotenv
# load_dotenv()

# # --- Project utilities (enhancements A & B) ---
# from utils.llm_fallback import cached_extract_trip_fields
# from mcp_server.serpapi_client import serpapi_search

# # ---------------------------
# # Models & helpers
# # ---------------------------

# @dataclass
# class Leg:
#     mode: str
#     origin: Optional[str]
#     destination: Optional[str]
#     departure_time: Optional[str]       # "HH:MM" 24h
#     duration_minutes: Optional[int]
#     cost_amount: Optional[float]
#     cost_currency: Optional[str]
#     raw_text: str
#     source: str

#     def sort_key(self, preference: str) -> Tuple:
#         if preference == "fastest":
#             return (
#                 self.duration_minutes if self.duration_minutes is not None else 10**12,
#                 self.cost_amount if self.cost_amount is not None else 10**12,
#             )
#         # default: cheapest
#         return (
#             self.cost_amount if self.cost_amount is not None else 10**12,
#             self.duration_minutes if self.duration_minutes is not None else 10**12,
#         )

# def _to_leg(card: Dict[str, Any], default_mode: str = "unknown") -> Leg:
#     raw = card.get("raw_text") or card.get("snippet") or card.get("html_text") or ""
#     fields = cached_extract_trip_fields(raw)

#     return Leg(
#         mode=card.get("mode") or default_mode,
#         origin=card.get("from") or card.get("origin"),
#         destination=card.get("to") or card.get("destination"),
#         departure_time=card.get("departure_time") or fields.get("departure_time_text"),
#         duration_minutes=card.get("duration_minutes") or fields.get("duration_minutes"),
#         cost_amount=card.get("cost_amount") or fields.get("cost_amount"),
#         cost_currency=card.get("cost_currency") or fields.get("cost_currency"),
#         raw_text=raw,
#         source=card.get("source") or "serpapi",
#     )

# def _coalesce_cards(cards: List[Dict[str, Any]], mode_hint: str) -> List[Leg]:
#     legs: List[Leg] = []
#     for c in cards:
#         legs.append(_to_leg(c, default_mode=c.get("mode") or mode_hint))
#     return legs

# # ---------------------------
# # SerpApi fetchers (cached)
# # ---------------------------

# async def fetch_bus_cards(query: Dict[str, Any]) -> List[Dict[str, Any]]:
#     """
#     Example engine call for buses. Adjust 'engine' and query shape as per your SerpApi usage.
#     """
#     data = await serpapi_search("google_buses", query)
#     # Different engines/regions can name the result list differently:
#     return data.get("results", []) or data.get("buses_results", []) or []

# async def fetch_train_cards(query: Dict[str, Any]) -> List[Dict[str, Any]]:
#     data = await serpapi_search("google_trains", query)
#     return data.get("results", []) or data.get("trains_results", []) or []

# async def fetch_flight_cards(query: Dict[str, Any]) -> List[Dict[str, Any]]:
#     data = await serpapi_search("google_flights", query)
#     # Flatten a bit if needed; keeping generic:
#     return data.get("results", []) or data.get("best_flights", []) or []

# # ---------------------------
# # Itinerary builder
# # ---------------------------

# async def build_itinerary_async(args: Dict[str, Any]) -> Dict[str, Any]:
#     """
#     args: {
#       origin: str,
#       destination: str,
#       date: Optional[str],    # free text allowed, e.g. "2025-10-05" or "Sunday"
#       preference: "cheapest"|"fastest"
#       modes: Optional[List[str]]  # e.g., ["bus","train","flight"]
#     }
#     """
#     origin = (args.get("origin") or "").strip()
#     destination = (args.get("destination") or "").strip()
#     date = (args.get("date") or "").strip()
#     preference = (args.get("preference") or "cheapest").lower()
#     modes = args.get("modes") or ["bus"]  # default minimal

#     if not origin or not destination:
#         raise ValueError("origin and destination are required.")

#     # Prepare queries per mode (tweak params per your SerpApi plan/engine)
#     base_params = {
#         "hl": "en",
#         "gl": "in",  # adjust for your target geography
#     }
#     legs: List[Leg] = []

#     if "bus" in modes:
#         q = {"q": f"bus {origin} to {destination} {date}".strip(), **base_params}
#         bus_cards = await fetch_bus_cards(q)
#         legs.extend(_coalesce_cards(bus_cards, mode_hint="bus"))

#     if "train" in modes:
#         q = {"q": f"train {origin} to {destination} {date}".strip(), **base_params}
#         train_cards = await fetch_train_cards(q)
#         legs.extend(_coalesce_cards(train_cards, mode_hint="train"))

#     if "flight" in modes:
#         # For flights SerpApi often wants origin/destination codes & dates—this is a generic fallback query.
#         q = {"q": f"flight {origin} to {destination} {date}".strip(), **base_params}
#         flight_cards = await fetch_flight_cards(q)
#         legs.extend(_coalesce_cards(flight_cards, mode_hint="flight"))

#     # Sort & cap
#     legs.sort(key=lambda leg: leg.sort_key(preference))
#     legs_out = [asdict(l) for l in legs[:50]]

#     return {
#         "query": {
#             "origin": origin,
#             "destination": destination,
#             "date": date or None,
#             "preference": preference,
#             "modes": modes,
#         },
#         "count": len(legs_out),
#         "legs": legs_out,
#     }

# # Backwards-compatible sync wrapper expected by older call sites
# def build_itinerary(results: Dict[str, Any], preference: str = "cheapest") -> Dict[str, Any]:
#     """
#     Accepts a loose 'results' dict to preserve older imports:
#     - results may contain origin/destination/date/modes
#     - 'preference' still honored
#     """
#     args = {
#         "origin": results.get("origin") or results.get("from") or "",
#         "destination": results.get("destination") or results.get("to") or "",
#         "date": results.get("date"),
#         "preference": preference,
#         "modes": results.get("modes") or ["bus"],
#     }
#     return asyncio.run(build_itinerary_async(args))

# # ---------------------------
# # CLI
# # ---------------------------

# HELP = """\
# Usage:
#   python scripts/generate_itinerary.py [cheapest|fastest] --origin "City A" --destination "City B" [--date "YYYY-MM-DD"] [--modes bus,train,flight]

# Alternatively, pipe minimal JSON on stdin (keys: origin, destination, date, modes) and pass preference as argv[1]:
#   echo '{"origin":"Bengaluru","destination":"Hyderabad","date":"2025-10-05","modes":["bus","train"]}' | python scripts/generate_itinerary.py cheapest
# """

# def _parse_cli(argv: List[str]) -> Tuple[str, Dict[str, Any]]:
#     # Very lightweight parser to keep dependencies minimal
#     preference = (argv[1] if len(argv) > 1 and not argv[1].startswith("--") else "cheapest").lower()
#     origin = None
#     destination = None
#     date = None
#     modes: Optional[List[str]] = None

#     it = iter(argv[1:])  # skip script name
#     for token in it:
#         if token in ("cheapest", "fastest"):
#             # already grabbed as preference, skip
#             continue
#         if token == "--origin":
#             origin = next(it, None)
#         elif token == "--destination":
#             destination = next(it, None)
#         elif token == "--date":
#             date = next(it, None)
#         elif token == "--modes":
#             raw = next(it, "")
#             modes = [m.strip().lower() for m in raw.split(",") if m.strip()]
#         elif token in ("-h", "--help"):
#             print(HELP)
#             sys.exit(0)

#     # If stdin has JSON, allow that to fill gaps
#     stdin_obj: Dict[str, Any] = {}
#     if not sys.stdin.isatty():
#         try:
#             stdin_obj = json.loads(sys.stdin.read() or "{}")
#         except Exception:
#             stdin_obj = {}

#     origin = (origin or stdin_obj.get("origin") or stdin_obj.get("from") or "").strip()
#     destination = (destination or stdin_obj.get("destination") or stdin_obj.get("to") or "").strip()
#     date = (date or stdin_obj.get("date") or "").strip() or None
#     modes = modes or stdin_obj.get("modes") or ["bus"]

#     args = {
#         "origin": origin,
#         "destination": destination,
#         "date": date,
#         "modes": modes,
#         "preference": preference,
#     }
#     return preference, args

# def main():
#     if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
#         print(HELP)
#         return

#     preference, args = _parse_cli(sys.argv)
#     if not args["origin"] or not args["destination"]:
#         print("Error: --origin and --destination are required.\n", file=sys.stderr)
#         print(HELP)
#         sys.exit(2)

#     itinerary = asyncio.run(build_itinerary_async(args))
#     print(json.dumps(itinerary, indent=2, ensure_ascii=False))

# if __name__ == "__main__":
#     main()










# scripts/generate_itinerary.py
from __future__ import annotations
import os, sys, asyncio, json
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple
from dotenv import load_dotenv
load_dotenv()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils.llm_fallback import cached_extract_trip_fields
from mcp_server.serpapi_client import serpapi_search

# ============================================================
# Config
# ============================================================

CITY_ALIAS_EXTRA = {
    "bengaluru": ["bengaluru", "bangalore", "blr"],
    "hyderabad": ["hyderabad", "hyd"],
    "mumbai": ["mumbai", "bombay", "bom"],
    "delhi": ["delhi", "new delhi", "ndls"],
}

MODE_KEYWORDS = {
    "bus":    ["bus", "buses", "volvo", "sleeper", "seater", "redbus", "abhibus"],
    "train":  ["train", "trains", "irctc", "express", "superfast", "rail", "railway"],
    "flight": ["flight", "flights", "airline", "airlines", "air india", "indigo", "vistara", "akasa", "airport"],
    "hotel":  ["hotel", "hotels", "stay", "room", "booking", "resort"],
}

def _aliases_for(city: str) -> List[str]:
    c = (city or "").lower().strip()
    base = [c]
    base.extend(CITY_ALIAS_EXTRA.get(c, []))
    if " " in c:
        base.append(c.split()[-1])
    return sorted(set([a for a in base if a]))

def _text_contains_any(text: str, needles: List[str]) -> bool:
    t = (text or "").lower()
    return any(n in t for n in needles if n)

def _card_is_relevant(raw_text: str, origin: str, destination: str, mode_hint: str) -> bool:
    if not raw_text:
        return False
    if mode_hint == "hotel":
        return _text_contains_any(raw_text, _aliases_for(destination))
    o_alias = _aliases_for(origin)
    d_alias = _aliases_for(destination)
    if not (_text_contains_any(raw_text, o_alias) and _text_contains_any(raw_text, d_alias)):
        return False
    mode_words = MODE_KEYWORDS.get(mode_hint, [])
    if mode_words and not _text_contains_any(raw_text, mode_words):
        return False
    return True

# ============================================================
# Models
# ============================================================

@dataclass
class Leg:
    mode: str
    origin: Optional[str]
    destination: Optional[str]
    departure_time: Optional[str]
    duration_minutes: Optional[int]
    cost_amount: Optional[float]
    cost_currency: Optional[str]
    raw_text: str
    source: str

@dataclass
class Hotel:
    location: str
    name: str
    cost_amount: Optional[float]
    cost_currency: Optional[str]
    raw_text: str
    source: str

# ============================================================
# Normalizers
# ============================================================

def normalize_leg_from_card(card: Dict[str, Any], default_mode: str, origin_ctx: str, dest_ctx: str) -> Leg:
    raw = card.get("raw_text") or card.get("snippet") or card.get("description") or ""
    fields = cached_extract_trip_fields(raw)
    dep = card.get("departure_time") or fields.get("departure_time_text")
    dur = card.get("duration_minutes") or fields.get("duration_minutes")
    amt = card.get("cost_amount") or fields.get("cost_amount")
    cur = card.get("cost_currency") or fields.get("cost_currency")
    return Leg(
        mode=(card.get("mode") or default_mode).lower(),
        origin=card.get("from") or origin_ctx,
        destination=card.get("to") or dest_ctx,
        departure_time=dep if dep else None,
        duration_minutes=dur,
        cost_amount=amt,
        cost_currency=cur,
        raw_text=raw,
        source=card.get("source") or "serpapi",
    )

def normalize_hotel_from_card(card: Dict[str, Any], destination: str) -> Hotel:
    raw = card.get("raw_text") or card.get("snippet") or card.get("description") or ""
    fields = cached_extract_trip_fields(raw)
    amt = card.get("cost_amount") or fields.get("cost_amount")
    cur = card.get("cost_currency") or fields.get("cost_currency")
    return Hotel(
        location=destination,
        name=card.get("title") or fields.get("hotel_name") or "Unknown Hotel",
        cost_amount=amt,
        cost_currency=cur,
        raw_text=raw,
        source=card.get("source") or "serpapi",
    )

# ============================================================
# Google → cards
# ============================================================

def _google_to_cards(data: dict, mode_hint: str, origin: str, destination: str) -> List[Dict[str, Any]]:
    cards: List[Dict[str, Any]] = []
    org = data.get("organic_results", []) or []
    for item in org:
        title = item.get("title") or ""
        snippet = item.get("snippet") or ""
        raw_text = " ".join(s for s in [title, snippet] if s).strip()
        if not _card_is_relevant(raw_text, origin, destination, mode_hint):
            continue
        cards.append({
            "mode": mode_hint,
            "title": title,
            "raw_text": raw_text,
            "source": f"serpapi:google:{mode_hint}",
        })
    return cards

# ============================================================
# Fetchers
# ============================================================

async def fetch_bus_cards(query, origin, destination):
    try:
        data = await serpapi_search("google", query)
        return _google_to_cards(data, "bus", origin, destination) or []
    except Exception as e:
        print("[WARN] bus fetch failed:", e)
        return []

async def fetch_train_cards(query, origin, destination):
    try:
        data = await serpapi_search("google", query)
        return _google_to_cards(data, "train", origin, destination) or []
    except Exception as e:
        print("[WARN] train fetch failed:", e)
        return []

async def fetch_flight_cards(query, origin, destination):
    try:
        data = await serpapi_search("google", query)
        return _google_to_cards(data, "flight", origin, destination) or []
    except Exception as e:
        print("[WARN] flight fetch failed:", e)
        return []

async def fetch_hotel_cards(query, destination):
    try:
        data = await serpapi_search("google", query)
        return _google_to_cards(data, "hotel", destination, destination) or []
    except Exception as e:
        print("[WARN] hotel fetch failed:", e)
        return []

# ============================================================
# Itinerary builder
# ============================================================

async def build_itinerary_async(args: Dict[str, Any]) -> Dict[str, Any]:
    origin = (args.get("origin") or "").strip()
    destination = (args.get("destination") or "").strip()
    date = (args.get("date") or "").strip()
    preference = (args.get("preference") or "cheapest").lower()
    modes = args.get("modes") or ["bus"]

    base_params = {"hl": "en", "gl": "in"}
    legs, hotels = [], []

    if "bus" in modes:
        q = {"q": f"bus {origin} to {destination} {date}".strip(), **base_params}
        bus_cards = await fetch_bus_cards(q, origin, destination)
        legs.extend(normalize_leg_from_card(c, "bus", origin, destination) for c in bus_cards)

    if "train" in modes:
        q = {"q": f"train {origin} to {destination} {date}".strip(), **base_params}
        train_cards = await fetch_train_cards(q, origin, destination)
        legs.extend(normalize_leg_from_card(c, "train", origin, destination) for c in train_cards)

    if "flight" in modes:
        q = {"q": f"flight {origin} to {destination} {date}".strip(), **base_params}
        flight_cards = await fetch_flight_cards(q, origin, destination)
        legs.extend(normalize_leg_from_card(c, "flight", origin, destination) for c in flight_cards)

    if "hotel" in modes:
        q = {"q": f"hotels {destination} {date}".strip(), **base_params}
        hotel_cards = await fetch_hotel_cards(q, destination)
        hotels.extend(normalize_hotel_from_card(c, destination) for c in hotel_cards)

    return {
        "query": args,
        "legs": [asdict(l) for l in legs[:50]],
        "hotels": [asdict(h) for h in hotels[:20]],
    }

# ============================================================
# CLI
# ============================================================

def _parse_cli(argv: List[str]):
    preference = (argv[1] if len(argv) > 1 and not argv[1].startswith("--") else "cheapest").lower()
    origin, destination, date, modes = None, None, None, None
    it = iter(argv[1:])
    for token in it:
        if token in ("cheapest", "fastest"):
            continue
        if token == "--origin":
            origin = next(it, None)
        elif token == "--destination":
            destination = next(it, None)
        elif token == "--date":
            date = next(it, None)
        elif token == "--modes":
            raw = next(it, "")
            modes = [m.strip().lower() for m in raw.split(",") if m.strip()]
    return preference, {
        "origin": origin or "",
        "destination": destination or "",
        "date": date,
        "modes": modes or ["bus"],
        "preference": preference,
    }

def main():
    preference, args = _parse_cli(sys.argv)
    itinerary = asyncio.run(build_itinerary_async(args))

    # ---- Print a summary to console
    print("\n============================================")
    print(f"🗺  Itinerary for {args['origin']} → {args['destination']} ({args.get('date')})")
    print(f"Preference: {args['preference']}")
    print("============================================\n")

    # Transport legs (bus/train/flight)
    if itinerary["legs"]:
        print(f"🚍🚆✈  Found {len(itinerary['legs'])} transport options:\n")
        for i, leg in enumerate(itinerary["legs"][:5], 1):  # preview only first 5
            cost = f"{leg['cost_currency']}{leg['cost_amount']}" if leg['cost_amount'] else "N/A"
            url = leg.get("source", "N/A")
            print(f"  {i}. [{leg['mode'].upper()}] {leg['origin']} → {leg['destination']} | "
                  f"Dep: {leg['departure_time'] or 'N/A'} | "
                  f"Dur: {leg['duration_minutes'] or 'N/A'} min | "
                  f"Cost: {cost}")
            print(f"      🔗 {url}")
    else:
        print("⚠ No transport options found")

    # Hotels
    if itinerary.get("hotels"):
        print(f"\n🏨 Found {len(itinerary['hotels'])} hotels:\n")
        for i, hotel in enumerate(itinerary["hotels"][:5], 1):  # preview only first 5
            cost = f"{hotel['cost_currency']}{hotel['cost_amount']}" if hotel['cost_amount'] else "N/A"
            url = hotel.get("source", "N/A")
            print(f"  {i}. {hotel['name']} ({hotel['location']}) | Cost per night: {cost}")
            print(f"      🔗 {url}")
    else:
        print("\n⚠ No hotels found")

    # ---- Always save to file
    out_dir = os.path.join(ROOT, "outputs")
    os.makedirs(out_dir, exist_ok=True)
    file_name = f"itinerary_{args['origin'].replace(' ','')}_{args['destination'].replace(' ','')}.json"
    out_path = os.path.join(out_dir, file_name)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(itinerary, f, indent=2, ensure_ascii=False)

    print(f"\n✅ Full itinerary saved to: {out_path}")

if __name__ == "__main__":
    main()












# #!/usr/bin/env python3
# """
# scripts/generate_itinerary.py

# Fetch travel legs (bus/train/flight) + hotel options via MCP,
# normalize cost/duration/departure, dedupe/filter/sort, and output.

# Usage:
#   python scripts/generate_itinerary.py cheapest --origin "Bengaluru" --destination "Hyderabad" --date "2025-10-05" --output cleaned.json

# Environment:
#   MCP_BASE_URL   - base url for MCP server (default http://localhost:8000)
#   INR_TO_INR     - currency conversion (default 1.0)
#   USD_TO_INR     - USD -> INR rate (default 83.0)
#   EUR_TO_INR     - EUR -> INR rate (default 90.0)
#   GBP_TO_INR     - GBP -> INR rate (default 104.0)
# """

# from __future__ import annotations
# import os
# import sys
# import re
# import json
# import argparse
# import asyncio
# from typing import Any, Dict, List, Optional, Tuple
# from urllib.parse import urlencode

# try:
#     from dotenv import load_dotenv
#     load_dotenv()
# except Exception:
#     pass

# import aiohttp

# # ----- Config via env -----
# MCP_BASE_URL = os.getenv("MCP_BASE_URL", "http://localhost:8000")
# DEFAULT_TIMEOUT = int(os.getenv("MCP_TIMEOUT_SECONDS", "30"))

# CURRENCY_RATES = {
#     "INR": float(os.getenv("INR_TO_INR", "1.0")),
#     "USD": float(os.getenv("USD_TO_INR", "83.0")),
#     "EUR": float(os.getenv("EUR_TO_INR", "90.0")),
#     "GBP": float(os.getenv("GBP_TO_INR", "104.0")),
# }

# CURRENCY_TOKEN_MAP = {
#     "$": "USD", "USD": "USD",
#     "₹": "INR", "INR": "INR", "Rs": "INR", "Rs.": "INR",
#     "€": "EUR", "EUR": "EUR",
#     "£": "GBP", "GBP": "GBP",
# }

# # ----- Utilities -----
# def parse_cost_amount_and_currency(s: Optional[str]) -> Tuple[Optional[float], Optional[str]]:
#     if not s:
#         return None, None
#     txt = str(s).replace("\u00A0", " ").replace(",", "").strip()
#     # common patterns: "$123", "₹ 123", "123 INR", "Rs.123"
#     m = re.search(r"(?P<sym>[\$\₹£€]|Rs\.?|USD|INR|EUR|GBP)?\s*(?P<amt>[0-9]+(?:\.[0-9]+)?)", txt, flags=re.I)
#     if not m:
#         return None, None
#     amt = float(m.group("amt"))
#     sym = m.group("sym") or ""
#     sym = sym.strip()
#     cur = None
#     if sym:
#         key = sym.upper()
#         # map some variants
#         cur = CURRENCY_TOKEN_MAP.get(key, CURRENCY_TOKEN_MAP.get(sym, None))
#     return amt, cur

# def convert_to_inr(amount: Optional[float], currency: Optional[str]) -> Optional[float]:
#     if amount is None:
#         return None
#     if not currency:
#         # assume INR if not given
#         return float(amount)
#     rate = CURRENCY_RATES.get(currency.upper())
#     if rate is None:
#         return float(amount)
#     return float(amount * rate)

# def parse_duration_to_minutes(s: Optional[str]) -> Optional[int]:
#     if not s:
#         return None
#     s0 = str(s)
#     # patterns: "3h 30m", "3h", "210 mins", "3:30"
#     m = re.search(r"(?:(\d+)\s*h(?:ours?)?)\s*(?:(\d+)\s*m(?:in(?:utes?)?)?)?", s0, flags=re.I)
#     if m and (m.group(1) or m.group(2)):
#         h = int(m.group(1) or 0)
#         mm = int(m.group(2) or 0)
#         return h*60 + mm
#     m2 = re.search(r"(\d+)\s*m(?:ins?|inutes?)", s0, flags=re.I)
#     if m2:
#         return int(m2.group(1))
#     m3 = re.search(r"(\d{1,2}):(\d{2})", s0)
#     if m3:
#         return int(m3.group(1))*60 + int(m3.group(2))
#     return None

# # ----- MCP fetching -----
# async def fetch_service(session: aiohttp.ClientSession, endpoint: str, params: Dict[str, str]):
#     url = f"{MCP_BASE_URL.rstrip('/')}/{endpoint.lstrip('/')}"
#     # keep debug friendly printing
#     print(f"[fetch] {url}?{urlencode(params)}")
#     try:
#         async with session.get(url, params=params, timeout=DEFAULT_TIMEOUT) as resp:
#             text = await resp.text()
#             try:
#                 return json.loads(text)
#             except Exception:
#                 return {"raw_text": text}
#     except Exception as e:
#         return {"error": str(e)}

# async def fetch_all_modes(origin: str, destination: str, date: str, modes: List[str]):
#     tasks = []
#     async with aiohttp.ClientSession() as session:
#         for mode in modes:
#             m = mode.lower().strip()
#             if m in ("bus","train","flight"):
#                 tasks.append((m, fetch_service(session, f"api/{m}", {"from": origin, "to": destination, "date": date})))
#             elif m == "hotel":
#                 # hotel endpoint uses different param names in MCP server earlier
#                 tasks.append((m, fetch_service(session, "api/hotel", {"to_location": destination, "date": date})))
#             else:
#                 print(f"[warn] unknown mode {m}, skipping")
#         results = {}
#         for mode, coro in tasks:
#             results[mode] = await coro
#         return results

# # ----- Normalizers -----
# def normalize_leg(mode: str, raw: Dict[str, Any], origin: str, destination: str, date: str) -> Dict[str, Any]:
#     # raw is expected as dict from MCP server item
#     amount, cur = None, None
#     # fields that may contain cost
#     for k in ("cost","price","fare","amount","cost_per_night","rate"):
#         if isinstance(raw.get(k), (str,int,float)):
#             amount, cur = parse_cost_amount_and_currency(raw.get(k))
#             if amount is not None:
#                 break
#     if amount is None:
#         # try raw_text
#         amount, cur = parse_cost_amount_and_currency(raw.get("raw_text") or str(raw))

#     cost_in_inr = convert_to_inr(amount, cur or "INR") if amount is not None else None

#     return {
#         "mode": mode,
#         "origin": origin,
#         "destination": destination,
#         "date": date,
#         "departure_time": raw.get("departure_time") or raw.get("dep") or raw.get("dep_time"),
#         "duration": raw.get("duration") or raw.get("time"),
#         "duration_minutes": parse_duration_to_minutes(raw.get("duration") or raw.get("time") or ""),
#         "cost_amount": amount,
#         "cost_currency": cur or (None if amount is None else "INR"),
#         "cost_in_inr": cost_in_inr,
#         "raw": raw,
#         "raw_text": raw.get("raw_text") or str(raw),
#         "source": raw.get("source") or raw.get("url") or raw.get("link"),
#     }

# def normalize_hotel(raw: Dict[str, Any], destination: str, date: str) -> Dict[str, Any]:
#     amount, cur = None, None
#     for k in ("cost_per_night","price","cost","rate","amount"):
#         if isinstance(raw.get(k), (str,int,float)):
#             amount, cur = parse_cost_amount_and_currency(raw.get(k))
#             if amount is not None:
#                 break
#     if amount is None:
#         amount, cur = parse_cost_amount_and_currency(raw.get("raw_text") or str(raw))
#     cost_in_inr = convert_to_inr(amount, cur or "INR") if amount is not None else None

#     return {
#         "mode": "hotel",
#         "location": destination,
#         "date": date,
#         "hotel_name": raw.get("hotel_name") or raw.get("name"),
#         "cost_amount": amount,
#         "cost_currency": cur or (None if amount is None else "INR"),
#         "cost_in_inr": cost_in_inr,
#         "raw": raw,
#         "raw_text": raw.get("raw_text") or str(raw),
#         "source": raw.get("source") or raw.get("url") or raw.get("link"),
#     }

# # ----- Sorting helpers -----
# def sort_by_preference(legs: List[Dict[str, Any]], preference: str) -> List[Dict[str, Any]]:
#     if preference == "cheapest":
#         return sorted(legs, key=lambda x: (x.get("cost_in_inr") is None, x.get("cost_in_inr") or 10**12))
#     if preference == "fastest":
#         return sorted(legs, key=lambda x: (x.get("duration_minutes") is None, x.get("duration_minutes") or 10**12))
#     # balanced: mix cost and time
#     return sorted(legs, key=lambda x: ((x.get("cost_in_inr") or 10**12) * 0.6 + (x.get("duration_minutes") or 10**12) * 0.4))

# # ----- Orchestration -----
# async def run(origin: str, destination: str, date: str, modes: List[str], preference: str, output: str):
#     results = await fetch_all_modes(origin, destination, date, modes)
#     legs: List[Dict[str, Any]] = []
#     hotels: List[Dict[str, Any]] = []

#     for mode, raw_data in results.items():
#         if not raw_data:
#             continue
#         # normal MCP returns list or dict; try several shapes
#         items = []
#         if isinstance(raw_data, list):
#             items = raw_data
#         elif isinstance(raw_data, dict):
#             # if dict contains list under 'result' or 'items'
#             if isinstance(raw_data.get("result"), list):
#                 items = raw_data["result"]
#             elif isinstance(raw_data.get("items"), list):
#                 items = raw_data["items"]
#             else:
#                 # single-item dict
#                 # sometimes MCP returns a single object (like search result), still handle it
#                 # attempt to extract nested lists, otherwise treat the dict as single item
#                 found_list = None
#                 for v in raw_data.values():
#                     if isinstance(v, list):
#                         found_list = v
#                         break
#                 if found_list is not None:
#                     items = found_list
#                 else:
#                     # single object
#                     items = [raw_data]
#         else:
#             # unknown format: wrap as single raw item
#             items = [{"raw_text": str(raw_data)}]

#         for item in items:
#             if mode == "hotel":
#                 hotels.append(normalize_hotel(item, destination, date))
#             else:
#                 legs.append(normalize_leg(mode, item, origin, destination, date))

#     legs_sorted = sort_by_preference(legs, preference)

#     out = {
#         "query": {"origin": origin, "destination": destination, "date": date, "preference": preference, "modes": modes},
#         "legs": legs_sorted,
#         "hotels": hotels
#     }

#     with open(output, "w", encoding="utf-8") as f:
#         json.dump(out, f, indent=2, ensure_ascii=False)

#     print(f"Wrote cleaned itinerary to {output}")
#     print(f"Found {len(legs_sorted)} legs and {len(hotels)} hotels")

# def main(argv):
#     p = argparse.ArgumentParser(description="Fetch & normalize travel legs + hotels from MCP server")
#     p.add_argument("preference", choices=["cheapest","fastest","balanced"])
#     p.add_argument("--origin", required=True)
#     p.add_argument("--destination", required=True)
#     p.add_argument("--date", required=True, help="YYYY-MM-DD")
#     p.add_argument("--modes", default="bus,train,flight,hotel", help="Comma-separated modes; include 'hotel' to fetch hotels")
#     p.add_argument("--output", default="cleaned.json")
#     args = p.parse_args(argv)

#     modes = [m.strip().lower() for m in args.modes.split(",") if m.strip()]
#     asyncio.run(run(args.origin, args.destination, args.date, modes, args.preference, args.output))

# if __name__ == "__main__":
#     main(sys.argv[1:])








# import json
# import os

# INPUT_FILE = "trip_results.json"
# OUTPUT_FILE = "itinerary.json"


# def pick_best_transport(options, mode):
#     if not options:
#         return None

#     # Filter out entries missing operator/airline/train
#     options = [o for o in options if any(o.get(k) for k in ("operator", "airline", "train"))]

#     # Try to prefer cheapest with cost available
#     def parse_cost(c):
#         if not c:
#             return float("inf")
#         c = c.replace(",", "")
#         digits = "".join(ch for ch in c if (ch.isdigit() or ch == "."))
#         try:
#             return float(digits)
#         except:
#             return float("inf")

#     options.sort(key=lambda x: parse_cost(x.get("cost")))

#     best = options[0]
#     best["mode"] = mode
#     return best


# def pick_best_hotel(options):
#     if not options:
#         return None

#     def parse_cost(c):
#         if not c:
#             return float("inf")
#         c = c.replace(",", "")
#         digits = "".join(ch for ch in c if (ch.isdigit() or ch == "."))
#         try:
#             return float(digits)
#         except:
#             return float("inf")

#     options.sort(key=lambda x: parse_cost(x.get("cost_per_night")))
#     return options[0]


# def generate_itinerary():
#     if not os.path.exists(INPUT_FILE):
#         raise FileNotFoundError(f"{INPUT_FILE} not found")

#     with open(INPUT_FILE, "r", encoding="utf-8") as f:
#         trips = json.load(f)

#     itinerary = []
#     day = 1
#     for trip in trips:
#         from_city = trip.get("from")
#         to_city = trip.get("to")
#         date = trip.get("date")

#         buses = trip.get("buses", [])
#         trains = trip.get("trains", [])
#         flights = trip.get("flights", [])
#         hotels = trip.get("hotels", [])

#         # Pick best transport with priority Flight < Train < Bus
#         transport = None
#         if flights:
#             transport = pick_best_transport(flights, "flight")
#         if not transport and trains:
#             transport = pick_best_transport(trains, "train")
#         if not transport and buses:
#             transport = pick_best_transport(buses, "bus")

#         # Pick best hotel
#         hotel = pick_best_hotel(hotels)

#         itinerary.append({
#             "day": day,
#             "from": from_city,
#             "to": to_city,
#             "date": date,
#             "transport": transport,
#             "hotel": hotel,
#         })

#         day += 1

#     with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
#         json.dump(itinerary, f, indent=2, ensure_ascii=False)

#     print(f"✅ Itinerary saved to {OUTPUT_FILE}")


# if __name__ == "__main__":
#     generate_itinerary()


