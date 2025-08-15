from pybaseball import pitching_stats, batting_stats
import pandas as pd
import json
import os
from datetime import datetime

# Threshold caching and loading
def cache_pitcher_thresholds(stats_list, season=None, granularity='season', filename="pitcher_thresholds.json"):
    thresholds = {}
    if granularity in ['team', 'game']:
        all_dfs = []
        for year in range(2010, 2026):
            try:
                df = pitching_stats(year)
                df['Season'] = year
                all_dfs.append(df)
            except:
                continue
        df = pd.concat(all_dfs)
        for stat in stats_list:
            if granularity == 'team':
                thresholds[stat] = df.groupby('Team')[stat].quantile(0.99).to_dict()
            elif granularity == 'game':
                # dr = df[df['G'] > 0]  # Only include pitchers who appeared in games
                df = df[df['IP'] > 100]  # Only include pitchers who appeared in games
                df['per_game_' + stat] = df[stat] / df['G']
                thresholds[stat] = df['per_game_' + stat].quantile(0.99)
    else:
        raise ValueError("Unsupported granularity level")

    with open(filename, "w") as f:
        json.dump(thresholds, f)

def cache_batter_thresholds(stats_list, season=None, granularity='season', filename="batter_thresholds.json"):
    thresholds = {}
    if granularity in ['team', 'game']:
        all_dfs = []
        for year in range(2010, 2026):
            try:
                df = batting_stats(year)
                df['Season'] = year
                all_dfs.append(df)
            except:
                continue
        df = pd.concat(all_dfs)
        for stat in stats_list:
            if granularity == 'team':
                thresholds[stat] = df.groupby('Team')[stat].quantile(0.99).to_dict()
            elif granularity == 'game':
                df = df[df['G'] > 90]  # Only include batters who appeared in games
                df['per_game_' + stat] = df[stat] / df['G']
                thresholds[stat] = df['per_game_' + stat].quantile(0.99)
    else:
        raise ValueError("Unsupported granularity level")

    with open(filename, "w") as f:
        json.dump(thresholds, f)

def load_cached_threshold(stat, context=None, filename="thresholds.json"):
    if not os.path.exists(filename):
        raise FileNotFoundError("Threshold cache file not found. Run cache_thresholds() first.")
    with open(filename, "r") as f:
        thresholds = json.load(f)
    if isinstance(thresholds[stat], dict):
        if context is None or context not in thresholds[stat]:
            raise ValueError("Context key required for granular thresholds")
        return thresholds[stat][context]
    else:
        return thresholds[stat]