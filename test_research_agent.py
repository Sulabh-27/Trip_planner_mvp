#!/usr/bin/env python3
"""
Test script for the ResearchAgent
"""

import asyncio
from agents.research_agent import ResearchAgent

# Sample test data
test_legs = [
    {
        "origin": "Indore",
        "destination": "Pune",
        "mode": "bus",
        "departure_time": "08:30",
        "duration_minutes": 270,
        "cost_amount": 850,
        "cost_currency": "INR",
        "cost_in_inr": 850,
        "source": "RedBus"
    },
    {
        "origin": "Indore",
        "destination": "Pune",
        "mode": "train",
        "departure_time": "06:45",
        "duration_minutes": 720,
        "cost_amount": 450,
        "cost_currency": "INR",
        "cost_in_inr": 450,
        "source": "IRCTC"
    },
    {
        "origin": "Indore",
        "destination": "Pune",
        "mode": "flight",
        "departure_time": "09:15",
        "duration_minutes": 90,
        "cost_amount": 3500,
        "cost_currency": "INR",
        "cost_in_inr": 3500,
        "source": "MakeMyTrip"
    }
]

test_hotels = [
    {
        "name": "Taj Hotel",
        "location": "Pune",
        "cost_amount": 8500,
        "cost_currency": "INR",
        "cost_in_inr": 8500,
        "source": "MakeMyTrip"
    },
    {
        "name": "Budget Inn",
        "location": "Pune",
        "cost_amount": 2500,
        "cost_currency": "INR",
        "cost_in_inr": 2500,
        "source": "Booking.com"
    }
]

async def test_research_agent():
    print("Testing ResearchAgent...")
    
    # Test deterministic planning
    agent = ResearchAgent(use_llm=False)
    result = agent.plan(test_legs, test_hotels)
    
    print("\n=== Time Optimized Itinerary ===")
    time_itin = result.get("time_optimized", {})
    print(f"Leg: {time_itin.get('leg', {}).get('mode', 'N/A')}")
    print(f"Hotel: {time_itin.get('hotel', {}).get('name', 'N/A')}")
    print(f"Total Cost: ₹{time_itin.get('total_cost_in_inr', 0)}")
    print(f"Travel Time: {time_itin.get('total_travel_minutes', 0)} minutes")
    
    print("\n=== Cost Efficient Itinerary ===")
    cost_itin = result.get("cost_efficient", {})
    print(f"Leg: {cost_itin.get('leg', {}).get('mode', 'N/A')}")
    print(f"Hotel: {cost_itin.get('hotel', {}).get('name', 'N/A')}")
    print(f"Total Cost: ₹{cost_itin.get('total_cost_in_inr', 0)}")
    print(f"Travel Time: {cost_itin.get('total_travel_minutes', 0)} minutes")
    
    print("\n=== Highlights ===")
    highlights = result.get("highlights", {})
    print(f"Time Choice ID: {highlights.get('time_choice')}")
    print(f"Cost Choice ID: {highlights.get('cost_choice')}")
    
    print("\nTest completed successfully!")

if __name__ == "__main__":
    asyncio.run(test_research_agent())