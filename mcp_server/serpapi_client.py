# # mcp_server/serpapi_client.py
# from __future__ import annotations
# import os
# import aiohttp
# import asyncio
# import json
# import re
# from typing import Any, Dict, List, Optional, Set, Union
# from dotenv import load_dotenv

# load_dotenv()

# SERPAPI_BASE = "https://serpapi.com/search"
# DEFAULT_TIMEOUT = 60
# MAX_RETRIES = 3
# BACKOFF_BASE = 1.5

# class SerpApiClient:
#     def __init__(self, api_key: Optional[str] = None, session: Optional[aiohttp.ClientSession] = None):
#         self.api_key = api_key or os.getenv("SERPAPI_API_KEY")
#         self._session = session

#     # -------------------------
#     # Low-level helpers
#     # -------------------------
#     async def _get_json_with_retries(self, params: Dict[str, Any], timeout: int = DEFAULT_TIMEOUT):
#         if not self.api_key:
#             raise RuntimeError("SERPAPI_API_KEY not set in environment")

#         params = dict(params)
#         params["api_key"] = self.api_key

#         own_session = self._session is None
#         session = aiohttp.ClientSession() if own_session else self._session

#         last_exc = None
#         try:
#             for attempt in range(1, MAX_RETRIES + 1):
#                 try:
#                     async with session.get(SERPAPI_BASE, params=params, timeout=timeout) as resp:
#                         if resp.status == 200:
#                             return await resp.json()
#                         else:
#                             last_exc = RuntimeError(f"HTTP {resp.status} - {await resp.text()}")
#                 except (asyncio.TimeoutError, aiohttp.ClientError) as e:
#                     last_exc = e
#                 await asyncio.sleep(BACKOFF_BASE ** attempt)

#             raise RuntimeError(f"SerpApi request failed after {MAX_RETRIES} attempts: {last_exc}")
#         finally:
#             if own_session:
#                 await session.close()

#     async def _run_query_variants(self, variants: List[Dict[str, Any]]) -> List[Any]:
#         collected: List[Any] = []
#         last_error: Optional[str] = None

#         for params in variants:
#             try:
#                 resp = await self._get_json_with_retries(params)
#                 if isinstance(resp, dict):
#                     for k in ("items", "organic_results", "local_results", "results", "places_results"):
#                         if k in resp and isinstance(resp[k], list):
#                             collected.extend(resp[k])
#                             break
#             except Exception as e:
#                 last_error = str(e)

#         if not collected:
#             return [{"error": last_error}] if last_error else []
#         return collected

#     # -------------------------
#     # Helpers
#     # -------------------------
#     def _extract_time(self, text):
#         if not text: return None
#         m = re.search(r"(\d{1,2}:\d{2}\s?(AM|PM|hrs|am|pm))", text)
#         return m.group(1) if m else None

#     def _extract_duration(self, text):
#         if not text: return None
#         m = re.search(r"(\d+h\s?\d+m|\d+\s?hrs|\d+\s?hours)", text)
#         return m.group(1) if m else None

#     def _extract_price(self, text):
#         if not text: return None
#         m = re.search(r"(₹\s?\d+[,.]?\d*|\$\s?\d+[,.]?\d*)", text)
#         return m.group(1) if m else None

#     # -------------------------
#     # Normalizers (with filtering)
#     # -------------------------
#     def normalize_bus_results(self, raw, origin, dest, date):
#         results = []
#         for item in raw[:10]:
#             text = (item.get("snippet") or "") + " " + (item.get("title") or "")
#             entry = {
#                 "route": f"{origin} -> {dest}",
#                 "operator": item.get("title"),
#                 "departure_time": self._extract_time(text),
#                 "duration": self._extract_duration(text),
#                 "cost": self._extract_price(text),
#                 "date": date,
#                 "source": item.get("link"),
#             }
#             # only keep if cost or departure_time is present
#             if entry["cost"] or entry["departure_time"]:
#                 results.append(entry)
#         return results

