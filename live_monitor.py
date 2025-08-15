import time
import json
import requests
from datetime import datetime, timedelta
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from functools import lru_cache
import tweepy
import os
from dotenv import load_dotenv
from collections import deque
from zoneinfo import ZoneInfo

# AWS-compatible file paths
import tempfile
AWS_TMP_DIR = os.environ.get('AWS_TMP_DIR', '/tmp' if os.path.exists('/tmp') else tempfile.gettempdir())
THRESHOLDS_DIR = os.path.join(os.getcwd(), 'thresholds')
PITCHER_CONTEXT_DIR = os.path.join(AWS_TMP_DIR, 'pitcher_records_context')
BATTER_CONTEXT_DIR = os.path.join(AWS_TMP_DIR, 'batter_records_context')

# Ensure required folders exist
os.makedirs(THRESHOLDS_DIR, exist_ok=True)
os.makedirs(PITCHER_CONTEXT_DIR, exist_ok=True)
os.makedirs(BATTER_CONTEXT_DIR, exist_ok=True)
os.makedirs('thresholds', exist_ok=True)
os.makedirs('pitcher_records_context', exist_ok=True)
os.makedirs('batter_records_context', exist_ok=True)

from main_module import load_cached_threshold

# CONFIGURATION
BATTER_STATS = ['H', 'RBI', 'HR', 'BB', 'SO', '1B', '2B', '3B', 'SB']
PITCHER_STATS = ['BB', 'SO', 'H', 'HR', 'ER']  # Stats to monitor
PITCHER_CACHE_FILE = os.path.join(THRESHOLDS_DIR, 'pitcher_threshold.json')
BATTER_CACHE_FILE = os.path.join(THRESHOLDS_DIR, 'batter_threshold.json')
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1366454165567443034/CLPxXCiLLci07O_8ozTGTUFF1Zf8Uxyk08aEJnstsTbmiGO9LIpvEyU_dU00xiv1sjUC"

# Caches - made thread-safe with locks
SEEN = {}  # (pitcher_id, stat) -> current max seen
ALERTED_RECORDS = {}  # Format: {date_str: {(pitcher_id, stat, record_type): True}}
PLAYER_CONTEXTS = {}  # (player_id, player_type) -> context records

# Thread locks for cache safety
seen_lock = threading.Lock()
alert_lock = threading.Lock()


# Session for connection pooling
session = requests.Session()
session.headers.update({'User-Agent': 'Baseball-Monitor/1.0'})

# Load environment variables
load_dotenv('credentials.env')

@lru_cache(maxsize=128)
def normalize_team_name(name):
    """Normalize team names with LRU cache for performance"""
    if not name:
        return "Unknown"
        
    team_mapping = {
        # Abbreviations
        'az': 'arizona diamondbacks', 'ari': 'arizona diamondbacks', 'atl': 'atlanta braves', 'bal': 'baltimore orioles', 'bos': 'boston red sox', 
        'chc': 'chicago cubs', 'cws': 'chicago white sox', 'cin': 'cincinnati reds', 'cle': 'cleveland guardians', 'col': 'colorado rockies',
        'det': 'detroit tigers', 'hou': 'houston astros', 'kc': 'kansas city royals', 'laa': 'los angeles angels', 'lad': 'los angeles dodgers',
        'mia': 'miami marlins', 'mil': 'milwaukee brewers', 'min': 'minnesota twins', 'nym': 'new york mets', 'nyy': 'new york yankees',
        'nyp': 'new york yankees', 'oak': 'oakland athletics', 'ath': 'oakland athletics', 'phi': 'philadelphia phillies', 'pit': 'pittsburgh pirates', 
        'sd': 'san diego padres', 'sf': 'san francisco giants', 'sea': 'seattle mariners', 'stl': 'st. louis cardinals', 'tb': 'tampa bay rays',
        'tex': 'texas rangers', 'tor': 'toronto blue jays', 'wsh': 'washington nationals', 'mtl': 'washington nationals',
    }

    normalized = name.strip().lower()
    return team_mapping.get(normalized, normalized)

def twitter_hashtags_team(name):
    """Generate Twitter hashtags for a team"""
    twitter_hashtags_mapping = {
        "arizona diamondbacks": "#Dbacks #DbacksNation", "atlanta braves": "#Braves #BravesCountry", "baltimore orioles": "#Orioles #Birdland",
        "boston red sox": "#RedSox #DirtyWater", "chicago cubs": "#Cubs #BeHereForIt", "chicago white sox": "#WhiteSox #SouthSide",
        "cincinnati reds": "#Reds #ATOBTTR", "cleveland guardians": "#Guardians #GuardsBall", "colorado rockies": "#Rockies #Rocktober",
        "detroit tigers": "#Tigers #RepDetroit", "houston astros": "#Astros #BuiltForThis", "kansas city royals": "#Royals #FountainsUp",
        "los angeles angels": "#Angels #GoHalos", "los angeles dodgers": "#Dodgers #LetsGoDodgers", "miami marlins": "#Marlins #MarlinsBeisbol",
        "milwaukee brewers": "#Brewers #ThisIsMyCrew", "minnesota twins": "#Twins #MNTwins", "new york mets": "#Mets #LGM",
        "new york yankees": "#Yankees #RepBX", "oakland athletics": "#Athletics", "athletics": "#Athletics", "philadelphia phillies": "#Phillies #RingTheBell",
        "pittsburgh pirates": "#Pirates #LetsGoBucs", "san diego padres": "#Padres #ForTheFaithful", "san francisco giants": "#Giants #SFGiants",
        "seattle mariners": "#Mariners #TridentsUp", "st. louis cardinals": "#Cardinals #ForTheLou", "tampa bay rays": "#Rays #RaysUp",
        "texas rangers": "#Rangers #AllForTx", "toronto blue jays": "#BlueJays #LightsUpLetsGo", "washington nationals": "#Nats #Natitude"
    }
    normalized = normalize_team_name(name)
    twittered = twitter_hashtags_mapping.get(normalized)
    # twittered = twittered + " #" + name.upper() + "vs" + opp.upper()
    return twittered

