"""
agents/research_agent.py

ResearchAgent:
- Accepts normalized legs (bus/train/flight) and hotels.
- Produces:
  * time_optimized: single best leg (fastest) + suggested hotel (not included in totals)
  * cost_efficient: single best leg (cheapest) + suggested hotel (not included in totals)
  * grouped_options: dict mapping mode -> list of normalized legs (each with price/duration/departure)
  * highlights: keys 'time_choice' and 'cost_choice' referencing the chosen leg IDs

Notes:
- Uses deterministic heuristics by default.
- LLM-based selection can be plugged in later (keeps placeholder).
"""

from typing import List, Dict, Any, Optional
import os
import json
import uuid

from utils.itinerary_formatter import format_itinerary_text, format_grouped_options_text

# Try optionally using the new OpenAI client — not required for fallback behavior
try:
    from openai import OpenAI as OpenAIClient  # if installed
    OPENAI_CLIENT_AVAIL = True
except Exception:
    OPENAI_CLIENT_AVAIL = False


def _assign_ids(legs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ensure each leg has a stable id (UUID or provided)."""
    out = []
    for l in legs:
        copy = dict(l)
        if not copy.get("id"):
            copy["id"] = str(uuid.uuid4())
        out.append(copy)
    return out


class ResearchAgent:
    def __init__(self, use_llm: bool = False, model: Optional[str] = None):
        # enable LLM only if user requested + client available + key present
        self.use_llm = bool(use_llm and OPENAI_CLIENT_AVAIL and os.getenv("OPENAI_API_KEY"))
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o")
        self.client = None
        if self.use_llm:
            try:
                self.client = OpenAIClient(api_key=os.getenv("OPENAI_API_KEY"))
            except Exception:
                self.client = None
                self.use_llm = False

    # ---------- helpers ----------
    @staticmethod
    def _group_by_mode(legs: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for l in legs:
            mode = (l.get("mode") or "other").lower()
            grouped.setdefault(mode, []).append(l)
        return grouped

    @staticmethod
    def _best_fast(legs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        # prefer legs with duration_minutes, then fallback to cost_in_inr
        legs_with_dur = [l for l in legs if l.get("duration_minutes") is not None]
        if legs_with_dur:
            return min(legs_with_dur, key=lambda x: x["duration_minutes"])
        legs_with_cost = [l for l in legs if l.get("cost_in_inr") is not None]
        if legs_with_cost:
            return min(legs_with_cost, key=lambda x: x["cost_in_inr"])
        if legs:
            return legs[0]
        return None

    @staticmethod
    def _best_cheap(legs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        legs_with_cost = [l for l in legs if l.get("cost_in_inr") is not None]
        if legs_with_cost:
            return min(legs_with_cost, key=lambda x: x["cost_in_inr"])
        legs_with_dur = [l for l in legs if l.get("duration_minutes") is not None]
        if legs_with_dur:
            return min(legs_with_dur, key=lambda x: x["duration_minutes"])
        if legs:
            return legs[0]
        return None

    @staticmethod
    def _suggest_hotel_for_time(hotels: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Suggest a hotel that balances cost with convenience for time-optimized itinerary"""
        if not hotels:
            return None
        # Sort by a combination of cost and some quality metric
        hotels_with_cost = [h for h in hotels if h.get("cost_in_inr") is not None]
        if hotels_with_cost:
            # For time-optimized, we might want a slightly more expensive but better located hotel
            return min(hotels_with_cost, key=lambda x: x["cost_in_inr"])
        return hotels[0] if hotels else None

    @staticmethod
    def _suggest_hotel_for_cost(hotels: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Suggest the cheapest hotel for cost-efficient itinerary"""
        if not hotels:
            return None
        hotels_with_cost = [h for h in hotels if h.get("cost_in_inr") is not None]
        if hotels_with_cost:
            return min(hotels_with_cost, key=lambda x: x["cost_in_inr"])
        return hotels[0] if hotels else None

    # ---------- main algorithms ----------
    def _deterministic_plan(self, legs: List[Dict[str, Any]], hotels: List[Dict[str, Any]]) -> Dict[str, Any]:
        legs = _assign_ids(legs)
        grouped = self._group_by_mode(legs)

        # Best overall across all modes
        best_fast = self._best_fast(legs)
        best_cheap = self._best_cheap(legs)
        suggested_hotel_time = self._suggest_hotel_for_time(hotels)
        suggested_hotel_cost = self._suggest_hotel_for_cost(hotels)

        # Calculate total costs properly
        def calculate_total_cost(leg, hotel):
            leg_cost = 0
            if leg:
                # Try to get cost_in_inr first, then fallback to cost_amount with currency conversion
                leg_cost = leg.get("cost_in_inr") or 0
                if leg_cost == 0 and leg.get("cost_amount") is not None:
                    amount = leg.get("cost_amount")
                    currency = leg.get("cost_currency", "").lower()
                    if currency in ["inr", "₹"]:
                        leg_cost = amount
                    elif currency in ["usd", "$"]:
                        leg_cost = amount * 83  # Approximate USD to INR conversion
                    elif currency in ["eur", "€"]:
                        leg_cost = amount * 90  # Approximate EUR to INR conversion
            
            hotel_cost = 0
            if hotel:
                # Try to get cost_in_inr first, then fallback to cost_amount with currency conversion
                hotel_cost = hotel.get("cost_in_inr") or 0
                if hotel_cost == 0 and hotel.get("cost_amount") is not None:
                    amount = hotel.get("cost_amount")
                    currency = hotel.get("cost_currency", "").lower()
                    if currency in ["inr", "₹"]:
                        hotel_cost = amount
                    elif currency in ["usd", "$"]:
                        hotel_cost = amount * 83  # Approximate USD to INR conversion
                    elif currency in ["eur", "€"]:
                        hotel_cost = amount * 90  # Approximate EUR to INR conversion
            
            return leg_cost + hotel_cost

        # Build output structure
        time_item = {
            "leg": best_fast,
            "hotel": suggested_hotel_time,
            "total_cost_in_inr": calculate_total_cost(best_fast, suggested_hotel_time),
            "total_travel_minutes": (best_fast.get("duration_minutes") if best_fast else 0),
        }
        cost_item = {
            "leg": best_cheap,
            "hotel": suggested_hotel_cost,
            "total_cost_in_inr": calculate_total_cost(best_cheap, suggested_hotel_cost),
            "total_travel_minutes": (best_cheap.get("duration_minutes") if best_cheap else 0),
        }

        highlights = {
            "time_choice": best_fast.get("id") if best_fast else None,
            "cost_choice": best_cheap.get("id") if best_cheap else None
        }

        # Also prepare per-mode sorted lists (cheapest first)
        per_mode_sorted: Dict[str, List[Dict[str, Any]]] = {}
        for mode, items in grouped.items():
            per_mode_sorted[mode] = sorted(items, key=lambda x: (x.get("cost_in_inr") is None and x.get("cost_amount") is None, 
                                                               x.get("cost_in_inr") or x.get("cost_amount") or float("inf")))

        return {
            "time_optimized": time_item,
            "cost_efficient": cost_item,
            "grouped_options": per_mode_sorted,
            "highlights": highlights,
        }

    # placeholder for LLM-based planner (keeps deterministic fallback)
    def _llm_plan(self, legs: List[Dict[str, Any]], hotels: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Use LLM to create differentiated time-optimized and cost-efficient itineraries"""
        if not self.client:
            # Fallback to deterministic if LLM not available
            return self._deterministic_plan(legs, hotels)
        
        # Prepare data for LLM
        legs_data = []
        for leg in legs:
            leg_copy = leg.copy()
            # Remove any non-serializable data
            leg_copy.pop("id", None)
            legs_data.append(leg_copy)
            
        hotels_data = []
        for hotel in hotels:
            hotel_copy = hotel.copy()
            hotels_data.append(hotel_copy)
        
        prompt = f"""You are a travel planning expert. Given multiple transportation options and hotel options, 
create two distinct itineraries:

1. Cost-Optimized Itinerary: Select the most economical combination of travel and accommodation
2. Time-Optimized Itinerary: Select the fastest combination of travel and accommodation

Transportation Options:
{json.dumps(legs_data, indent=2, ensure_ascii=False)}

Hotel Options:
{json.dumps(hotels_data, indent=2, ensure_ascii=False)}

Return ONLY a JSON object with this exact structure:
{{
  "time_optimized": {{
    "leg": {{transportation leg object}},
    "hotel": {{hotel object}} or null,
    "total_cost_in_inr": number,
    "total_travel_minutes": number,
    "summary": "Explanation of why this combination was chosen for speed"
  }},
  "cost_efficient": {{
    "leg": {{transportation leg object}},
    "hotel": {{hotel object}} or null,
    "total_cost_in_inr": number,
    "total_travel_minutes": number,
    "summary": "Explanation of why this combination was chosen for cost"
  }}
}}

Important:
- For time_optimized, prioritize the fastest travel option and a reasonably priced hotel
- For cost_efficient, prioritize the cheapest travel option and the most economical hotel
- Calculate total_cost_in_inr as the sum of travel and hotel costs
- Calculate total_travel_minutes as the travel duration
- Provide clear explanations in the summary field
- Return ONLY valid JSON, no other text
"""

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are a precise travel planning expert that returns only valid JSON."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=2000
            )
            
            result_text = response.choices[0].message.content.strip()
            
            # Extract JSON if it's wrapped in code
            if result_text.startswith("```json"):
                result_text = result_text[7:]
            if result_text.endswith("```"):
                result_text = result_text[:-3]
                
            result = json.loads(result_text)
            
            # Assign IDs to the selected legs
            time_leg = result.get("time_optimized", {}).get("leg")
            cost_leg = result.get("cost_efficient", {}).get("leg")
            
            if time_leg and not time_leg.get("id"):
                time_leg["id"] = str(uuid.uuid4())
            if cost_leg and not cost_leg.get("id"):
                cost_leg["id"] = str(uuid.uuid4())
            
            # Add IDs to highlights
            result["highlights"] = {
                "time_choice": time_leg.get("id") if time_leg else None,
                "cost_choice": cost_leg.get("id") if cost_leg else None
            }
            
            return result
            
        except Exception as e:
            print(f"LLM planning failed: {e}")
            # Fallback to deterministic
            return self._deterministic_plan(legs, hotels)

    # ---------- public API ----------
    def plan(self, legs: List[Dict[str, Any]], hotels: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not legs:
            return {"time_optimized": {}, "cost_efficient": {}, "grouped_options": {}, "highlights": {}}

        if self.use_llm:
            out = self._llm_plan(legs, hotels)
        else:
            out = self._deterministic_plan(legs, hotels)

        # Ensure we have the required structure even if LLM failed
        if "time_optimized" not in out:
            out["time_optimized"] = {}
        if "cost_efficient" not in out:
            out["cost_efficient"] = {}
        if "highlights" not in out:
            out["highlights"] = {}
        if "grouped_options" not in out:
            out["grouped_options"] = {}

        # Add human-readable summaries if not provided by LLM
        if "summary" not in out["time_optimized"]:
            out["time_optimized"]["summary"] = format_itinerary_text(out["time_optimized"])
        if "summary" not in out["cost_efficient"]:
            out["cost_efficient"]["summary"] = format_itinerary_text(out["cost_efficient"])
            
        # Add grouped options text
        out["grouped_options_text"] = format_grouped_options_text(out["grouped_options"], out["highlights"])
        return out


def save_itineraries(output: Dict[str, Any], *, origin: str, destination: str) -> str:
    """Save itineraries JSON to outputs/ with a timestamped filename and return the path."""
    from datetime import datetime as _dt
    os.makedirs("outputs", exist_ok=True)
    ts = _dt.utcnow().strftime("%Y%m%d_%H%M%S")
    path = os.path.join("outputs", f"itineraries_{origin}_{destination}_{ts}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)
    return path