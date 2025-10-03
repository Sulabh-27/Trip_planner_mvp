"""
Web scraper utility for fetching travel information from Google search results
"""

import asyncio
import aiohttp
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup
import os
from dotenv import load_dotenv
import json
import time

# Load environment variables
load_dotenv()

class WebScraper:
    def __init__(self):
        pass
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text content"""
        if not text:
            return ""
        # Remove extra whitespace and newlines
        cleaned = " ".join(text.split())
        return cleaned.strip()
    
    async def _scrape_website(self, url: str) -> Dict[str, Any]:
        """Scrape content from a single website asynchronously"""
        try:
            # Use aiohttp for async requests with more robust headers
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Accept-Encoding': 'gzip, deflate',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1',
            }
            
            async with aiohttp.ClientSession(headers=headers) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as response:
                    if response.status == 200:
                        content = await response.text()
                        soup = BeautifulSoup(content, 'html.parser')
                        
                        # Remove script and style elements
                        for script in soup(["script", "style", "nav", "footer", "header"]):
                            script.decompose()
                        
                        # Extract title
                        title = ""
                        if soup.title:
                            title = self._clean_text(soup.title.string)
                        
                        # Extract text content
                        text_content = self._clean_text(soup.get_text())
                        
                        # Limit text content to first 2000 characters to avoid overwhelming the LLM
                        if len(text_content) > 2000:
                            text_content = text_content[:2000] + "..."
                        
                        return {
                            "url": url,
                            "title": title,
                            "content": text_content
                        }
                    else:
                        return {
                            "url": url,
                            "error": f"HTTP {response.status}"
                        }
        except asyncio.TimeoutError:
            return {
                "url": url,
                "error": "Timeout"
            }
        except Exception as e:
            print(f"Error scraping {url}: {e}")
            return {
                "url": url,
                "error": str(e)
            }
    
    async def search_and_scrape(self, query: str, num_results: int = 2) -> List[Dict[str, Any]]:
        """
        Search Google for a query and scrape the first num_results websites asynchronously
        
        Args:
            query: Search query
            num_results: Number of websites to scrape (default: 2)
            
        Returns:
            List of scraped website data
        """
        try:
            # Import serpapi for Google search
            from serpapi import GoogleSearch
            
            # Get API key from environment
            api_key = os.getenv("SERPAPI_KEY") or os.getenv("SERPAPI_API_KEY")
            if not api_key:
                raise ValueError("SERPAPI_KEY not found in environment variables")
            
            # Perform Google search with better parameters for hotel searches
            search_params = {
                "engine": "google",
                "q": query,
                "api_key": api_key,
                "num": num_results,
                "gl": "in",  # Geographic location - India
                "hl": "en"   # Language - English
            }
            
            # Note: serpapi GoogleSearch is synchronous, so we run it in a thread pool
            loop = asyncio.get_event_loop()
            search = await loop.run_in_executor(None, lambda: GoogleSearch(search_params))
            results = await loop.run_in_executor(None, lambda: search.get_dict())
            
            # Extract URLs from search results
            urls = []
            if "organic_results" in results:
                urls = [result["link"] for result in results["organic_results"][:num_results]]
            elif "hotels_results" in results:
                # Special handling for hotel searches
                hotels = results["hotels_results"][:num_results]
                for hotel in hotels:
                    if "link" in hotel:
                        urls.append(hotel["link"])
            
            # If we still don't have URLs, try to get them from organic results with different structure
            if not urls and "search_metadata" in results:
                # Fallback: try to get some URLs even if minimal
                pass
            
            # Scrape each URL concurrently with delays to avoid rate limiting
            scraped_data = []
            for i, url in enumerate(urls):
                # Add a small delay between requests to avoid rate limiting
                if i > 0:
                    await asyncio.sleep(0.5)
                
                scraped = await self._scrape_website(url)
                scraped_data.append(scraped)
            
            # Filter out exceptions and errors, but keep at least some data
            filtered_data = []
            for item in scraped_data:
                if isinstance(item, Exception):
                    print(f"Scraping error: {item}")
                else:
                    filtered_data.append(item)
            
            return filtered_data
            
        except Exception as e:
            print(f"Error in search and scrape: {e}")
            # Return empty list but don't fail completely
            return []
    
    async def enhance_with_web_search(self, service: str, origin: str, destination: str, date: str) -> List[Dict[str, Any]]:
        """
        Enhance travel data using web search and scraping
        
        Args:
            service: Type of service (bus, train, flight, hotel)
            origin: Origin location
            destination: Destination location
            date: Travel date
            
        Returns:
            Enhanced travel data from web sources
        """
        # Create appropriate search query based on service
        search_queries = {
            "bus": f"{origin} to {destination} bus services {date}",
            "train": f"{origin} to {destination} train schedule {date}",
            "flight": f"{origin} to {destination} flights {date}",
            "hotel": f"best hotels in {destination} {date}"
        }
        
        # Special handling for Pune airport
        if "pune" in destination.lower() and ("airport" in destination.lower() or "lohegaon" in destination.lower()):
            search_queries["hotel"] = f"best hotels near Pune Airport {date}"
            search_queries["bus"] = f"Pune Airport transportation options {date}"
            search_queries["train"] = f"Pune railway stations near airport {date}"
            search_queries["flight"] = f"Pune Airport flight information {date}"
        elif "pune" in destination.lower():
            # General Pune search
            search_queries["hotel"] = f"best hotels in Pune city center {date}"
        
        query = search_queries.get(service, f"{origin} to {destination} {service} {date}")
        
        # Perform search and scrape
        scraped_data = await self.search_and_scrape(query, num_results=2)
        
        return scraped_data