#!/usr/bin/env python3
"""
MLB Pitcher Context Records Builder
Uses box score data from MLB API for fast context record generation
"""
import requests
import time
from datetime import datetime
from functools import lru_cache
from pybaseball import playerid_reverse_lookup

# Configuration
STATS = ['BB', 'SO', 'H', 'HR', 'ER']
REQUEST_DELAY = 0.5  # Seconds between API calls to be respectful

# Session for connection pooling
session = requests.Session()
session.headers.update({'User-Agent': 'MLB-Context-Builder/1.0'})

@lru_cache(maxsize=128)
def normalize_team_name(name):
    """Normalize team names with LRU cache for performance"""
    if not name:
        return "Unknown"
        
    team_mapping = {
        # Full names to normalized
        'arizona diamondbacks': 'arizona diamondbacks',
        'atlanta braves': 'atlanta braves',
        'baltimore orioles': 'baltimore orioles',
        'boston red sox': 'boston red sox',
        'chicago cubs': 'chicago cubs',
        'chicago white sox': 'chicago white sox',
        'cincinnati reds': 'cincinnati reds',
        'cleveland guardians': 'cleveland guardians',
        'cleveland indians': 'cleveland guardians',  # Historical name
        'colorado rockies': 'colorado rockies',
        'detroit tigers': 'detroit tigers',
        'houston astros': 'houston astros',
        'kansas city royals': 'kansas city royals',
        'los angeles angels': 'los angeles angels',
        'los angeles dodgers': 'los angeles dodgers',
        'miami marlins': 'miami marlins',
        'milwaukee brewers': 'milwaukee brewers',
        'minnesota twins': 'minnesota twins',
        'new york mets': 'new york mets',
        'new york yankees': 'new york yankees',
        'oakland athletics': 'oakland athletics',
        'philadelphia phillies': 'philadelphia phillies',
        'pittsburgh pirates': 'pittsburgh pirates',
        'san diego padres': 'san diego padres',
        'san francisco giants': 'san francisco giants',
        'seattle mariners': 'seattle mariners',
        'st. louis cardinals': 'st. louis cardinals',
        'tampa bay rays': 'tampa bay rays',
        'texas rangers': 'texas rangers',
        'toronto blue jays': 'toronto blue jays',
        'washington nationals': 'washington nationals',
        'montreal expos': 'montreal expos',  # Historical
        
        # Abbreviations
        'az': 'arizona diamondbacks', 'ari': 'arizona diamondbacks',
        'atl': 'atlanta braves', 'bal': 'baltimore orioles',
        'bos': 'boston red sox', 'chc': 'chicago cubs',
        'cws': 'chicago white sox', 'cin': 'cincinnati reds',
        'cle': 'cleveland guardians', 'col': 'colorado rockies',
        'det': 'detroit tigers', 'hou': 'houston astros',
        'kc': 'kansas city royals', 'laa': 'los angeles angels',
        'lad': 'los angeles dodgers', 'mia': 'miami marlins',
        'mil': 'milwaukee brewers', 'min': 'minnesota twins',
        'nym': 'new york mets', 'nyy': 'new york yankees',
        'oak': 'oakland athletics', 'phi': 'philadelphia phillies',
        'pit': 'pittsburgh pirates', 'sd': 'san diego padres',
        'sf': 'san francisco giants', 'sea': 'seattle mariners',
        'stl': 'st. louis cardinals', 'tb': 'tampa bay rays',
        'tex': 'texas rangers', 'tor': 'toronto blue jays',
        'wsh': 'washington nationals', 'was': 'washington nationals',
    }
    
    normalized = name.strip().lower()
    return team_mapping.get(normalized, normalized)

def get_player_info(player_id):
    """Get player name and debut year"""
    try:
        player_info = playerid_reverse_lookup([player_id])
        if not player_info.empty:
            first_name = player_info.iloc[0]['name_first']
            last_name = player_info.iloc[0]['name_last']
            debut_year = int(player_info.iloc[0].get('mlb_played_first', datetime.now().year - 5))
            return first_name, last_name, debut_year
    except Exception as e:
        print(f"Error looking up player info for ID {player_id}: {e}")
    
    return None, None, None

def get_pitcher_game_logs(player_id, start_year=None, end_year=None):
    """Get pitcher game logs from MLB API"""
    if not start_year:
        start_year = datetime.now().year - 10
    if not end_year:
        end_year = datetime.now().year
    
    print(f"Fetching game logs for pitcher {player_id} from {start_year} to {end_year}...")
    
    try:
        # MLB API endpoint for pitcher game logs
        url = f"https://statsapi.mlb.com/api/v1/people/{player_id}/stats"
        params = {
            'stats': 'gameLog',
            'gameType': 'R',  # Regular season only
            'seasons': ','.join(str(y) for y in range(start_year, end_year + 1))
        }
        
        response = session.get(url, params=params, timeout=15)
        response.raise_for_status()
        
        data = response.json()
        
        # Extract game logs
        stats_data = data.get('stats', [])
        if not stats_data:
            print(f"No game log data found for pitcher {player_id}")
            return []
            
        game_logs = stats_data[0].get('splits', [])
        print(f"Found {len(game_logs)} games for pitcher {player_id}")
        
        return game_logs
        
    except requests.exceptions.RequestException as e:
        print(f"Error fetching game logs for pitcher {player_id}: {e}")
        return []
    except Exception as e:
        print(f"Unexpected error fetching game logs for pitcher {player_id}: {e}")
        return []