def get_team_name(name):
    team_name_mapping  = {
        "arizona diamondbacks": "Diamondbacks", "atlanta braves": "Braves", "baltimore orioles": "Orioles", "boston red sox": "Red Sox",
        "chicago cubs": "Cubs", "chicago white sox": "White Sox", "cincinnati reds": "Reds", "cleveland guardians": "Guardians",
        "colorado rockies": "Rockies", "detroit tigers": "Tigers", "houston astros": "Astros", "kansas city royals": "Royals",
        "los angeles angels": "Angels", "los angeles dodgers": "Dodgers", "miami marlins": "Marlins", "milwaukee brewers": "Brewers",
        "minnesota twins": "Twins", "new york mets": "Mets", "new york yankees": "Yankees", "oakland athletics": "Athletics", "athletics" : "Athletics",
        "philadelphia phillies": "Phillies", "pittsburgh pirates": "Pirates", "san diego padres": "Padres", "san francisco giants": "Giants",
        "seattle mariners": "Mariners", 'st. louis cardinals': 'Cardinals', 'tampa bay rays': 'Rays', 'texas rangers': 'Rangers',
        'toronto blue jays': 'Blue Jays', 'washington nationals': 'Nationals'
    }

    return team_name_mapping.get(name)

try:
    from build_context_pitcher import build_pitcher_context
    print("✅ Successfully imported context_builder module")
except ImportError as e:
    print(f"❌ Error importing context_builder: {e}")
    print("Make sure context_builder.py is in the same directory")
    exit(1)

try:
    from build_context_batter import build_batter_context
    print("✅ Successfully imported batter context_builder module")
except ImportError as e:
    print(f"❌ Error importing batter context_builder: {e}")

# Add Discord rate limiting
discord_last_send = 0
discord_send_lock = threading.Lock()

class MemoryEfficientContextManager:
    """Memory-efficient context manager with LRU cache and disk fallback"""
    def __init__(self, max_cache_size=50):
        self.cache = {}
        self.access_times = {}
        self.max_cache_size = max_cache_size
        self.lock = threading.Lock()
    
    def get_context(self, player_id, player_type, context_function, context_filename):
        cache_key = (player_id, player_type)
        
        with self.lock:
            # Check cache first
            if cache_key in self.cache:
                self.access_times[cache_key] = time.time()
                return self.cache[cache_key]
            
            # Load from file or build new
            if os.path.exists(context_filename):
                try:
                    with open(context_filename, 'r') as f:
                        context_records = json.load(f)
                except:
                    context_records = context_function(player_id)
            else:
                context_records = context_function(player_id)
            
            # Add to cache with eviction if needed
            self._add_to_cache(cache_key, context_records)
            return context_records
    
    def update_context(self, player_id, player_type, context_records, context_filename):
        cache_key = (player_id, player_type)
        
        with self.lock:
            self.cache[cache_key] = context_records
            self.access_times[cache_key] = time.time()
            
        # Save to file
        os.makedirs(os.path.dirname(context_filename), exist_ok=True)
        with open(context_filename, "w") as f:
            json.dump(context_records, f, indent=2)  # Reduced indent for smaller files
    
    def _add_to_cache(self, cache_key, context_records):
        if len(self.cache) >= self.max_cache_size:
            # Remove least recently used
            oldest_key = min(self.access_times.keys(), key=lambda k: self.access_times[k])
            del self.cache[oldest_key]
            del self.access_times[oldest_key]
        
        self.cache[cache_key] = context_records
        self.access_times[cache_key] = time.time()
    
    def clear_cache(self):
        with self.lock:
            self.cache.clear()
            self.access_times.clear()

# Initialize memory-efficient context manager
context_manager = MemoryEfficientContextManager(max_cache_size=50)

def get_eastern_time():
    """Get current time in Eastern timezone"""
    try:
        # Python 3.9+
        return datetime.now(ZoneInfo("America/New_York"))
    except ImportError:
        # Fallback for older Python versions
        utc_now = datetime.utcnow()
        # Rough EST/EDT offset (you may want to use pytz for more accuracy)
        eastern_offset = timedelta(hours=-5)  # EST, adjust to -4 for EDT
        return utc_now + eastern_offset

