"""
MCPConfig defines the base URL and endpoints for the MCP (Model Context Protocol) server.

Configuration:
- Set MCP_BASE_URL in your environment or .env to point to your MCP server.
- Defaults to http://localhost:8000

Endpoints provided:
- /api/bus, /api/train, /api/flight, /api/hotel
"""

import os
from dotenv import load_dotenv

# Load .env at import time to allow env-driven config
load_dotenv()


class MCPConfig:
    def __init__(self, base_url: str | None = None):
        """
        :param base_url: Optional override for MCP base URL. If not provided, uses env MCP_BASE_URL or default.
        """
        resolved_base = base_url or os.getenv("MCP_BASE_URL", "http://localhost:8000")
        self.base_url = resolved_base.rstrip("/")  # strip trailing slash if present
        self.endpoints = {
            "bus": f"{self.base_url}/api/bus",
            "train": f"{self.base_url}/api/train",
            "flight": f"{self.base_url}/api/flight",
            "hotel": f"{self.base_url}/api/hotel",
        }

    def get_endpoint(self, service: str) -> str:
        """
        Returns the full endpoint URL for the given service.
        :param service: one of 'bus', 'train', 'flight', 'hotel'
        """
        return self.endpoints.get(service, "")