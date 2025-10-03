"""
utils/itinerary_formatter.py

Formatting helpers:
- format_leg_text: readable single leg
- format_hotel_text: readable hotel suggestion
- format_itinerary_text: summary for one itinerary
- format_grouped_options_text: human-readable grouped list by mode with highlights
"""

from typing import Dict, Any, Optional

# ---------------- single items ----------------
def format_leg_text(leg: Optional[Dict[str, Any]]) -> str:
    if not leg:
        return "No travel leg selected."
    mode = (leg.get("mode") or "").title()
    origin = leg.get("origin") or "?"
    destination = leg.get("destination") or "?"
    # Simplify destination name - extract just the city name
    destination = simplify_location_name(destination)
    dep = leg.get("departure_time") or leg.get("departure_time_raw") or "N/A"
    dur = leg.get("duration_minutes")
    dur_text = f"{dur} mins" if dur is not None else (leg.get("duration") or "unknown")
    amt = leg.get("cost_amount")
    cur = leg.get("cost_currency") or ""
    cost_in_inr = leg.get("cost_in_inr")
    cost_text = f"{amt} {cur}" if amt is not None else "unknown"
    inr_text = f"(~{cost_in_inr} INR)" if cost_in_inr is not None else ""
    return f"{mode} from {origin} to {destination} | Departs: {dep} | Duration: {dur_text} | Cost: {cost_text} {inr_text}"

def format_hotel_text(hotel: Optional[Dict[str, Any]]) -> str:
    if not hotel:
        return "Hotel suggestion: (not available)"
    name = hotel.get("hotel_name") or hotel.get("name") or "Unknown Hotel"
    # Simplify hotel location name
    location = hotel.get("location", "")
    location = simplify_location_name(location)
    amt = hotel.get("cost_amount")
    cur = hotel.get("cost_currency") or ""
    cost_in_inr = hotel.get("cost_in_inr")
    amt_text = f"{amt} {cur}" if amt is not None else "unknown"
    inr_text = f"(~{cost_in_inr} INR)" if cost_in_inr is not None else ""
    return f"Hotel suggestion: {name} in {location} | Cost per night: {amt_text} {inr_text}"

def format_itinerary_text(itinerary: Optional[Dict[str, Any]]) -> str:
    if not itinerary:
        return "No itinerary available."
    
    leg = itinerary.get("leg")
    hotel = itinerary.get("hotel")
    total_cost = itinerary.get("total_cost_in_inr")
    total_time = itinerary.get("total_travel_minutes")
    
    lines = []
    lines.append("=== ITINERARY RECOMMENDATION ===")
    
    if leg:
        lines.append("")
        lines.append("🚂 TRAVEL DETAILS:")
        lines.append("  " + format_leg_text(leg))
    
    if hotel:
        lines.append("")
        lines.append("🏨 ACCOMMODATION:")
        lines.append("  " + format_hotel_text(hotel))
    
    # Add explanation for the choice
    if leg:
        mode = (leg.get("mode") or "").title()
        if "time" in (itinerary.get("summary", "") or "").lower() or "fastest" in (itinerary.get("summary", "") or "").lower():
            lines.append("")
            lines.append("💡 REASON FOR SELECTION:")
            lines.append(f"  This {mode} option was selected as the fastest available travel choice.")
        elif "cost" in (itinerary.get("summary", "") or "").lower() or "cheapest" in (itinerary.get("summary", "") or "").lower():
            lines.append("")
            lines.append("💡 REASON FOR SELECTION:")
            lines.append(f"  This {mode} option was selected as the most cost-effective travel choice.")
        else:
            lines.append("")
            lines.append("💡 REASON FOR SELECTION:")
            lines.append(f"  This {mode} option was selected based on optimal balance of time and cost.")
    
    # Add totals
    parts = []
    if total_cost is not None:
        parts.append(f"Total estimated cost: ~{total_cost} INR")
    if total_time is not None:
        parts.append(f"Total travel time: {total_time} minutes")
    if parts:
        lines.append("")
        lines.append("📊 SUMMARY:")
        lines.append("  " + " | ".join(parts))
    
    lines.append("")
    lines.append("=" * 40)
    return "\n".join(lines)

# ---------------- grouped options ----------------
def format_option_line(item: Dict[str, Any], chosen_id: Optional[str]) -> str:
    """
    Format a single option line. Mark if it's chosen.
    """
    marker = " "  # default
    if chosen_id and item.get("id") == chosen_id:
        marker = "*"
    mode = (item.get("mode") or "").upper()
    dep = item.get("departure_time") or item.get("departure_time_raw") or "N/A"
    dur = item.get("duration_minutes")
    dur_text = f"{dur}m" if dur is not None else (item.get("duration") or "unknown")
    amt = item.get("cost_amount")
    cur = item.get("cost_currency") or ""
    inr = item.get("cost_in_inr")
    amt_text = f"{amt} {cur}" if amt is not None else "unknown"
    inr_text = f"(~{inr} INR)" if inr is not None else ""
    src = item.get("source") or ""
    return f"{marker} {mode} | Departs: {dep} | Duration: {dur_text} | Cost: {amt_text} {inr_text} | Provider: {src}"

def format_grouped_options_text(grouped: Dict[str, Any], highlights: Dict[str, Any]) -> str:
    """
    Build a text block listing all options grouped by mode, marking:
      * the time choice with 'T' or '*' (we use '*' as marker above),
      * the cost choice similarly (same marker if same).
    We will mark chosen entries with '*'.
    """
    if not grouped:
        return "No transport options available."

    time_choice_id = highlights.get("time_choice")
    cost_choice_id = highlights.get("cost_choice")

    lines = []
    lines.append("=== ALL AVAILABLE OPTIONS ===")
    lines.append("")
    
    for mode, items in grouped.items():
        lines.append(f"🚆 {mode.title()} Options ({len(items)} available):")
        for it in items:
            line = format_option_line(it, time_choice_id if it.get("id") == time_choice_id else (cost_choice_id if it.get("id") == cost_choice_id else None))
            # If it's both time and cost choice, mark clearly
            if time_choice_id and cost_choice_id and it.get("id") == time_choice_id and it.get("id") == cost_choice_id:
                line = line.replace("*", "★ BEST CHOICE (fastest & cheapest)", 1)
            elif time_choice_id and it.get("id") == time_choice_id:
                line = line.replace("*", "★ FASTEST OPTION", 1)
            elif cost_choice_id and it.get("id") == cost_choice_id:
                line = line.replace("*", "★ MOST AFFORDABLE", 1)
            lines.append("  " + line)
        lines.append("")  # blank line between modes
    
    lines.append("Legend:")
    lines.append("  ★ FASTEST OPTION - Selected for time-optimized itinerary")
    lines.append("  ★ MOST AFFORDABLE - Selected for cost-efficient itinerary")
    lines.append("  ★ BEST CHOICE - Optimal balance of speed and cost")
    
    lines.append("=" * 40)
    return "\n".join(lines).strip()

# ---------------- helper functions ----------------
def simplify_location_name(location: str) -> str:
    """
    Simplify complex location names to extract just the city name.
    Handles cases like:
    "Pune International Airport, New Airport Rd, Pune International Airport Area, Lohegaon, Pune, Maharashtra 411032, India"
    Should return: "Pune"
    """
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