def send_discord_alert(content: str, webhook_url: str):
    """Enhanced Discord alert with basic rate limiting and retries"""
    global discord_last_send
    
    with discord_send_lock:
        # Rate limiting: minimum 0.3 seconds between messages
        now = time.time()
        time_since_last = now - discord_last_send
        if time_since_last < 0.3:
            time.sleep(0.3 - time_since_last)
        
        discord_last_send = time.time()
    
    data = {"content": content[:2000]}  # Discord has 2000 char limit
    
    # Retry up to 3 times
    for attempt in range(3):
        try:
            response = session.post(webhook_url, json=data, timeout=15)
            
            if response.status_code == 429:  # Rate limited
                retry_after = response.headers.get('Retry-After', '1')
                debug_log(f"Discord rate limited, waiting {retry_after}s")
                time.sleep(float(retry_after) + 0.5)
                continue
                
            elif response.status_code in [200, 204]:
                debug_log("✅ Discord alert sent successfully")
                return True
                
            else:
                debug_log(f"Discord error {response.status_code}: {response.text}")
                if attempt == 2:  # Last attempt
                    return False
                time.sleep(2 ** attempt)  # Exponential backoff
                
        except Exception as e:
            debug_log(f"Discord send attempt {attempt + 1} failed: {e}")
            if attempt == 2:  # Last attempt
                return False
            time.sleep(2 ** attempt)  # Exponential backoff
    
    return False

def already_alerted_today(player_id, stat, record_type):
    """Thread-safe check for daily alerts - works for any player type"""
    eastern_time = get_eastern_time()
    today_str = eastern_time.strftime("%Y-%m-%d")
    
    with alert_lock:
        if today_str not in ALERTED_RECORDS:
            ALERTED_RECORDS[today_str] = {}
        
        record_key = (player_id, stat, record_type)
        return record_key in ALERTED_RECORDS[today_str]

def mark_as_alerted(player_id, stat, record_type):
    """Thread-safe marking of alerts - works for any player type"""
    eastern_time = get_eastern_time()
    today_str = eastern_time.strftime("%Y-%m-%d")
    
    with alert_lock:
        if today_str not in ALERTED_RECORDS:
            ALERTED_RECORDS[today_str] = {}
        
        record_key = (player_id, stat, record_type)
        ALERTED_RECORDS[today_str][record_key] = True

def cleanup_old_alerts():
    """Remove alert records from previous days"""
    eastern_time = get_eastern_time()
    today_str = eastern_time.strftime("%Y-%m-%d")
    with alert_lock:
        keys_to_remove = [date for date in ALERTED_RECORDS.keys() if date != today_str]
        for key in keys_to_remove:
            del ALERTED_RECORDS[key]

