"""
generate_itinerary.py

Entry points:
- build_itinerary_async(args: dict) -> dict
- build_itinerary(args: dict) -> dict

Args schema:
{
  "origin": str,
  "destination": str,
  "date": "YYYY-MM-DD",
  "preference": "cheapest"|"fastest"|None,
  "modes": ["bus","train","flight"] | None
}

Behavior:
- Uses agents.data_fetch_agent.DataFetchAgent to fetch/normalize results
- Uses agents.research_agent.ResearchAgent to produce two itineraries
- Saves JSON to outputs/ with timestamped filename
"""

from __future__ import annotations
import os
import json
from datetime import datetime
from typing import Dict, Any, Optional, List

from agents.data_fetch_agent import DataFetchAgent
from agents.research_agent import ResearchAgent


def _timestamp() -> str:
    return datetime.utcnow().strftime("%Y%m%d_%H%M%S")


async def build_itinerary_async(args: Dict[str, Any]) -> Dict[str, Any]:
    origin = args.get("origin") or ""
    destination = args.get("destination") or ""
    date = args.get("date") or ""
    modes: Optional[List[str]] = args.get("modes")

    if not origin or not destination or not date:
        return {"error": "origin, destination, and date are required"}

    fetcher = DataFetchAgent()
    results = await fetcher.execute(origin, destination, date)

    # Optionally filter by modes
    filtered = {
        "bus": results.get("bus", []) if (not modes or "bus" in modes) else [],
        "train": results.get("train", []) if (not modes or "train" in modes) else [],
        "flight": results.get("flight", []) if (not modes or "flight" in modes) else [],
        "hotel": results.get("hotel", []),
        "raw": results.get("raw", {}),
    }

    # Merge legs across modes for research agent
    legs = []
    for m in ("bus", "train", "flight"):
        for item in filtered.get(m, []):
            legs.append(item)

    researcher = ResearchAgent()
    itineraries = researcher.plan(legs, filtered.get("hotel", []))

    output = {
        "input": {"origin": origin, "destination": destination, "date": date, "modes": modes},
        "results": filtered,
        "itineraries": itineraries,
        "generated_at": datetime.utcnow().isoformat(),
    }

    os.makedirs("outputs", exist_ok=True)
    fname = f"outputs/itinerary_{origin}_{destination}_{_timestamp()}.json"
    with open(fname, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)
    output["output_file"] = fname
    return output


def build_itinerary(args: Dict[str, Any]) -> Dict[str, Any]:
    import asyncio
    try:
        return asyncio.run(build_itinerary_async(args))
    except RuntimeError:
        # If already in an event loop
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            return loop.run_until_complete(build_itinerary_async(args))
        finally:
            loop.close()


if __name__ == "__main__":
    # Allow CLI usage: python generate_itinerary.py
    import argparse
    parser = argparse.ArgumentParser(description="Generate itineraries")
    parser.add_argument("origin")
    parser.add_argument("destination")
    parser.add_argument("date")
    parser.add_argument("--modes", nargs="*", default=None, help="Subset of modes: bus train flight")
    args_ns = parser.parse_args()
    result = build_itinerary({
        "origin": args_ns.origin,
        "destination": args_ns.destination,
        "date": args_ns.date,
        "modes": args_ns.modes,
    })
    print(json.dumps(result, indent=2, ensure_ascii=False))


