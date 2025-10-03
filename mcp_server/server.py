from fastapi import FastAPI, Query
from typing import Any
from mcp_server.serpapi_client import SerpApiClient
from utils.llm_utils import call_llm
from utils.web_scraper import WebScraper
import os
import asyncio

app = FastAPI(title="MCP Server for Trip Planner")

# Initialize web scraper
web_scraper = WebScraper()

def _create_enhanced_prompt(service: str, raw_data: Any, from_location: str, to_location: str, date: str, web_data: list = None) -> str:
    """Create an enhanced prompt with web data context"""
    # Create web data context if available
    web_context = ""
    if web_data:
        web_context = "\nWeb search results:\n"
        for i, site in enumerate(web_data):
            if "error" not in site:
                web_context += f"{i+1}. {site.get('title', 'N/A')}: {site.get('content', 'N/A')[:300]}...\n"
    
    prompts = {
        "bus": f"""You are a travel data formatter. Structure the following bus data into a JSON list of entries.
Each entry must have these exact fields:
- route: string showing origin to destination (e.g., "{from_location} to {to_location}")
- departure_time: string with departure time in HH:MM format (e.g., "08:30")
- duration: string with travel duration (e.g., "4h 30m", "6 hours")
- cost: string with price/cost in local currency (e.g., "₹850", "₹1200")
- details: string with any additional relevant information
- source: string with source/provider name if available
- url: string with booking URL if available

Raw data to structure: {raw_data}

{web_context}

Return ONLY valid JSON array. If no data, return empty array []. Ensure all data is realistic and dynamic, not static/fictional.
Example format:
[
  {{
    "route": "{from_location} to {to_location}",
    "departure_time": "08:30",
    "duration": "4h 30m",
    "cost": "₹850",
    "details": "AC Volvo, WiFi, Reclining seats",
    "source": "RedBus",
    "url": "https://redbus.in"
  }}
]""",
        
        "train": f"""You are a travel data formatter. Structure the following train data into a JSON list of entries.
Each entry must have these exact fields:
- route: string showing origin to destination (e.g., "{from_location} to {to_location}")
- departure_time: string with departure time in HH:MM format (e.g., "06:45")
- duration: string with travel duration (e.g., "12h 15m", "14 hours")
- cost: string with price/cost in local currency for different classes (e.g., "₹450" for Sleeper, "₹1200" for AC 3 Tier)
- details: string with any additional relevant information like train type, class
- source: string with source/provider name if available
- url: string with booking URL if available

Raw data to structure: {raw_data}

{web_context}

Return ONLY valid JSON array. If no data, return empty array []. Ensure all data is realistic and dynamic, not static/fictional.
Example format:
[
  {{
    "route": "{from_location} to {to_location}",
    "departure_time": "06:45",
    "duration": "12h 15m",
    "cost": "₹450",
    "details": "Express - Sleeper Class",
    "source": "IRCTC",
    "url": "https://irctc.co.in"
  }}
]""",
        
        "flight": f"""You are a travel data formatter. Structure the following flight data into a JSON list of entries.
Each entry must have these exact fields:
- route: string showing origin to destination (e.g., "{from_location} to {to_location}")
- departure_time: string with departure time in HH:MM format (e.g., "09:15")
- duration: string with flight duration (e.g., "1h 45m", "2 hours 10 minutes")
- cost: string with price/cost in local currency (e.g., "₹3500", "₹4200", "₹5800")
- details: string with any additional relevant information like airline, stops
- source: string with source/provider name if available
- url: string with booking URL if available

Raw data to structure: {raw_data}

{web_context}

Return ONLY valid JSON array. If no data, return empty array []. Ensure all data is realistic and dynamic, not static/fictional.
Example format:
[
  {{
    "route": "{from_location} to {to_location}",
    "departure_time": "09:15",
    "duration": "1h 45m",
    "cost": "₹3500",
    "details": "IndiGo - Non-stop",
    "source": "MakeMyTrip",
    "url": "https://makemytrip.com"
  }}
]""",
        
        "hotel": f"""You are a travel data formatter. Structure the following hotel data into a JSON list of entries.
Each entry must have these exact fields:
- name: string with hotel name
- location: string with hotel location (e.g., "{to_location}")
- cost_per_night: string with price per night in local currency (e.g., "₹4500", "₹6500")
- details: string with any additional relevant information like rating, amenities
- source: string with source/provider name if available
- url: string with booking URL if available

Raw data to structure: {raw_data}

{web_context}

Return ONLY valid JSON array. If no data, return empty array []. Ensure all data is realistic and dynamic, not static/fictional.
Example format:
[
  {{
    "name": "Taj Hotel",
    "location": "{to_location}",
    "cost_per_night": "₹8500",
    "details": "5-star, Pool, Spa, Free WiFi",
    "source": "MakeMyTrip",
    "url": "https://makemytrip.com"
  }}
]"""
    }
    
    return prompts.get(service, f"Structure this {service} data: {raw_data}")