def debug_log(message):
    """Print debug information with timestamp"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{timestamp}] {message}")

def initialize_twitter_client():
    load_dotenv()
    
    # Get credentials
    api_key = os.getenv('TWITTER_API_KEY')
    api_secret = os.getenv('TWITTER_API_SECRET')
    access_token = os.getenv('TWITTER_ACCESS_TOKEN')
    access_token_secret = os.getenv('TWITTER_ACCESS_TOKEN_SECRET')
    
    try:
        # Use API v2 Client
        client = tweepy.Client(
            consumer_key=api_key,
            consumer_secret=api_secret,
            access_token=access_token,
            access_token_secret=access_token_secret,
            wait_on_rate_limit=True
        )
        
        # Test authentication
        me = client.get_me()
        print(f"✅ Twitter API v2 authentication successful! Logged in as: @{me.data.username}")
        return client
        
    except Exception as e:
        print(f"❌ Twitter authentication error: {e}")
        return None
    
twitter_client = initialize_twitter_client()
    
def truncate_tweet(content: str, max_length: int = 280) -> str:
    """Intelligently truncate tweet content to fit character limit"""
    if len(content) <= max_length:
        return content
    
    # Try to truncate at word boundaries
    truncated = content[:max_length-3]  # Leave room for "..."
    
    # Find the last complete word
    last_space = truncated.rfind(' ')
    if last_space > max_length * 0.7:  # Only if we don't lose too much
        truncated = truncated[:last_space]
    
    return truncated + "..."

def send_twitter_post(content: str, twitter_client, team_name: str):
    """Send Twitter post with character limit handling and error management"""
    content = format_baseball_tweet(content, team_name)
    if not twitter_client:
        debug_log("❌ Twitter client not initialized")
        return False
    
    try:
        # Handle Twitter's 280 character limit
        if len(content) > 280:
            content = truncate_tweet(content)
        
        # Post the tweet using API v2 method
        response = twitter_client.create_tweet(text=content)
        debug_log(f"✅ Tweet posted successfully: {response.data['id']}")
        return True
        
    except tweepy.errors.TooManyRequests:
        debug_log("❌ Twitter rate limit exceeded. Waiting...")
        time.sleep(900)  # Wait 15 minutes
        return False
        
    except tweepy.errors.Forbidden as e:
        debug_log(f"❌ Twitter forbidden error: {e}")
        return False
        
    except tweepy.errors.BadRequest as e:
        debug_log(f"❌ Twitter bad request: {e}")
        return False
        
    except Exception as e:
        debug_log(f"❌ Twitter posting error: {e}")
        return False

def format_baseball_tweet(content: str, team_name) -> str:
    """Format baseball alerts for Twitter with hashtags and emojis"""
    # Add relevant hashtags
    twitter_hashtag_specific = twitter_hashtags_team(team_name)
    hashtags = "#MLB #BaseballStats " + twitter_hashtag_specific
    
    # Calculate available space for content
    available_space = 280 - len(hashtags)
    
    # Truncate if needed
    if len(content) > available_space:
        content = truncate_tweet(content, available_space)
    
    return content + " " + hashtags
    
def write_rate_to_alerts_file(content: str, filename: str = "ratelog.txt"):
    """Write tweet-formatted content to alerts file with timestamp"""
    try:
        # Write to file with timestamp
        eastern_time = get_eastern_time()
        timestamp = eastern_time.strftime("%Y-%m-%d %H:%M:%S")
        with open(filename, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {content}\n")
        return True
        
    except Exception as e:
        debug_log(f"❌ Error writing tweet format to alerts file: {e}")
        return False

def fetch_boxscore_data(game_pk):
    max_retries = 3
    base_delay = 5
    for attempt in range(max_retries):
        try:
            rate_limiter.wait_if_needed()
            time.sleep(1)

            response = session.get(
                f"https://statsapi.mlb.com/api/v1/game/{game_pk}/boxscore", 
                timeout=15
            )
            
            # Handle rate limiting FIRST
            if response.status_code == 429:  # Rate limited
                rate_limiter.record_failure()  # Record failure for 429
                retry_after = int(response.headers.get('Retry-After', '60'))
                debug_log(f"🚨 RATE LIMITED! Waiting {retry_after} seconds")
                time.sleep(retry_after + 5)  # Wait extra 5 seconds
                continue

            if response.status_code == 200:
                rate_limiter.record_success()  # Only record success for 200
                data = response.json()
                
                # Extract game state for change detection
                game_state = {
                    'status': data.get('teams', {}).get('away', {}).get('team', {}).get('name', ''),
                    'inning': data.get('liveData', {}).get('linescore', {}).get('currentInning', 0),
                    'inning_half': data.get('liveData', {}).get('linescore', {}).get('inningHalf', ''),
                    'away_score': data.get('liveData', {}).get('linescore', {}).get('teams', {}).get('away', {}).get('runs', 0),
                    'home_score': data.get('liveData', {}).get('linescore', {}).get('teams', {}).get('home', {}).get('runs', 0)
                }
                
                # Process pitchers and batters
                pitchers = []
                batters = []
                
                for team_key in ['away', 'home']:
                    team_data = data.get('teams', {}).get(team_key, {})
                    team_name = team_data.get('team', {}).get('name', 'Unknown')
                    
                    # Process pitchers
                    team_pitchers = team_data.get('pitchers', [])
                    for pitcher_id in team_pitchers:
                        pitcher_key = f'ID{pitcher_id}'
                        pitcher_data = team_data.get('players', {}).get(pitcher_key, {})
                        stats = pitcher_data.get('stats', {}).get('pitching', {})
                        
                        if stats:
                            pitcher_stats = {
                                'BB': stats.get('baseOnBalls', 0),
                                'SO': stats.get('strikeOuts', 0), 
                                'H': stats.get('hits', 0),
                                'HR': stats.get('homeRuns', 0),
                                'ER': stats.get('earnedRuns', 0)
                            }
                            
                            # ALWAYS include pitchers with stats > 0
                            if any(val > 0 for val in pitcher_stats.values()):
                                opponent_team = data.get('teams', {}).get('home' if team_key == 'away' else 'away', {}).get('team', {}).get('name', 'Unknown')
                                
                                pitchers.append({
                                    'pitcher_id': pitcher_id,
                                    'name': pitcher_data.get('person', {}).get('fullName'),
                                    'team': team_name,
                                    'opponent': opponent_team,
                                    **pitcher_stats
                                })
                    
                    # Process batters
                    team_batters = team_data.get('batters', [])
                    for batter_id in team_batters:
                        batter_key = f'ID{batter_id}'
                        batter_data = team_data.get('players', {}).get(batter_key, {})
                        stats = batter_data.get('stats', {}).get('batting', {})
                        
                        if stats:
                            hits = stats.get('hits', 0)
                            doubles = stats.get('doubles', 0)
                            triples = stats.get('triples', 0)
                            home_runs = stats.get('homeRuns', 0)
                            singles = max(0, hits - doubles - triples - home_runs)
                            
                            batter_stats = {
                                'H': hits,
                                'RBI': stats.get('rbi', 0),
                                'HR': home_runs,
                                'BB': stats.get('baseOnBalls', 0),
                                'SO': stats.get('strikeOuts', 0),
                                '1B': singles,
                                '2B': doubles,
                                '3B': triples,
                                'SB': stats.get('stolenBases', 0)
                            }
                            
                            # ALWAYS include batters with stats > 0
                            if any(val > 0 for val in batter_stats.values()):
                                opponent_team = data.get('teams', {}).get('home' if team_key == 'away' else 'away', {}).get('team', {}).get('name', 'Unknown')
                                
                                batters.append({
                                    'batter_id': batter_id,
                                    'name': batter_data.get('person', {}).get('fullName'),
                                    'team': team_name,
                                    'opponent': opponent_team,
                                    **batter_stats
                                })
                
                return pitchers, batters
                
            else:
                # Record failure for any other non-200 status code
                rate_limiter.record_failure()
                debug_log(f"API error {response.status_code} for game {game_pk}")
                if attempt < max_retries - 1:
                    delay = base_delay * (2 ** attempt)
                    time.sleep(delay)
                    continue
                return [], []
                
        except requests.exceptions.Timeout:
            rate_limiter.record_failure()  # Record timeout as failure
            debug_log(f"Timeout on attempt {attempt + 1} for game {game_pk}")
            if attempt < max_retries - 1:
                time.sleep(base_delay * (2 ** attempt))
                continue
            return [], []
        
        except Exception as e:
            rate_limiter.record_failure()  # Record any other exception as failure
            delay = base_delay * (2 ** attempt)
            debug_log(f"Error attempt {attempt + 1}, waiting {delay}s: {e}")
            if attempt < max_retries - 1:
                time.sleep(delay)
                continue
    
    return [], []

def fetch_schedule(date_str):
    """Optimized schedule fetching with caching"""
    if not smart_poller.should_check_schedule():
        debug_log("Using cached schedule data")
        return list(smart_poller.schedule_cache.values())
    
    try:
        rate_limiter.wait_if_needed()
        
        response = session.get(
            f"https://statsapi.mlb.com/api/v1/schedule?sportId=1&date={date_str}", 
            timeout=10
        )
        
        if response.status_code == 429:  # Rate limited
            rate_limiter.record_failure()
            retry_after = int(response.headers.get('Retry-After', '60'))
            debug_log(f"🚨 Schedule API RATE LIMITED! Waiting {retry_after} seconds")
            time.sleep(retry_after + 5)
            return []
        
        if response.status_code != 200:
            rate_limiter.record_failure()
            debug_log(f"Schedule API returned status {response.status_code}")
            return []
        
        # Only record success after successful response
        rate_limiter.record_success()
        
        games = response.json().get('dates', [{}])[0].get('games', [])
        smart_poller.update_schedule_cache(games)
        
        return games
        
    except Exception as e:
        rate_limiter.record_failure()
        debug_log(f"Error fetching schedule: {e}")
        return []
    
def process_player_boxscore(player_data, player_type):
    """Process a single player's box score data - works for both pitchers and batters"""
    try:
        # Get player info based on type
        player_id = player_data[f'{player_type}_id']
        full_name = player_data['name']
        team_name = player_data['team']
        opponent_name = player_data['opponent']
        
        if not full_name:
            return
        
        # Get appropriate stats and context function
        stats_list = PITCHER_STATS if player_type == 'pitcher' else BATTER_STATS
        context_function = build_pitcher_context if player_type == 'pitcher' else build_batter_context
        
        # Parse name for context files
        name_parts = full_name.split()
        first_name = name_parts[0] if name_parts else "Unknown"
        last_name = name_parts[-1] if len(name_parts) > 1 else "Unknown"
        
        # Normalize team names for record tracking
        normalized_team = normalize_team_name(team_name)
        normalized_opponent = normalize_team_name(opponent_name)
        team_name_final = get_team_name(normalized_team)
        opponent_name_final = get_team_name(normalized_opponent)
        
        # Load or create context records
        context_filename = os.path.join(PITCHER_CONTEXT_DIR if player_type == 'pitcher' else BATTER_CONTEXT_DIR,
            f"{last_name.lower()}_{first_name.lower()}_context.json")

        context_records = context_manager.get_context(player_id, player_type, context_function, context_filename)
        
        # Process each stat and collect all potential alerts
        alerts = []
        threshold_alerts = []
        eastern_time = get_eastern_time()
        current_month = eastern_time.strftime("%B")
        
        stat_mapping = {
            'H': 'hits', 'BB': 'walks', 'SO': 'strikeouts', 
            'ER': 'earned runs', 'HR': 'homeruns', 'RBI': 'RBI',
            '1B': 'singles', '2B': 'doubles', '3B': 'triples', 
            'SB': 'stolenBases'
        }

        for stat in stats_list:
            stat_val = player_data[stat]
            if stat_val <= 0:
                continue
            
            # Set minimum threshold for records
            if player_type == 'batter':
                min_threshold = 2 if stat in ['1B', 'RBI', 'H', 'SO', 'BB'] else 1
            else:
                if stat == 'SO':
                    min_threshold = 6
                elif stat == 'H':
                    min_threshold = 5
                elif stat == 'ER' or stat == 'BB':
                    min_threshold = 4
                else:
                    min_threshold = 3
            
            statMapped = stat_mapping.get(stat, stat)
            
            # Track what records were broken for this stat
            # Replace this section in your code:

            # Track what records were broken for this stat
            records_broken = []

            # Career record check (highest priority)
            career_record = context_records.get("career_best", {}).get(stat, 0)
            career_broken = stat_val > career_record
            career_already_alerted_today = already_alerted_today(player_id, stat, "career_best")


            if career_broken:
                # Update career record
                context_records.setdefault("career_best", {})[stat] = stat_val
                if not already_alerted_today(player_id, stat, "career_best") and career_record > min_threshold:
                    records_broken.append(f" (previous: {career_record})")
                    mark_as_alerted(player_id, stat, "career_best")

            if not career_broken and not career_already_alerted_today:

                # Only check team/opponent/monthly records if career record wasn't broken
                
                # Team record check
                team_record = context_records.get("team_best", {}).get(stat, {}).get(normalized_team, 0)
                if stat_val > team_record:
                    context_records.setdefault("team_best", {}).setdefault(stat, {})[normalized_team] = stat_val
                    if not already_alerted_today(player_id, stat, f"team_best_{normalized_team}") and team_record > min_threshold:
                        records_broken.append(f"his most playing for the {team_name_final} (previous: {team_record})")
                        mark_as_alerted(player_id, stat, f"team_best_{normalized_team}")
                
                # Opponent record check
                opponent_record = context_records.get("opponent_best", {}).get(stat, {}).get(normalized_opponent, 0)
                if stat_val > opponent_record:
                    context_records.setdefault("opponent_best", {}).setdefault(stat, {})[normalized_opponent] = stat_val
                    if not already_alerted_today(player_id, stat, f"opponent_best_{normalized_opponent}") and opponent_record > min_threshold:
                        records_broken.append(f"his most against the {opponent_name_final} (previous: {opponent_record})")
                        mark_as_alerted(player_id, stat, f"opponent_best_{normalized_opponent}")

                # Monthly record check
                month_record = context_records.get("month_best", {}).get(stat, {}).get(current_month, 0)
                if stat_val > month_record:
                    context_records.setdefault("month_best", {}).setdefault(stat, {})[current_month] = stat_val
                    if not already_alerted_today(player_id, stat, f"month_best_{current_month}") and month_record > min_threshold:
                        records_broken.append(f"his most in {current_month} (previous: {month_record})")
                        mark_as_alerted(player_id, stat, f"month_best_{current_month}")

            # Create alert message if any records were broken
            if records_broken:
                if career_broken:
                    alert_type = "🎖️ NEW CAREER RECORD:"
                else:
                    alert_type = ""
                record_text = " and ".join(records_broken)
                if player_type == 'pitcher':
                    if alert_type == "" and stat == 'SO':
                        alert_type = "🏆"
                    elif alert_type == "" and stat != 'SO':
                        alert_type = "😬"
                    if stat == 'SO':
                        alerts.append(f"{alert_type} {full_name} has struck out {stat_val} batters today - {record_text}")
                    else:
                        alerts.append(f"{alert_type} {full_name} has given up {stat_val} {statMapped} today - {record_text}")
                else:
                    if alert_type == "" and stat == 'SO':
                        alert_type = "😬"
                    elif alert_type == "" and stat != 'SO':
                        alert_type = "🏆"
                    if stat == 'SO':
                        alerts.append(f"{alert_type} {full_name} has struck out {stat_val} times today - {record_text}")
                    else:
                        alerts.append(f"{alert_type} {full_name} has {stat_val} {statMapped} today - {record_text}")
            
            # Only check threshold if no records were broken
            elif stat_val > min_threshold:
                if player_type == 'pitcher':
                    threshold = load_cached_threshold(stat, filename=PITCHER_CACHE_FILE)
                else:
                    threshold = load_cached_threshold(stat, filename=BATTER_CACHE_FILE)

                # Check if current stat exceeds threshold and hasn't been alerted for this threshold yet
                key = (player_id, stat)
                with seen_lock:
                    if key not in SEEN:
                        SEEN[key] = 0
                    
                    # Only alert if exceeding threshold for the first time
                    if stat_val > threshold and SEEN[key] < threshold:
                        debug_log(f"🚦 {full_name} exceeded threshold for {stat}: {stat_val} (threshold: {threshold})")
                        
                        if player_type == 'pitcher':
                            if stat == 'SO':
                                threshold_alerts.append(f"🚦 {full_name} has struck out {stat_val} batters against the {opponent_name_final} today!")
                            else:
                                threshold_alerts.append(f"🚦 {full_name} has given up {stat_val} {statMapped} to the {opponent_name_final} today!")
                        else:
                            if stat == 'SO':
                                threshold_alerts.append(f"🚦 {full_name} has struck out {stat_val} times against the {opponent_name_final} today!")
                            else:
                                threshold_alerts.append(f"🚦 {full_name} has {stat_val} {statMapped} against the {opponent_name_final} today!")
                        
                        SEEN[key] = stat_val
        
        # Send record alerts first (higher priority)
        if alerts:
            alert_msg = "\n".join(alerts)
            debug_log(alert_msg)
            send_discord_alert(alert_msg, DISCORD_WEBHOOK_URL)
            send_twitter_post("Hello", twitter_client, team_name)
            time.sleep(0.5)  # Short delay to avoid rate limiting
        
        # Send threshold alerts only if no record alerts were sent
        elif threshold_alerts:
            for alert in threshold_alerts:
                debug_log(alert)
                send_discord_alert(alert, DISCORD_WEBHOOK_URL)
                time.sleep(0.5)  # Short delay to avoid rate limiting
            
        # Update context records
        context_manager.update_context(player_id, player_type, context_records, context_filename)
            
    except Exception as e:
        debug_log(f"Error processing {player_type} {player_data.get('name', 'Unknown')}: {e}")               

