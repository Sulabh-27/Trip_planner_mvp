"""
DataFetchAgent - lightweight, non-crewai version.

Provides:
    class DataFetchAgent:
        async def execute(self, base_location: str, destination: str, date: str) -> dict

Behaviour:
- Queries MCP endpoints (bus/train/flight/hotel) discovered from config.mcp_config.MCPConfig
- Returns a dict with raw data (as returned by MCP) and a structured version produced by the LLM.
"""

import asyncio
from typing import Dict, Any, List, Tuple, Optional, Set
import aiohttp
import os

from config.mcp_config import MCPConfig
from utils.llm_utils import call_llm
from utils.web_scraper import WebScraper

class DataFetchAgent:
    def __init__(self, mcp_base_url: str = None, timeout: int = 20):
        """
        :param mcp_base_url: optional override for MCP base URL (if provided, MCPConfig is ignored)
        :param timeout: per-request timeout in seconds
        """
        if mcp_base_url:
            # allow quick override (useful for tests)
            self.mcp_config = MCPConfig(base_url=mcp_base_url)
        else:
            self.mcp_config = MCPConfig()
        self.timeout = timeout
        # services to query (order matters only for logging)
        self.services = ['bus', 'train', 'flight', 'hotel']
        # Initialize web scraper
        self.web_scraper = WebScraper()

    async def _fetch_service(self, session: aiohttp.ClientSession, service: str, params: Dict[str, str]) -> Any:
        endpoint = self.mcp_config.get_endpoint(service)
        if not endpoint:
            return {"error": f"No endpoint configured for service '{service}'."}
        try:
            # For hotel service, we don't need from_location parameter
            service_params = params.copy()
            if service == "hotel":
                # Remove from_location for hotel service
                service_params.pop("from_location", None)
            
            async with session.get(endpoint, params=service_params, timeout=self.timeout) as resp:
                # try to parse JSON first; if it fails, fall back to text once
                try:
                    return await resp.json()
                except Exception:
                    try:
                        text = await resp.text()
                    except Exception:
                        text = ""
                    return {"status": resp.status, "text": text}
        except asyncio.TimeoutError:
            return {"error": f"timeout fetching {service} data"}
        except Exception as e:
            return {"error": f"error fetching {service} data: {str(e)}"}

    async def _enhance_with_llm(self, service: str, raw_data: Any, origin: str, destination: str, date: str, web_data: List[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Use LLM to enhance or restructure data when the initial response is poor quality or empty.
        """
        # If we have good data, return it as is
        if isinstance(raw_data, list) and len(raw_data) >= 3:
            return raw_data
            
        # Create web data context if available
        web_context = ""
        if web_data:
            web_context = "\nWeb search results:\n"
            for i, site in enumerate(web_data):
                if "error" not in site:
                    web_context += f"{i+1}. {site.get('title', 'N/A')}: {site.get('content', 'N/A')[:500]}...\n"
        
        # If data is empty or poor quality, use LLM to generate better structured data
        service_prompts = {
            "bus": f"""Generate realistic and dynamic bus travel options from {origin} to {destination} on {date}.
Include multiple providers with realistic prices, departure times, and durations.
{web_context}
Return a JSON array with each entry having:
- route: "{origin} to {destination}"
- departure_time: realistic departure time in HH:MM format (e.g., "08:30")
- duration: realistic travel duration in format like "4h 30m" or "6 hours"
- cost: realistic price in local currency (e.g., "₹850", "₹1200")
- details: additional information like bus type, amenities
- source: provider name (e.g., "RedBus", "MakeMyTrip", "APSRTC")
- url: placeholder URL

Return ONLY valid JSON array with 3-5 entries. Make sure all data is realistic and not static/fictional.
Example format:
[
  {{
    "route": "{origin} to {destination}",
    "departure_time": "08:30",
    "duration": "4h 30m",
    "cost": "₹850",
    "details": "AC Volvo, WiFi, Reclining seats",
    "source": "RedBus",
    "url": "https://redbus.in"
  }}
]""",
            
            "train": f"""Generate realistic and dynamic train travel options from {origin} to {destination} on {date}.
Include multiple trains with realistic prices, departure times, and durations.
{web_context}
Return a JSON array with each entry having:
- route: "{origin} to {destination}"
- departure_time: realistic departure time in HH:MM format (e.g., "06:45")
- duration: realistic travel duration in format like "12h 15m" or "14 hours"
- cost: realistic price in local currency for different classes (e.g., "₹450" for Sleeper, "₹1200" for AC 3 Tier, "₹2100" for AC 2 Tier)
- details: additional information like train type, class (e.g., "Express - Sleeper", "Shatabdi - AC Chair Car")
- source: provider name (e.g., "IRCTC", "MakeMyTrip")
- url: placeholder URL

Return ONLY valid JSON array with 3-5 entries. Make sure all data is realistic and not static/fictional.
Example format:
[
  {{
    "route": "{origin} to {destination}",
    "departure_time": "06:45",
    "duration": "12h 15m",
    "cost": "₹450",
    "details": "Express - Sleeper Class",
    "source": "IRCTC",
    "url": "https://irctc.co.in"
  }}
]""",
            
            "flight": f"""Generate realistic and dynamic flight options from {origin} to {destination} on {date}.
Include multiple flights with realistic prices, departure times, and durations.
{web_context}
Return a JSON array with each entry having:
- route: "{origin} to {destination}"
- departure_time: realistic departure time in HH:MM format (e.g., "09:15")
- duration: realistic flight duration in format like "1h 45m" or "2 hours 10 minutes"
- cost: realistic price in local currency (e.g., "₹3500", "₹4200", "₹5800")
- details: additional information like airline, stops (e.g., "IndiGo - Non-stop", "Air India - 1 stop")
- source: provider name (e.g., "MakeMyTrip", "Goibibo", "Cleartrip")
- url: placeholder URL

Return ONLY valid JSON array with 3-5 entries. Make sure all data is realistic and not static/fictional.
Example format:
[
  {{
    "route": "{origin} to {destination}",
    "departure_time": "09:15",
    "duration": "1h 45m",
    "cost": "₹3500",
    "details": "IndiGo - Non-stop",
    "source": "MakeMyTrip",
    "url": "https://makemytrip.com"
  }}
]""",
            
            "hotel": f"""Generate realistic and dynamic hotel options in {destination} for {date}.
Use the web search results below to create realistic hotel options with actual or realistic hotel names, prices, and details.
{web_context}
Return a JSON array with each entry having:
- name: realistic hotel name (use actual hotel names from web results if available)
- location: "{destination}"
- cost_per_night: realistic price in local currency (e.g., "₹4500", "₹6500", "₹2500")
- details: additional information like rating, amenities, distance from location
- source: provider name (e.g., "MakeMyTrip", "Booking.com", "Goibibo")
- url: placeholder URL

Return ONLY valid JSON array with 3-5 entries. Make sure all data is realistic and not static/fictional. If web search results mention specific hotel names, use those.
Example format:
[
  {{
    "name": "Taj Hotel",
    "location": "{destination}",
    "cost_per_night": "₹8500",
    "details": "5-star, Pool, Spa, Free WiFi",
    "source": "MakeMyTrip",
    "url": "https://makemytrip.com"
  }}
]"""
        }
        
        prompt = service_prompts.get(service, "")
        if not prompt:
            return raw_data if isinstance(raw_data, list) else []
            
        try:
            enhanced = await call_llm(prompt)
            result = enhanced.get('result', [])
            return result if isinstance(result, list) else []
        except Exception:
            # If LLM fails, return original data
            return raw_data if isinstance(raw_data, list) else []

    # ---------------- Normalization helpers ----------------
    @staticmethod
    def _parse_route(route: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
        if not route or "->" not in route:
            return None, None
        parts = [p.strip() for p in route.split("->", 1)]
        if len(parts) != 2:
            return None, None
        return parts[0] or None, parts[1] or None

    @staticmethod
    def _parse_cost(cost: Optional[str]) -> Tuple[Optional[float], Optional[str]]:
        if not cost:
            return None, None
        s = str(cost).strip()
        currency = None
        amount = None
        try:
            # Detect common symbols and formats
            if s.startswith("₹") or s.lower().startswith("inr"):
                currency = "INR"
            elif s.startswith("$") or s.lower().startswith("usd"):
                currency = "USD"
            elif s.startswith("€") or s.lower().startswith("eur"):
                currency = "EUR"
            # extract digits
            import re
            m = re.search(r"([0-9]+(?:[.,][0-9]+)?)", s.replace(",", ""))
            if m:
                amount = float(m.group(1))
        except Exception:
            return None, None
        return amount, currency

    @staticmethod
    def _parse_duration_to_minutes(text: Optional[str]) -> Optional[int]:
        if not text:
            return None
        s = text.strip().lower()
        import re
        total = 0
        # patterns like '3h 30m', '2h', '45m', '3 hours 30 minutes', '2 hrs'
        # First try to match hours and minutes separately
        h_match = re.search(r"(\d+)\s*(?:h|hours?|hrs?)", s)
        m_match = re.search(r"(\d+)\s*(?:m|minutes?|mins?)", s)
        
        if h_match:
            total += int(h_match.group(1)) * 60
        if m_match:
            total += int(m_match.group(1))
            
        # If no matches found, try to match combined format like "3h 30m"
        if total == 0:
            combined_match = re.search(r"(\d+)h\s*(\d+)m", s)
            if combined_match:
                total = int(combined_match.group(1)) * 60 + int(combined_match.group(2))
                
        if total == 0:
            return None
        return total

    @staticmethod
    def _extract_url(details: Optional[str]) -> Optional[str]:
        if not details:
            return None
        # Handle case where details might be a dict instead of a string
        if isinstance(details, dict):
            # Try to extract URL from dict values
            for value in details.values():
                if isinstance(value, str) and (value.startswith("http://") or value.startswith("https://")):
                    return value
            # If no URL found in dict values, convert to string
            details = str(details)
        elif not isinstance(details, str):
            # Convert to string if it's neither None nor string
            details = str(details)
        import re
        m = re.search(r"https?://\S+", details)
        return m.group(0) if m else None

    def _normalize_transport(self, raw_list: Any, default_origin: str, default_dest: str, date: str, mode: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if not isinstance(raw_list, list):
            return out
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            route = item.get("route")
            origin, dest = self._parse_route(route)
            if not origin:
                origin = default_origin
            if not dest:
                dest = default_dest
            dep = item.get("departure_time") or item.get("dep") or item.get("departure")
            dur_text = item.get("duration")
            duration_minutes = self._parse_duration_to_minutes(dur_text)
            cost_amount, cost_currency = self._parse_cost(item.get("cost"))
            url = item.get("url") or item.get("source") or self._extract_url(item.get("details"))
            # Convert USD to INR using proper exchange rate (approx 83)
            cost_in_inr = None
            if cost_amount is not None:
                if cost_currency in ['usd', 'USD']:
                    cost_in_inr = cost_amount * 83
                elif cost_currency in ['eur', 'EUR']:
                    cost_in_inr = cost_amount * 90
                elif cost_currency in ['inr', 'INR', '₹']:
                    cost_in_inr = cost_amount
                else:
                    # Default to INR if currency is not specified
                    cost_in_inr = cost_amount
            
            normalized = {
                "origin": origin,
                "destination": dest,
                "date": date,
                "mode": mode,
                "departure_time": dep,
                "duration_minutes": duration_minutes,
                "cost_amount": cost_amount,
                "cost_currency": cost_currency,
                "cost_in_inr": cost_in_inr,
                "url": url,
                "source": item.get("source") or None,
            }
            out.append(normalized)
        # Deduplicate by (mode, dep, duration, cost, url)
        seen: Set[Tuple] = set()
        deduped: List[Dict[str, Any]] = []
        for r in out:
            key = (r["mode"], r.get("departure_time"), r.get("duration_minutes"), r.get("cost_amount"), r.get("url"))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(r)
        # Rank: cheapest first, then fastest
        deduped.sort(key=lambda x: (
            x.get("cost_amount") is None,
            x.get("cost_amount") if x.get("cost_amount") is not None else float("inf"),
            x.get("duration_minutes") is None,
            x.get("duration_minutes") if x.get("duration_minutes") is not None else float("inf"),
        ))
        return deduped

    def _normalize_hotels(self, raw_list: Any, location: str, date: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if not isinstance(raw_list, list):
            return out
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("hotel_name")
            cost_amount, cost_currency = self._parse_cost(item.get("cost_per_night") or item.get("cost") )
            url = item.get("url") or item.get("source") or self._extract_url(item.get("details"))
            # Convert to INR if needed
            cost_in_inr = None
            if cost_amount is not None:
                if cost_currency in ['usd', 'USD']:
                    cost_in_inr = cost_amount * 83
                elif cost_currency in ['eur', 'EUR']:
                    cost_in_inr = cost_amount * 90
                elif cost_currency in ['inr', 'INR', '₹']:
                    cost_in_inr = cost_amount
                else:
                    # Default to INR if currency is not specified
                    cost_in_inr = cost_amount
            out.append({
                "name": name,
                "location": location,
                "cost_amount": cost_amount,
                "cost_currency": cost_currency,
                "cost_in_inr": cost_in_inr,
                "url": url,
                "date": date,
                "source": item.get("source") or None,
            })
        # Deduplicate by (name, cost, url)
        seen: Set[Tuple] = set()
        deduped: List[Dict[str, Any]] = []
        for r in out:
            key = (r.get("name"), r.get("cost_amount"), r.get("url"))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(r)
        # Rank: cheapest first
        deduped.sort(key=lambda x: (
            x.get("cost_amount") is None,
            x.get("cost_amount") if x.get("cost_amount") is not None else float("inf"),
        ))
        return deduped

    async def execute(self, base_location: str, destination: str, date: str) -> Dict[str, Any]:
        """
        Fetch travel/hotel raw data from MCP and normalize to strict schema.

        Returns a dict with keys:
            - bus, train, flight: List of normalized transport entries
            - hotel: List of normalized hotel entries
            - raw: original raw responses per service (for debugging)
        """
        # Common parameters for transport services
        transport_params = {
            "from_location": base_location,
            "to_location": destination,
            "date": date
        }
        
        # Parameters for hotel service (no from_location needed)
        hotel_params = {
            "to_location": destination,
            "date": date
        }

        raw_results: Dict[str, Any] = {}

        async with aiohttp.ClientSession() as session:
            # Fetch transport services
            transport_tasks = []
            transport_services = ['bus', 'train', 'flight']
            for svc in transport_services:
                transport_tasks.append(self._fetch_service(session, svc, transport_params))
            
            # Fetch hotel service
            hotel_task = self._fetch_service(session, "hotel", hotel_params)
            
            # Run all tasks concurrently
            transport_responses = await asyncio.gather(*transport_tasks, return_exceptions=True)
            hotel_response = await hotel_task

        # Collect transport results
        for svc, resp in zip(transport_services, transport_responses):
            if isinstance(resp, Exception):
                raw_results[svc] = {"error": f"Exception fetching {svc}: {str(resp)}"}
            else:
                raw_results[svc] = resp
                
        # Collect hotel result
        if isinstance(hotel_response, Exception):
            raw_results["hotel"] = {"error": f"Exception fetching hotel: {str(hotel_response)}"}
        else:
            raw_results["hotel"] = hotel_response

        # Enhance data with LLM and web scraping when needed
        enhanced_results: Dict[str, Any] = {}
        web_scraping_tasks = {}
        
        # First, collect which services need enhancement
        services_to_enhance = []
        for svc in self.services:
            raw_data = raw_results.get(svc, [])
            # Enhance if data is empty or of poor quality
            if not raw_data or (isinstance(raw_data, list) and len(raw_data) < 2):
                services_to_enhance.append(svc)
        
        # Perform web scraping for all services that need enhancement concurrently
        if services_to_enhance:
            web_scraping_tasks = {}
            for svc in services_to_enhance:
                try:
                    web_scraping_tasks[svc] = asyncio.create_task(
                        self.web_scraper.search_and_scrape(
                            f"{svc} from {base_location} to {destination} {date}", 
                            num_results=2
                        )
                    )
                except Exception as e:
                    print(f"Failed to create web scraping task for {svc}: {e}")
        
        # Process results
        for svc in self.services:
            raw_data = raw_results.get(svc, [])
            # Check if raw_data contains an error
            if isinstance(raw_data, dict) and "error" in raw_data:
                # If there's an error, try to get web data and enhance with LLM
                web_data = []
                if svc in web_scraping_tasks:
                    try:
                        web_data = await web_scraping_tasks[svc]
                    except Exception as e:
                        # If web scraping fails, continue with empty web_data
                        print(f"Web scraping failed for {svc}: {e}")
                
                enhanced_data = await self._enhance_with_llm(svc, [], base_location, destination, date, web_data)
                enhanced_results[svc] = enhanced_data
            elif not raw_data or (isinstance(raw_data, list) and len(raw_data) < 2):
                # Get web data if available
                web_data = []
                if svc in web_scraping_tasks:
                    try:
                        web_data = await web_scraping_tasks[svc]
                    except Exception as e:
                        # If web scraping fails, continue with empty web_data
                        print(f"Web scraping failed for {svc}: {e}")
                
                enhanced_data = await self._enhance_with_llm(svc, raw_data, base_location, destination, date, web_data)
                enhanced_results[svc] = enhanced_data
            else:
                enhanced_results[svc] = raw_data

        # Normalize to strict schema
        normalized = {
            "bus": self._normalize_transport(enhanced_results.get("bus", []), base_location, destination, date, mode="bus"),
            "train": self._normalize_transport(enhanced_results.get("train", []), base_location, destination, date, mode="train"),
            "flight": self._normalize_transport(enhanced_results.get("flight", []), base_location, destination, date, mode="flight"),
            "hotel": self._normalize_hotels(enhanced_results.get("hotel", []), destination, date),
        }

        return {"raw": raw_results, **normalized}