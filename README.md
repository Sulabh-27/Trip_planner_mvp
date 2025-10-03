# Trip Planner MVP - AI-Powered Travel Assistant

An intelligent travel planning application that automatically fetches meeting details from Google Calendar and suggests optimal travel options including buses, trains, flights, and hotels.

## Features

- **Google Calendar Integration**: Automatically detects upcoming trips from your calendar
- **Multi-Modal Travel Options**: Fetches real-time data for buses, trains, flights, and hotels
- **AI-Powered Recommendations**: Uses LLMs to generate realistic travel options and optimize itineraries
- **Cost & Time Optimization**: Provides both budget-friendly and time-efficient travel plans
- **Web Scraping Fallback**: Uses web search to enhance results when APIs return poor data
- **Streamlit UI**: User-friendly interface for interacting with the travel planner

## Architecture

The application follows a multi-agent architecture:

1. **Calendar Agent**: Extracts trip details (destination, date) from Google Calendar
2. **Data Fetch Agent**: Retrieves travel data from various sources (MCP server, web scraping)
3. **Research Agent**: Analyzes options and creates optimized itineraries
4. **MCP Server**: Backend service that fetches and structures travel data

## Prerequisites

- Python 3.8+
- Google Cloud Project with Calendar API enabled
- SerpAPI key for web search
- OpenAI API key (optional, for enhanced LLM features)

## Installation

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd trip_planner_mvp
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Set up environment variables in `.env`:
   ```env
   # Google Calendar API credentials
   GOOGLE_CLIENT_ID=your_client_id
   GOOGLE_CLIENT_SECRET=your_client_secret
   GOOGLE_REFRESH_TOKEN=your_refresh_token
   GOOGLE_PROJECT_ID=your_project_id
   
   # OpenAI API (optional)
   OPENAI_API_KEY=your_openai_api_key
   
   # SerpAPI for web search
   SERPAPI_KEY=your_serpapi_key
   
   # MCP Server URL
   MCP_BASE_URL=http://localhost:8000
   ```

## Usage

1. Start the MCP server:
   ```bash
   python -m uvicorn mcp_server.server:app --reload
   ```

2. Run the Streamlit application:
   ```bash
   streamlit run main.py
   ```

3. Authenticate with Google Calendar and fetch trip details
4. Enter your base location
5. Fetch travel options and view AI-generated recommendations

## Project Structure

```
trip_planner_mvp/
├── agents/                 # AI agents for different functionalities
│   ├── calendar_agent.py    # Google Calendar integration
│   ├── data_fetch_agent.py  # Data retrieval and normalization
│   └── research_agent.py    # Itinerary optimization
├── config/                 # Configuration files
│   ├── gcloud_config.py     # Google Cloud setup
│   └── mcp_config.py        # MCP server configuration
├── mcp_server/             # Backend server for data fetching
│   ├── server.py            # FastAPI server
│   └── serpapi_client.py    # SerpAPI client
├── utils/                  # Utility functions
│   ├── itinerary_formatter.py  # Text formatting
│   ├── llm_utils.py         # LLM integration
│   └── web_scraper.py       # Web scraping utilities
├── generate_itinerary.py   # Main itinerary generation
├── main.py                 # Streamlit UI
└── requirements.txt        # Python dependencies
```

## How It Works

1. **Trip Detection**: The Calendar Agent scans your Google Calendar for upcoming events with location data
2. **Data Collection**: The Data Fetch Agent queries multiple sources to gather travel options
3. **Data Enhancement**: Web scraping is used to supplement API data when needed
4. **Itinerary Generation**: The Research Agent creates two optimized itineraries:
   - **Time-Optimized**: Fastest travel option with suitable accommodation
   - **Cost-Efficient**: Most economical combination of travel and lodging
5. **Presentation**: Results are formatted and displayed in an easy-to-understand format

## API Endpoints

The MCP server provides the following endpoints:

- `GET /api/bus` - Bus travel options
- `GET /api/train` - Train travel options
- `GET /api/flight` - Flight options
- `GET /api/hotel` - Hotel recommendations

## Error Handling

- **Timeout Handling**: Configurable timeouts for all external API calls
- **Fallback Mechanisms**: Web scraping and LLM generation when primary sources fail
- **Data Validation**: Robust parsing and normalization of travel data
- **Graceful Degradation**: Application continues to function even when some services are unavailable




## Acknowledgments

- Google Calendar API for trip detection
- SerpAPI for web search capabilities
- OpenAI for LLM-powered enhancements
- Streamlit for the user interface