class RateLimiter:
    """Enhanced rate limiter with peak hour adaptation and circuit breaker"""
    def __init__(self):
        # More reasonable limits for MLB Stats API
        self.base_limits = {
            'calls_per_minute': 30,   # Increased from 10
            'calls_per_hour': 1000    # Increased from 200
        }
        
        self.calls_minute = deque()
        self.calls_hour = deque()
        self.lock = threading.Lock()
        self.consecutive_failures = 0
        self.circuit_breaker_until = 0
        
        # Add minimum delay between calls
        self.last_call_time = 0
        self.min_delay = 1.0  # Minimum 1 second between calls
        
    def get_current_limits(self):
        """Adjust limits based on current time (peak hours)"""
        current_hour = datetime.now().hour
        
        # Peak baseball hours (6 PM - 11 PM ET)
        if 18 <= current_hour <= 23:
            return {
                'calls_per_minute': 40,
                'calls_per_hour': 1200
            }
        # Off-peak hours
        else:
            return self.base_limits
    
    def is_circuit_breaker_active(self):
        """Check if circuit breaker is active"""
        return time.time() < self.circuit_breaker_until
    
    def can_make_call(self):
        """Enhanced call checking with circuit breaker and minimum delay"""
        if self.is_circuit_breaker_active():
            return False
        
        # Check minimum delay between calls
        now = time.time()
        if now - self.last_call_time < self.min_delay:
            return False
            
        limits = self.get_current_limits()
        
        with self.lock:
            self._clean_old_calls(now)
            return (len(self.calls_minute) < limits['calls_per_minute'] and 
                   len(self.calls_hour) < limits['calls_per_hour'])
    
    def record_success(self):
        """Record successful API call"""
        now = time.time()
        with self.lock:
            self.calls_minute.append(now)
            self.calls_hour.append(now)
            self.consecutive_failures = 0  # Reset failure count
            self.last_call_time = now
    
    def record_failure(self):
        """Record failed API call and activate circuit breaker if needed"""
        self.consecutive_failures += 1
        self.last_call_time = time.time()
        
        # Activate circuit breaker after 3 consecutive failures (reduced from 5)
        if self.consecutive_failures >= 3:
            backoff_time = min(60 * (2 ** (self.consecutive_failures - 3)), 300)  # Max 5 minutes
            self.circuit_breaker_until = time.time() + backoff_time
            debug_log(f"🚨 Circuit breaker activated for {backoff_time} seconds (failures: {self.consecutive_failures})")
    
    def _clean_old_calls(self, now):
        """Clean old calls from tracking"""
        while self.calls_minute and self.calls_minute[0] < now - 60:
            self.calls_minute.popleft()
        while self.calls_hour and self.calls_hour[0] < now - 3600:
            self.calls_hour.popleft()
    
    def wait_if_needed(self):
        """Enhanced waiting with exponential backoff"""
        if self.is_circuit_breaker_active():
            wait_time = self.circuit_breaker_until - time.time()
            debug_log(f"⏸️ Circuit breaker active, waiting {wait_time:.1f} seconds")
            time.sleep(min(wait_time, 60))  # Cap wait at 1 minute per check
            return
        
        # Handle minimum delay between calls
        now = time.time()
        time_since_last = now - self.last_call_time
        if time_since_last < self.min_delay:
            time.sleep(self.min_delay - time_since_last)
        
        # Handle rate limits
        backoff = 1
        while not self.can_make_call():
            now = time.time()
            limits = self.get_current_limits()
            
            with self.lock:
                self._clean_old_calls(now)
                
                wait_time = 0
                if len(self.calls_minute) >= limits['calls_per_minute']:
                    wait_time = max(wait_time, 60 - (now - self.calls_minute[0]))
                if len(self.calls_hour) >= limits['calls_per_hour']:
                    wait_time = max(wait_time, 3600 - (now - self.calls_hour[0]))
            
            if wait_time > 0:
                actual_wait = min(wait_time + backoff, 30)  # Cap at 30 seconds
                debug_log(f"⏱️ Rate limit reached, waiting {actual_wait:.1f} seconds")
                time.sleep(actual_wait)
                backoff = min(backoff * 1.2, 10)  # Smaller exponential backoff
            else:
                break
    
    def get_stats(self):
        now = time.time()
        with self.lock:
            self._clean_old_calls(now) 
            limits = self.get_current_limits()
            return {
                'calls_last_minute': len(self.calls_minute),
                'calls_last_hour': len(self.calls_hour),
                'minute_limit': limits['calls_per_minute'],
                'hour_limit': limits['calls_per_hour'],
                'circuit_breaker_active': self.is_circuit_breaker_active(),
                'consecutive_failures': self.consecutive_failures,
                'time_since_last_call': now - self.last_call_time
            }
    
    def reset_circuit_breaker(self):
        """Manual reset of circuit breaker for testing"""
        self.circuit_breaker_until = 0
        self.consecutive_failures = 0
        debug_log("🔄 Circuit breaker manually reset")

