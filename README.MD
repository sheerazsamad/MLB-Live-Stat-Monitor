# MLB Live Stat Monitor

This project is a Python-based live monitor that tracks and alerts on significant Major League Baseball (MLB) player statistics in real-time. It uses the MLB Stats API to fetch live game data and the `pybaseball` library to build historical context for players. The system is designed to be efficient, using a smart polling system, caching, and a rate limiter to respect API usage policies. It can generate alerts for both career-best and single-game threshold-exceeding performances, which are then sent to Discord and Twitter.

## Features

  - **Live Monitoring:** Fetches live box score data for all active MLB games.
  - **Player Context Building:** Automatically builds and updates historical career, monthly, team-specific, and opponent-specific records for individual pitchers and batters.
  - **Dynamic Alerts:**
      - **Career Records:** Alerts when a player sets a new career best in a single game for a given stat.
      - **Contextual Records:** Notifies when a player sets a new single-game record against a specific opponent, for a specific team, or in a particular month.
      - **Threshold Alerts:** Provides alerts when a player's performance exceeds a statistical threshold, indicating a noteworthy performance.
  - **Efficient API Interaction:**
      - **Rate Limiting:** Includes a robust `RateLimiter` with exponential backoff and a circuit breaker to manage API calls and prevent being rate-limited.
      - **Smart Polling:** Adjusts the data fetching frequency based on the number of active games to conserve resources.
      - **Change Detection:** Only processes player data when a change in their box score statistics is detected.
  - **Output:** Sends alerts to a Discord webhook and tweets them to a specified Twitter account.
  - **Caching:** Uses in-memory and disk-based caching for player context records to minimize redundant API calls.

-----

## Project Structure

The project is organized into several key Python modules, each with a specific responsibility.

| File | Description |
| :--- | :--- |
| `main_module.py` | Contains core functionalities such as caching and loading statistical thresholds for pitchers and batters. |
| `build_context_batter.py` | A script dedicated to building historical context records for individual batters by fetching their game logs from the MLB API. |
| `build_context_pitcher.py` | A script dedicated to building historical context records for individual pitchers by fetching their game logs from the MLB API. |
| `build_thresholds.py` | A utility script that pre-calculates and caches league-wide statistical thresholds at the game level for pitchers and batters. |
| `live_monitor.py` | The main application loop. This module orchestrates all other components, managing the fetching of live game data, detecting statistical changes, processing player performances, generating alerts, and handling API interactions. |

-----

## Getting Started

Follow these steps to set up and run the live monitor.

### Prerequisites

  - Python 3.8+
  - The `pip` package manager

### Installation

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/yourusername/mlb-live-monitor.git
    cd mlb-live-monitor
    ```
2.  **Install dependencies:**
    ```bash
    pip install -r requirements.txt
    ```
    This will install required libraries like `requests`, `pybaseball`, `tweepy`, and `python-dotenv`.
3.  **Set up environment variables:**
      - Create a `.env` file in the project's root directory to store your API credentials.
      - Populate the file with the following information:
    <!-- end list -->
    ```
    # Twitter API v2 Credentials
    TWITTER_API_KEY="your_twitter_api_key"
    TWITTER_API_SECRET="your_twitter_api_secret"
    TWITTER_ACCESS_TOKEN="your_twitter_access_token"
    TWITTER_ACCESS_TOKEN_SECRET="your_twitter_access_token_secret"

    # Discord Webhook URL
    DISCORD_WEBHOOK_URL="your_discord_webhook_url"
    ```
4.  **Pre-calculate statistical thresholds:**
      - Run the `build_thresholds.py` script to generate the statistical thresholds that the monitor will use to detect noteworthy performances. This only needs to be done once, but can be re-run periodically to refresh the data.
    <!-- end list -->
    ```bash
    python build_thresholds.py
    ```
    This will create `pitcher_threshold.json` and `batter_threshold.json` files in the `thresholds` directory.

### Usage

1.  **Run the monitor:**
    ```bash
    python live_monitor.py
    ```
2.  **Monitor the output:**
      - The terminal will display log messages about the monitoring process.
      - Alerts for noteworthy performances will be sent to the configured Discord channel and Twitter account.

-----

## Configuration

You can customize the monitor's behavior by modifying the configuration variables in `live_monitor.py`:

  - `BATTER_STATS`: A list of batting statistics to monitor.
  - `PITCHER_STATS`: A list of pitching statistics to monitor.
  - `REQUEST_DELAY`: The delay between API calls to be respectful to the MLB API.

-----

## Contributing

Contributions are welcome\! If you find a bug or want to suggest a new feature, please open an issue or submit a pull request.

## License

This project is open-sourced under the MIT License.