#     def normalize_train_results(self, raw, origin, dest, date):
#         results = []
#         for item in raw[:10]:
#             text = (item.get("snippet") or "") + " " + (item.get("title") or "")
#             entry = {
#                 "route": f"{origin} -> {dest}",
#                 "train": item.get("title"),
#                 "departure_time": self._extract_time(text),
#                 "duration": self._extract_duration(text),
#                 "cost": self._extract_price(text),
#                 "date": date,
#                 "source": item.get("link"),
#             }
#             if entry["cost"] or entry["departure_time"]:
#                 results.append(entry)
#         return results

#     def normalize_flight_results(self, raw, origin, dest, date):
#         results = []
#         for item in raw[:10]:
#             text = (item.get("snippet") or "") + " " + (item.get("title") or "")
#             entry = {
#                 "route": f"{origin} -> {dest}",
#                 "airline": item.get("title"),
#                 "departure_time": self._extract_time(text),
#                 "duration": self._extract_duration(text),
#                 "cost": self._extract_price(text),
#                 "date": date,
#                 "source": item.get("link"),
#             }
#             if entry["cost"] or entry["departure_time"]:
#                 results.append(entry)
#         return results

#     def normalize_hotel_results(self, raw, city, date):
#         results = []
#         for item in raw[:10]:
#             text = (item.get("snippet") or "") + " " + (item.get("title") or "")
#             entry = {
#                 "location": city,
#                 "hotel_name": item.get("title"),
#                 "cost_per_night": self._extract_price(text),
#                 "date": date,
#                 "source": item.get("link"),
#             }
#             if entry["cost_per_night"]:
#                 results.append(entry)
#         return results

#     # -------------------------
#     # Public search wrappers
#     # -------------------------
#     async def search_buses(self, origin, dest, date):
#         raw = await self.fetch_bus_data(origin, dest, date)
#         return self.normalize_bus_results(raw, origin, dest, date)

#     async def search_trains(self, origin, dest, date):
#         raw = await self.fetch_train_data(origin, dest, date)
#         return self.normalize_train_results(raw, origin, dest, date)

#     async def search_flights(self, origin, dest, date):
#         raw = await self.fetch_flight_data(origin, dest, date)
#         return self.normalize_flight_results(raw, origin, dest, date)

#     async def search_hotels(self, city, date):
#         raw = await self.fetch_hotel_data(city, date)
#         return self.normalize_hotel_results(raw, city, date)

#     # -------------------------
#     # Fetchers
#     # -------------------------
#     async def fetch_bus_data(self, origin, dest, date, max_results=10):
#         q = f"{origin} to {dest} bus tickets {date}"
#         return await self._run_query_variants([{"q": q, "engine": "google", "num": str(max_results)}])

#     async def fetch_train_data(self, origin, dest, date, max_results=10):
#         q = f"{origin} to {dest} train tickets {date}"
#         return await self._run_query_variants([{"q": q, "engine": "google", "num": str(max_results)}])

#     async def fetch_flight_data(self, origin, dest, date, max_results=10):
#         q = f"{origin} to {dest} flights {date}"
#         return await self._run_query_variants([{"q": q, "engine": "google", "num": str(max_results)}])

#     async def fetch_hotel_data(self, city, date, max_results=10):
#         q = f"hotels in {city} {date}"
#         return await self._run_query_variants([{"q": q, "engine": "google", "num": str(max_results)}])


# mcp_server/serpapi_client.py
from __future__ import annotations
import os, aiohttp, asyncio, json, hashlib, time, pathlib
from typing import Any, Dict, Optional
from dotenv import load_dotenv

load_dotenv()

SERPAPI_BASE = "https://serpapi.com/search"
DEFAULT_TIMEOUT = int(os.getenv("SERPAPI_TIMEOUT", "30"))

# ---- File cache settings ----
_CACHE_DIR = pathlib.Path(os.getenv("SERPAPI_CACHE_DIR", ".cache/serpapi"))
_CACHE_DIR.mkdir(parents=True, exist_ok=True)
_TTL = int(os.getenv("SERPAPI_CACHE_TTL", str(24 * 3600)))  # default 24h