# Replace the old rate_limiter initialization
rate_limiter = RateLimiter()
# =============================================================================
# 2. SMART POLLING INTERVALS
# =============================================================================

class SmartPoller:
    """Intelligent polling with dynamic intervals based on game state"""
    
    def __init__(self):
        self.game_states = {}  # game_pk -> game state info
        self.last_schedule_check = None
        self.schedule_cache = {}
        self.schedule_cache_duration = 300  # 5 minutes
        
        # Polling intervals in seconds
        self.intervals = {
            'no_games': 600,        # 5 minutes when no games scheduled
            'pre_game': 300,        # 5 minutes before games start
            'active_low': 30,       # 30 seconds when few active games
            'active_high': 15,      # 15 seconds when many active games
            'post_game': 300,       # 5 minutes after games end
            'late_night': 600       # 5 hours late at night and early mornings
        }
    
    def get_poll_interval(self, games=None):
        """Determine optimal polling interval based on current game state"""
        now = datetime.now()
        
        # Late night/early morning - less frequent polling
        if now.hour < 10 and now.hour > 2:
            return self.intervals['late_night']
        
        if not games:
            return self.intervals['no_games']
        
        # Categorize games by status
        pre_games = []
        active_games = []
        final_games = []
        
        for game in games:
            status = game.get('status', {}).get('abstractGameState', '')
            if status == 'Preview':
                pre_games.append(game)
            elif status == 'Live':
                active_games.append(game)
            elif status == 'Final':
                final_games.append(game)
        
        # Determine interval based on game activity
        if active_games:
            if len(active_games) >= 5:
                return self.intervals['active_high']
            else:
                return self.intervals['active_low']
        elif pre_games:
            return self.intervals['pre_game']
        else:
            return self.intervals['post_game']
    
    def should_check_schedule(self):
        """Check if we need to fetch the schedule again"""
        if not self.last_schedule_check:
            return True
        
        time_since_check = time.time() - self.last_schedule_check
        return time_since_check > self.schedule_cache_duration
    
    def update_schedule_cache(self, games):
        """Update the cached schedule"""
        self.schedule_cache = {game['gamePk']: game for game in games}
        self.last_schedule_check = time.time()