def build_context_records(player_id, game_logs, first_name, last_name):
    """Build context records from game logs"""
    context_records = {
        "month_best": {stat: {} for stat in STATS},
        "team_best": {stat: {} for stat in STATS},
        "opponent_best": {stat: {} for stat in STATS},
        "career_best": {stat: 0 for stat in STATS},
        "metadata": {
            "player_id": player_id,
            "name": f"{first_name} {last_name}",
            "games_processed": len(game_logs),
            "last_updated": datetime.now().isoformat(),
            "date_range": {
                "first_game": None,
                "last_game": None
            }
        }
    }
    
    if not game_logs:
        return context_records
    
    print(f"Building context records for {first_name} {last_name}...")
    
    # Track date range
    dates = []
    
    for game in game_logs:
        try:
            game_stats = game.get('stat', {})
            date_str = game.get('date', '')
            opponent_info = game.get('opponent', {})
            team_info = game.get('team', {})
            
            # Skip if missing essential data
            if not date_str or not opponent_info or not team_info:
                continue
                
            # Parse date for month
            try:
                game_date = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                month_name = game_date.strftime("%B")
                dates.append(date_str)
            except Exception as e:
                print(f"Error parsing date {date_str}: {e}")
                continue
                
            # Extract team and opponent names
            team_name = team_info.get('name', 'Unknown')
            opponent_name = opponent_info.get('name', 'Unknown')
            
            # Extract pitching stats with proper field names
            pitching_stats = {
                'BB': int(game_stats.get('baseOnBalls', 0)),
                'SO': int(game_stats.get('strikeOuts', 0)),
                'H': int(game_stats.get('hits', 0)),
                'HR': int(game_stats.get('homeRuns', 0)),
                'ER': int(game_stats.get('earnedRuns', 0))
            }
            
            # Update all context records for each stat
            for stat in STATS:
                stat_val = pitching_stats[stat]
                
                if stat_val <= 0:
                    continue
                
                # Career best
                context_records["career_best"][stat] = max(
                    context_records["career_best"][stat], stat_val)
                
                # Monthly best
                if month_name not in context_records["month_best"][stat]:
                    context_records["month_best"][stat][month_name] = 0
                context_records["month_best"][stat][month_name] = max(
                    context_records["month_best"][stat][month_name], stat_val)
                
                # Team best
                normalized_team = normalize_team_name(team_name)
                if normalized_team not in context_records["team_best"][stat]:
                    context_records["team_best"][stat][normalized_team] = 0
                context_records["team_best"][stat][normalized_team] = max(
                    context_records["team_best"][stat][normalized_team], stat_val)
                
                # Opponent best
                normalized_opponent = normalize_team_name(opponent_name)
                if normalized_opponent not in context_records["opponent_best"][stat]:
                    context_records["opponent_best"][stat][normalized_opponent] = 0
                context_records["opponent_best"][stat][normalized_opponent] = max(
                    context_records["opponent_best"][stat][normalized_opponent], stat_val)
                    
        except Exception as e:
            print(f"Error processing game data: {e}")
            continue
    
    # Update metadata with date range
    if dates:
        dates.sort()
        context_records["metadata"]["date_range"]["first_game"] = dates[0]
        context_records["metadata"]["date_range"]["last_game"] = dates[-1]
    
    return context_records


def build_pitcher_context(player_id, start_year=None, end_year=None):
    """Main function to build context records for a pitcher"""
    print(f"Starting context build for pitcher ID: {player_id}")
    
    # Get player information
    first_name, last_name, debut_year = get_player_info(player_id)
    if not first_name:
        print(f"❌ Could not find player information for ID: {player_id}")
        return None
    
    print(f"Building context for: {first_name} {last_name} (debut: {debut_year})")
    
    # Use debut year if start_year not specified
    if not start_year:
        start_year = debut_year
    
    # Add small delay to be respectful to MLB API
    time.sleep(REQUEST_DELAY)
    
    # Get game logs
    game_logs = get_pitcher_game_logs(player_id, start_year, end_year)
    if not game_logs:
        print(f"❌ No game logs found for {first_name} {last_name}")
        return None
    
    # Build context records
    context_records = build_context_records(player_id, game_logs, first_name, last_name)
    
    return context_records