def _cache_key(endpoint: str, params: Dict[str, Any]) -> str:
    payload = json.dumps({"endpoint": endpoint, "params": params}, sort_keys=True, separators=(",",":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def _cache_path(key: str) -> pathlib.Path:
    return _CACHE_DIR / f"{key}.json"

async def _read_cache(key: str) -> Optional[Dict[str, Any]]:
    p = _cache_path(key)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if int(time.time()) - int(data.get("_ts", 0)) <= _TTL:
            return data.get("payload")
    except Exception:
        return None
    return None

async def _write_cache(key: str, payload: Dict[str, Any]) -> None:
    p = _cache_path(key)
    tmp = p.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({"_ts": int(time.time()), "payload": payload}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass

class SerpApiClient:
    def __init__(self, api_key: Optional[str] = None, session: Optional[aiohttp.ClientSession] = None):
        self.api_key = api_key or os.getenv("SERPAPI_KEY")
        # For testing purposes, we allow instantiation without an API key
        # but will check it when actually making requests
        self._external_session = session
        self._session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        if self._external_session is None:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT))
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self._session:
            await self._session.close()

    @property
    def session(self) -> aiohttp.ClientSession:
        # Return the external session if provided, otherwise return the internal session
        # If neither exists, create a new session (for backward compatibility)
        if self._external_session:
            return self._external_session
        if self._session is None:
            # Create a new session if none exists (backward compatibility for direct usage)
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT))
        return self._session

    async def search(self, engine: str, params: Dict[str, Any], *, bust_cache: bool = False) -> Dict[str, Any]:
        """
        engine: e.g., 'google_flights', 'google_hotels', etc.
        params: SerpApi query params (we append api_key and engine).
        bust_cache: True to bypass local cache.
        """
        # Check for API key only when making actual requests
        if not self.api_key:
            raise RuntimeError("SERPAPI_KEY is missing. Set it in your environment.")
            
        full_params = dict(params)
        full_params["engine"] = engine
        full_params["api_key"] = self.api_key

        key = _cache_key(SERPAPI_BASE, full_params)

        if not bust_cache:
            cached = await _read_cache(key)
            if cached is not None:
                return cached

        url = SERPAPI_BASE
        try:
            async with self.session.get(url, params=full_params, timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT)) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise RuntimeError(f"SerpApi HTTP {resp.status}: {text[:500]}")
                data = await resp.json()
        except asyncio.TimeoutError:
            raise RuntimeError(f"SerpApi request timed out after {DEFAULT_TIMEOUT} seconds")
        except Exception as e:
            raise RuntimeError(f"SerpApi request failed: {str(e)}")

        if isinstance(data, dict) and data.get("error"):
            raise RuntimeError(f"SerpApi error: {data.get('error')}")

        try:
            await _write_cache(key, data)
        except Exception:
            pass

        return data

    # -------------------------
    # Fetchers
    # -------------------------
    async def fetch_bus_data(self, origin: str, dest: str, date: str, max_results: int = 10) -> Any:
        """Fetch bus data from SerpAPI."""
        params = {
            "q": f"{origin} to {dest} bus tickets {date}",
            "engine": "google",
            "num": str(max_results)
        }
        return await self.search("google", params)

    async def fetch_train_data(self, origin: str, dest: str, date: str, max_results: int = 10) -> Any:
        """Fetch train data from SerpAPI."""
        params = {
            "q": f"{origin} to {dest} train tickets {date}",
            "engine": "google",
            "num": str(max_results)
        }
        return await self.search("google", params)

    async def fetch_flight_data(self, origin: str, dest: str, date: str, max_results: int = 10) -> Any:
        """Fetch flight data from SerpAPI."""
        params = {
            "q": f"{origin} to {dest} flights {date}",
            "engine": "google",
            "num": str(max_results)
        }
        return await self.search("google", params)

    async def fetch_hotel_data(self, city: str, date: str, max_results: int = 10) -> Any:
        """Fetch hotel data from SerpAPI."""
        params = {
            "q": f"hotels in {city} {date}",
            "engine": "google",
            "num": str(max_results)
        }
        return await self.search("google", params)

async def serpapi_search(engine: str, params: Dict[str, Any], *, bust_cache: bool = False) -> Dict[str, Any]:
    async with SerpApiClient() as cli:
        return await cli.search(engine, params, bust_cache=bust_cache)