# Initialize smart poller
smart_poller = SmartPoller()

# =============================================================================
# 3. CHANGE DETECTION SYSTEM
# =============================================================================

class ChangeDetector:
    """Detect meaningful changes in player stats to avoid redundant processing"""
    
    def __init__(self):
        self.player_snapshots = {}  # (player_id, game_pk) -> last known stats
        self.game_snapshots = {}    # game_pk -> last known game state
        self.lock = threading.Lock()
    
    def cleanup_old_data(self, active_game_pks):
        """Remove data for games that are no longer active"""
        with self.lock:
            # Clean player snapshots
            keys_to_remove = []
            for (player_id, game_pk) in self.player_snapshots.keys():
                if game_pk not in active_game_pks:
                    keys_to_remove.append((player_id, game_pk))
            
            for key in keys_to_remove:
                del self.player_snapshots[key]
            
            # Clean game snapshots
            game_keys_to_remove = []
            for game_pk in self.game_snapshots.keys():
                if game_pk not in active_game_pks:
                    game_keys_to_remove.append(game_pk)
            
            for key in game_keys_to_remove:
                del self.game_snapshots[key]

# Initialize change detector
change_detector = ChangeDetector()
# Main monitoring loop - optimized with box scores

def get_memory_usage():
    """Get current memory usage - AWS compatible"""
    try:
        import resource
        process = resource.Process()
        return process.memory_info().rss / 1024 / 1024  # MB
    except ImportError:
        # Fallback for environments without psutil
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # MB

