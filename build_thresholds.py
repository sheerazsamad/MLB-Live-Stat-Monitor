from pybaseball import playerid_lookup
import os
from main_module import cache_pitcher_thresholds, cache_batter_thresholds

THRESHOLD_FOLDER = 'thresholds'
os.makedirs(THRESHOLD_FOLDER, exist_ok=True)

if __name__ == "__main__":
    def get_pitcher_id(first_name, last_name):
        return playerid_lookup(last_name, first_name)['key_mlbam'].values[0]

    pitcher_id = None  # Use None to calculate thresholds based on league-wide data

    stats_to_cache_pitcher = ['BB', 'SO', 'H', 'ER', 'HR']
    stats_to_cache_batter = ['H', 'RBI', 'HR', 'BB', 'SO', '1B', '2B', '3B', 'SB']

    # Game-level thresholds
    cache_pitcher_thresholds(
        stats_list=stats_to_cache_pitcher,
        granularity='game',
        filename=os.path.join(THRESHOLD_FOLDER, 'pitcher_threshold.json')
    )

    cache_batter_thresholds(
        stats_list=stats_to_cache_batter,
        granularity='game',
        filename=os.path.join(THRESHOLD_FOLDER, 'batter_threshold.json')
    )