# Note: use explicit query params for GET endpoints: from_location, to_location, date
@app.get("/api/bus")
async def get_bus_details(from_location: str = Query(...), to_location: str = Query(...), date: str = Query(...)) -> Any:
    try:
        async with SerpApiClient() as serpapi:
            raw_data = await serpapi.fetch_bus_data(from_location, to_location, date)
    except Exception as e:
        print(f"SerpAPI bus search failed: {e}")
        raw_data = []
        
    # Enhance with web scraping if data is poor
    web_data = []
    if not raw_data or (isinstance(raw_data, list) and len(raw_data) < 2):
        try:
            web_data = await web_scraper.search_and_scrape(
                f"bus from {from_location} to {to_location} {date}", 
                num_results=2
            )
        except Exception as e:
            print(f"Web scraping failed for bus: {e}")
    
    prompt = _create_enhanced_prompt("bus", raw_data, from_location, to_location, date, web_data)
    try:
        structured = await call_llm(prompt)
        result = structured.get('result', [])
        # Ensure we return a list even if LLM returns something else
        return result if isinstance(result, list) else []
    except Exception as e:
        print(f"LLM processing failed for bus: {e}")
        # Return empty list as fallback
        return []

@app.get("/api/train")
async def get_train_details(from_location: str = Query(...), to_location: str = Query(...), date: str = Query(...)) -> Any:
    try:
        async with SerpApiClient() as serpapi:
            raw_data = await serpapi.fetch_train_data(from_location, to_location, date)
    except Exception as e:
        print(f"SerpAPI train search failed: {e}")
        raw_data = []
        
    # Enhance with web scraping if data is poor
    web_data = []
    if not raw_data or (isinstance(raw_data, list) and len(raw_data) < 2):
        try:
            web_data = await web_scraper.search_and_scrape(
                f"train from {from_location} to {to_location} {date}", 
                num_results=2
            )
        except Exception as e:
            print(f"Web scraping failed for train: {e}")
    
    prompt = _create_enhanced_prompt("train", raw_data, from_location, to_location, date, web_data)
    try:
        structured = await call_llm(prompt)
        result = structured.get('result', [])
        # Ensure we return a list even if LLM returns something else
        return result if isinstance(result, list) else []
    except Exception as e:
        print(f"LLM processing failed for train: {e}")
        # Return empty list as fallback
        return []

@app.get("/api/flight")
async def get_flight_details(from_location: str = Query(...), to_location: str = Query(...), date: str = Query(...)) -> Any:
    try:
        async with SerpApiClient() as serpapi:
            raw_data = await serpapi.fetch_flight_data(from_location, to_location, date)
    except Exception as e:
        print(f"SerpAPI flight search failed: {e}")
        raw_data = []
        
    # Enhance with web scraping if data is poor
    web_data = []
    if not raw_data or (isinstance(raw_data, list) and len(raw_data) < 2):
        try:
            web_data = await web_scraper.search_and_scrape(
                f"flight from {from_location} to {to_location} {date}", 
                num_results=2
            )
        except Exception as e:
            print(f"Web scraping failed for flight: {e}")
    
    prompt = _create_enhanced_prompt("flight", raw_data, from_location, to_location, date, web_data)
    try:
        structured = await call_llm(prompt)
        result = structured.get('result', [])
        # Ensure we return a list even if LLM returns something else
        return result if isinstance(result, list) else []
    except Exception as e:
        print(f"LLM processing failed for flight: {e}")
        # Return empty list as fallback
        return []

@app.get("/api/hotel")
async def get_hotel_details(to_location: str = Query(...), date: str = Query(...)) -> Any:
    try:
        async with SerpApiClient() as serpapi:
            raw_data = await serpapi.fetch_hotel_data(to_location, date)
    except Exception as e:
        print(f"SerpAPI hotel search failed: {e}")
        raw_data = []
        
    # Enhance with web scraping if data is poor
    web_data = []
    if not raw_data or (isinstance(raw_data, list) and len(raw_data) < 2):
        try:
            # Special handling for Pune airport and other locations
            search_query = to_location
            if "pune" in to_location.lower() and ("airport" in to_location.lower() or "lohegaon" in to_location.lower()):
                search_query = "Pune Airport hotels"
            elif "hotel" not in to_location.lower() and "resort" not in to_location.lower():
                # Make search more specific for general locations
                search_query = f"best hotels in {to_location}"
            
            # Try multiple search queries if the first one doesn't work well
            search_queries = [
                f"hotels in {search_query} {date}",
                f"best hotels in {search_query}",
                f"{search_query} hotel booking"
            ]
            
            for query in search_queries:
                web_data = await web_scraper.search_and_scrape(query, num_results=2)
                # If we got good data, break
                if web_data and len([w for w in web_data if "error" not in w]) > 0:
                    break
                # Small delay between queries
                await asyncio.sleep(0.5)
                
        except Exception as e:
            print(f"Web scraping failed for hotel: {e}")
    
    prompt = _create_enhanced_prompt("hotel", raw_data, "", to_location, date, web_data)
    try:
        structured = await call_llm(prompt)
        result = structured.get('result', [])
        # Ensure we return a list even if LLM returns something else
        return result if isinstance(result, list) else []
    except Exception as e:
        print(f"LLM processing failed for hotel: {e}")
        # Return empty list as fallback
        return []