def main():
    """Main loop with all optimizations applied"""
    debug_log("🚀 Starting optimized baseball monitor...")
    
    while True:
        loop_start = time.time()
        # Determine current date
        eastern_time = get_eastern_time()
        if eastern_time.hour < 6:
            eastern_time = eastern_time - timedelta(days=1)
        today_str = eastern_time.strftime("%Y-%m-%d")
        
        try:
            # Fetch schedule (with caching)
            games = fetch_schedule(today_str)
            
            # Get optimal polling interval
            poll_interval = smart_poller.get_poll_interval(games)
            
            # Filter for active games
            active_games = [
                game for game in games 
                if game.get('status', {}).get('abstractGameState') == 'Live'
            ]
            
            if not active_games:
                debug_log(f"✅ No active games. Next check in {poll_interval} seconds")
                cleanup_old_alerts()
                
                # IMPORTANT: Don't process any boxscores when no games are active
                # Just sleep and continue to next iteration
                time.sleep(poll_interval)
                continue
            
            debug_log(f"📊 Processing {len(active_games)} active games (interval: {poll_interval}s)")
            
            # Only process games when there are actually active games
            active_game_pks = [game['gamePk'] for game in active_games]
            all_pitchers = []
            all_batters = []
            
            # Fetch box scores with optimizations
            with ThreadPoolExecutor(max_workers=2) as executor:  # Reduced workers for rate limiting
                future_to_game = {
                    executor.submit(fetch_boxscore_data, game['gamePk']): game 
                    for game in active_games
                }
                
                for future in as_completed(future_to_game):
                    try:
                        pitchers, batters = future.result()
                        all_pitchers.extend(pitchers)
                        all_batters.extend(batters)
                    except Exception as e:
                        debug_log(f"Error processing game: {e}")
            
            # Clean up old change detection data
            change_detector.cleanup_old_data(active_game_pks)
            
            # Process players (only those with changes)
            if all_pitchers or all_batters:
                debug_log(f"⚾ Processing {len(all_pitchers)} pitchers and {len(all_batters)} batters with changes")
                
                with ThreadPoolExecutor(max_workers=3) as executor:
                    futures = []
                    for pitcher in all_pitchers:
                        future = executor.submit(process_player_boxscore, pitcher, 'pitcher')
                        futures.append(future)
                    
                    for batter in all_batters:
                        future = executor.submit(process_player_boxscore, batter, 'batter')
                        futures.append(future)
                    
                    for future in as_completed(futures):
                        try:
                            future.result()
                        except Exception as e:
                            debug_log(f"Error in player processing: {e}")
            else:
                debug_log("✅ No player stat changes detected")
            
            # Show rate limiting stats only when there are active games
            stats = rate_limiter.get_stats()
            debug_log(f"📈 API calls: {stats['calls_last_minute']}/min, {stats['calls_last_hour']}/hour")
            if stats['circuit_breaker_active']:
                debug_log(f"🚨 Circuit breaker is active! Failures: {stats['consecutive_failures']}")
            
        except Exception as e:
            debug_log(f"❌ Error in optimized main loop: {e}")
            poll_interval = 60  # Fallback interval
        
        # Smart sleep with minimum interval
        elapsed = time.time() - loop_start
        sleep_time = max(poll_interval - elapsed, 5)  # Minimum 5 second interval
        
        cleanup_old_alerts()
        time.sleep(sleep_time)

if __name__ == "__main__":
    main()