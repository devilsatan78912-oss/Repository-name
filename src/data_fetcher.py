"""Public sports data fetcher with built-in consistent fallback datasets and caching."""

from __future__ import annotations

import copy
import json
import math
import random
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

from src.config import (
    CACHE_FILE_PATH,
    MLB_API_BASE_URL,
    NBA_API_BASE_URL,
    SOCCER_API_BASE_URL,
    SPORTS_DATA_MODE,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Built-in Consistent Fallback Datasets (Basketball / Baseball / Soccer)
# ---------------------------------------------------------------------------

BUILTIN_TEAMS: Dict[str, Dict[str, Dict[str, Any]]] = {
    "basketball": {
        "BOS": {
            "id": "BOS",
            "name": "Boston Celtics",
            "zh_name": "波士頓塞爾提克",
            "elo": 1685.0,
            "off_rating": 122.4,
            "def_rating": 110.8,
            "pace": 98.2,
            "tactical_style": "Pace & Space (五外拉開)",
            "record": "24-7",
            "recent_results": ["W", "W", "L", "W", "W", "W", "W", "L", "W", "W"],
            "rest_days": 2,
            "venue": {
                "name": "TD Garden",
                "altitude_ft": 20,
                "indoor": True,
                "home_crowd_boost": 0.78,
                "pace_factor": 1.01,
                "weather": "室內恆溫",
            },
            "roster": [
                {"id": "tatum", "name": "Jayson Tatum", "pos": "SF", "usage": 0.30, "impact": 6.4, "vorp": 4.8, "status": "Active", "synergy": ["brown", "white"]},
                {"id": "brown", "name": "Jaylen Brown", "pos": "SG", "usage": 0.28, "impact": 4.6, "vorp": 3.5, "status": "Active", "synergy": ["tatum", "holiday"]},
                {"id": "porzingis", "name": "Kristaps Porzingis", "pos": "C", "usage": 0.22, "impact": 4.1, "vorp": 3.0, "status": "Questionable", "synergy": ["tatum", "white"]},
                {"id": "white", "name": "Derrick White", "pos": "PG", "usage": 0.19, "impact": 4.3, "vorp": 3.2, "status": "Active", "synergy": ["tatum", "holiday"]},
                {"id": "holiday", "name": "Jrue Holiday", "pos": "PG", "usage": 0.17, "impact": 3.4, "vorp": 2.6, "status": "Active", "synergy": ["brown", "white"]},
            ],
        },
        "DEN": {
            "id": "DEN",
            "name": "Denver Nuggets",
            "zh_name": "丹佛金塊",
            "elo": 1645.0,
            "off_rating": 118.9,
            "def_rating": 113.5,
            "pace": 97.4,
            "tactical_style": "Half-Court Post (高位策應)",
            "record": "20-11",
            "recent_results": ["W", "L", "W", "W", "L", "W", "W", "W", "L", "W"],
            "rest_days": 1,
            "venue": {
                "name": "Ball Arena",
                "altitude_ft": 5280,
                "indoor": True,
                "home_crowd_boost": 0.85,
                "pace_factor": 1.03,
                "weather": "高海拔室內 (5,280 ft)",
            },
            "roster": [
                {"id": "jokic", "name": "Nikola Jokic", "pos": "C", "usage": 0.31, "impact": 8.2, "vorp": 6.5, "status": "Active", "synergy": ["murray", "gordon"]},
                {"id": "murray", "name": "Jamal Murray", "pos": "PG", "usage": 0.26, "impact": 3.9, "vorp": 3.1, "status": "Active", "synergy": ["jokic", "mpj"]},
                {"id": "gordon", "name": "Aaron Gordon", "pos": "PF", "usage": 0.18, "impact": 3.2, "vorp": 2.4, "status": "Out", "synergy": ["jokic"]},
                {"id": "mpj", "name": "Michael Porter Jr.", "pos": "SF", "usage": 0.21, "impact": 2.8, "vorp": 2.1, "status": "Active", "synergy": ["jokic", "murray"]},
                {"id": "braun", "name": "Christian Braun", "pos": "SG", "usage": 0.15, "impact": 2.1, "vorp": 1.6, "status": "Active", "synergy": ["jokic"]},
            ],
        },
        "OKC": {
            "id": "OKC",
            "name": "Oklahoma City Thunder",
            "zh_name": "奧克拉荷馬雷霆",
            "elo": 1678.0,
            "off_rating": 119.5,
            "def_rating": 107.6,
            "pace": 100.8,
            "tactical_style": "Switch-Heavy Transition (壓迫轉換)",
            "record": "25-6",
            "recent_results": ["W", "W", "W", "W", "L", "W", "W", "W", "W", "W"],
            "rest_days": 2,
            "venue": {
                "name": "Paycom Center",
                "altitude_ft": 1200,
                "indoor": True,
                "home_crowd_boost": 0.80,
                "pace_factor": 1.02,
                "weather": "室內恆溫",
            },
            "roster": [
                {"id": "sga", "name": "Shai Gilgeous-Alexander", "pos": "PG", "usage": 0.33, "impact": 7.8, "vorp": 6.0, "status": "Active", "synergy": ["jdub", "holmgren"]},
                {"id": "jdub", "name": "Jalen Williams", "pos": "SF", "usage": 0.25, "impact": 4.9, "vorp": 3.8, "status": "Active", "synergy": ["sga", "dort"]},
                {"id": "holmgren", "name": "Chet Holmgren", "pos": "C", "usage": 0.21, "impact": 4.7, "vorp": 3.6, "status": "Out", "synergy": ["sga", "jdub"]},
                {"id": "dort", "name": "Luguentz Dort", "pos": "SG", "usage": 0.15, "impact": 2.6, "vorp": 1.9, "status": "Active", "synergy": ["sga", "jdub"]},
                {"id": "hartenstein", "name": "Isaiah Hartenstein", "pos": "C", "usage": 0.16, "impact": 3.5, "vorp": 2.7, "status": "Active", "synergy": ["sga"]},
            ],
        },
        "LAL": {
            "id": "LAL",
            "name": "Los Angeles Lakers",
            "zh_name": "洛杉磯湖人",
            "elo": 1592.0,
            "off_rating": 115.6,
            "def_rating": 114.8,
            "pace": 99.1,
            "tactical_style": "Paint Dominance (禁區雙星)",
            "record": "18-13",
            "recent_results": ["L", "W", "W", "L", "L", "W", "W", "L", "W", "L"],
            "rest_days": 1,
            "venue": {
                "name": "Crypto.com Arena",
                "altitude_ft": 285,
                "indoor": True,
                "home_crowd_boost": 0.72,
                "pace_factor": 1.00,
                "weather": "室內恆溫",
            },
            "roster": [
                {"id": "lebron", "name": "LeBron James", "pos": "SF", "usage": 0.29, "impact": 5.5, "vorp": 4.4, "status": "Active", "synergy": ["ad", "reaves"]},
                {"id": "ad", "name": "Anthony Davis", "pos": "C", "usage": 0.28, "impact": 6.1, "vorp": 4.9, "status": "Questionable", "synergy": ["lebron", "reaves"]},
                {"id": "reaves", "name": "Austin Reaves", "pos": "SG", "usage": 0.22, "impact": 2.9, "vorp": 2.2, "status": "Active", "synergy": ["lebron", "ad"]},
                {"id": "hachimura", "name": "Rui Hachimura", "pos": "PF", "usage": 0.17, "impact": 1.8, "vorp": 1.3, "status": "Active", "synergy": ["lebron"]},
                {"id": "vanderbilt", "name": "Jarred Vanderbilt", "pos": "PF", "usage": 0.12, "impact": 1.9, "vorp": 1.4, "status": "Out", "synergy": ["ad"]},
            ],
        },
        "GSW": {
            "id": "GSW",
            "name": "Golden State Warriors",
            "zh_name": "金州勇士",
            "elo": 1605.0,
            "off_rating": 116.4,
            "def_rating": 112.1,
            "pace": 100.4,
            "tactical_style": "Motion Offense (無球跑動)",
            "record": "19-12",
            "recent_results": ["W", "L", "L", "W", "W", "L", "W", "W", "L", "W"],
            "rest_days": 2,
            "venue": {
                "name": "Chase Center",
                "altitude_ft": 20,
                "indoor": True,
                "home_crowd_boost": 0.76,
                "pace_factor": 1.02,
                "weather": "室內恆溫",
            },
            "roster": [
                {"id": "curry", "name": "Stephen Curry", "pos": "PG", "usage": 0.31, "impact": 6.2, "vorp": 4.9, "status": "Active", "synergy": ["draymond", "wiggins"]},
                {"id": "draymond", "name": "Draymond Green", "pos": "PF", "usage": 0.16, "impact": 3.6, "vorp": 2.8, "status": "Active", "synergy": ["curry"]},
                {"id": "wiggins", "name": "Andrew Wiggins", "pos": "SF", "usage": 0.21, "impact": 2.7, "vorp": 2.0, "status": "Active", "synergy": ["curry"]},
                {"id": "kuminga", "name": "Jonathan Kuminga", "pos": "PF", "usage": 0.23, "impact": 2.3, "vorp": 1.7, "status": "Questionable", "synergy": ["curry"]},
                {"id": "podz", "name": "Brandin Podziemski", "pos": "SG", "usage": 0.17, "impact": 1.9, "vorp": 1.5, "status": "Active", "synergy": ["curry", "draymond"]},
            ],
        },
        "MIL": {
            "id": "MIL",
            "name": "Milwaukee Bucks",
            "zh_name": "密爾瓦基公鹿",
            "elo": 1618.0,
            "off_rating": 117.2,
            "def_rating": 113.0,
            "pace": 99.6,
            "tactical_style": "Pick & Roll Rim Attack (擋拆衝框)",
            "record": "19-12",
            "recent_results": ["L", "L", "W", "W", "W", "L", "W", "W", "W", "L"],
            "rest_days": 1,
            "venue": {
                "name": "Fiserv Forum",
                "altitude_ft": 617,
                "indoor": True,
                "home_crowd_boost": 0.74,
                "pace_factor": 1.00,
                "weather": "室內恆溫",
            },
            "roster": [
                {"id": "giannis", "name": "Giannis Antetokounmpo", "pos": "PF", "usage": 0.34, "impact": 7.6, "vorp": 5.9, "status": "Active", "synergy": ["lillard", "lopez"]},
                {"id": "lillard", "name": "Damian Lillard", "pos": "PG", "usage": 0.29, "impact": 4.8, "vorp": 3.7, "status": "Active", "synergy": ["giannis"]},
                {"id": "middleton", "name": "Khris Middleton", "pos": "SF", "usage": 0.22, "impact": 2.9, "vorp": 2.1, "status": "Questionable", "synergy": ["giannis"]},
                {"id": "lopez", "name": "Brook Lopez", "pos": "C", "usage": 0.16, "impact": 2.8, "vorp": 2.0, "status": "Active", "synergy": ["giannis"]},
                {"id": "portis", "name": "Bobby Portis", "pos": "PF", "usage": 0.20, "impact": 1.9, "vorp": 1.4, "status": "Active", "synergy": ["lillard"]},
            ],
        },
    },
    "baseball": {
        "LAD": {
            "id": "LAD",
            "name": "Los Angeles Dodgers",
            "zh_name": "洛杉磯道奇",
            "elo": 1640.0,
            "runs_per_game": 5.35,
            "runs_allowed": 3.85,
            "tactical_style": "Power + High OBP (長打高上壘)",
            "record": "98-64",
            "recent_results": ["W", "W", "L", "W", "W", "W", "L", "W", "W", "W"],
            "rest_days": 1,
            "venue": {
                "name": "Dodger Stadium",
                "park_factor": 0.99,
                "altitude_ft": 515,
                "roof_type": "Open",
                "wind_mph": 7,
                "wind_direction": "Out to CF",
                "temp_f": 74,
                "home_crowd_boost": 0.72,
            },
            "roster": [
                {"id": "ohtani", "name": "Shohei Ohtani", "pos": "DH", "usage": 0.28, "impact": 8.9, "vorp": 7.4, "status": "Active", "synergy": ["betts", "freeman"]},
                {"id": "betts", "name": "Mookie Betts", "pos": "SS", "usage": 0.24, "impact": 6.2, "vorp": 5.1, "status": "Active", "synergy": ["ohtani", "freeman"]},
                {"id": "freeman", "name": "Freddie Freeman", "pos": "1B", "usage": 0.23, "impact": 5.6, "vorp": 4.6, "status": "Questionable", "synergy": ["ohtani", "betts"]},
                {"id": "glasnow", "name": "Tyler Glasnow", "pos": "SP", "usage": 0.26, "impact": 4.5, "vorp": 3.8, "status": "Out", "synergy": ["smith"]},
                {"id": "yamamoto", "name": "Yoshinobu Yamamoto", "pos": "SP", "usage": 0.25, "impact": 4.2, "vorp": 3.4, "status": "Active", "synergy": ["ohtani"]},
            ],
        },
        "NYY": {
            "id": "NYY",
            "name": "New York Yankees",
            "zh_name": "紐約洋基",
            "elo": 1618.0,
            "runs_per_game": 5.12,
            "runs_allowed": 4.05,
            "tactical_style": "Three True Outcomes (全壘打火力)",
            "record": "94-68",
            "recent_results": ["W", "L", "W", "W", "L", "W", "W", "L", "W", "W"],
            "rest_days": 1,
            "venue": {
                "name": "Yankee Stadium",
                "park_factor": 1.04,
                "altitude_ft": 55,
                "roof_type": "Open",
                "wind_mph": 11,
                "wind_direction": "Out to RF",
                "temp_f": 68,
                "home_crowd_boost": 0.78,
            },
            "roster": [
                {"id": "judge", "name": "Aaron Judge", "pos": "CF", "usage": 0.30, "impact": 9.8, "vorp": 8.2, "status": "Active", "synergy": ["soto"]},
                {"id": "soto", "name": "Juan Soto", "pos": "RF", "usage": 0.26, "impact": 7.8, "vorp": 6.5, "status": "Active", "synergy": ["judge"]},
                {"id": "cole", "name": "Gerrit Cole", "pos": "SP", "usage": 0.28, "impact": 5.1, "vorp": 4.2, "status": "Active", "synergy": ["judge"]},
                {"id": "stanton", "name": "Giancarlo Stanton", "pos": "DH", "usage": 0.20, "impact": 2.4, "vorp": 1.8, "status": "Questionable", "synergy": ["judge"]},
                {"id": "rodon", "name": "Carlos Rodon", "pos": "SP", "usage": 0.22, "impact": 3.1, "vorp": 2.4, "status": "Active", "synergy": ["cole"]},
            ],
        },
        "ATL": {
            "id": "ATL",
            "name": "Atlanta Braves",
            "zh_name": "亞特蘭大勇士",
            "elo": 1595.0,
            "runs_per_game": 4.78,
            "runs_allowed": 3.92,
            "tactical_style": "Starting Pitching + Power (先發壓制)",
            "record": "89-73",
            "recent_results": ["L", "W", "W", "L", "W", "W", "L", "W", "L", "W"],
            "rest_days": 1,
            "venue": {
                "name": "Truist Park",
                "park_factor": 1.01,
                "altitude_ft": 1000,
                "roof_type": "Open",
                "wind_mph": 6,
                "wind_direction": "Crosswind",
                "temp_f": 76,
                "home_crowd_boost": 0.71,
            },
            "roster": [
                {"id": "acuna", "name": "Ronald Acuna Jr.", "pos": "RF", "usage": 0.28, "impact": 7.5, "vorp": 6.3, "status": "Out", "synergy": ["riley", "olson"]},
                {"id": "sale", "name": "Chris Sale", "pos": "SP", "usage": 0.28, "impact": 6.2, "vorp": 5.2, "status": "Active", "synergy": ["riley"]},
                {"id": "olson", "name": "Matt Olson", "pos": "1B", "usage": 0.23, "impact": 4.4, "vorp": 3.6, "status": "Active", "synergy": ["riley"]},
                {"id": "riley", "name": "Austin Riley", "pos": "3B", "usage": 0.23, "impact": 4.6, "vorp": 3.7, "status": "Questionable", "synergy": ["olson"]},
                {"id": "ozuna", "name": "Marcell Ozuna", "pos": "DH", "usage": 0.22, "impact": 4.8, "vorp": 3.9, "status": "Active", "synergy": ["olson"]},
            ],
        },
        "PHI": {
            "id": "PHI",
            "name": "Philadelphia Phillies",
            "zh_name": "費城費城人",
            "elo": 1610.0,
            "runs_per_game": 4.94,
            "runs_allowed": 4.02,
            "tactical_style": "Balanced Rotation + Bullpen (均衡輪值)",
            "record": "95-67",
            "recent_results": ["W", "W", "L", "L", "W", "W", "W", "L", "W", "W"],
            "rest_days": 1,
            "venue": {
                "name": "Citizens Bank Park",
                "park_factor": 1.03,
                "altitude_ft": 20,
                "roof_type": "Open",
                "wind_mph": 9,
                "wind_direction": "Out to LF",
                "temp_f": 70,
                "home_crowd_boost": 0.80,
            },
            "roster": [
                {"id": "harper", "name": "Bryce Harper", "pos": "1B", "usage": 0.27, "impact": 5.8, "vorp": 4.8, "status": "Active", "synergy": ["turner", "schwarber"]},
                {"id": "wheeler", "name": "Zack Wheeler", "pos": "SP", "usage": 0.29, "impact": 6.1, "vorp": 5.1, "status": "Active", "synergy": ["harper"]},
                {"id": "turner", "name": "Trea Turner", "pos": "SS", "usage": 0.24, "impact": 4.2, "vorp": 3.4, "status": "Active", "synergy": ["harper"]},
                {"id": "schwarber", "name": "Kyle Schwarber", "pos": "DH", "usage": 0.22, "impact": 3.9, "vorp": 3.1, "status": "Active", "synergy": ["harper"]},
                {"id": "nola", "name": "Aaron Nola", "pos": "SP", "usage": 0.25, "impact": 4.0, "vorp": 3.2, "status": "Active", "synergy": ["wheeler"]},
            ],
        },
        "HOU": {
            "id": "HOU",
            "name": "Houston Astros",
            "zh_name": "休士頓太空人",
            "elo": 1588.0,
            "runs_per_game": 4.65,
            "runs_allowed": 4.01,
            "tactical_style": "Contact & Low Strikeout (高擊球率)",
            "record": "88-73",
            "recent_results": ["W", "L", "W", "W", "W", "L", "L", "W", "W", "L"],
            "rest_days": 1,
            "venue": {
                "name": "Minute Maid Park",
                "park_factor": 1.00,
                "altitude_ft": 43,
                "roof_type": "Retractable Dome",
                "wind_mph": 0,
                "wind_direction": "Dome",
                "temp_f": 72,
                "home_crowd_boost": 0.74,
            },
            "roster": [
                {"id": "alvarez", "name": "Yordan Alvarez", "pos": "DH", "usage": 0.28, "impact": 6.0, "vorp": 5.0, "status": "Active", "synergy": ["altuve", "tucker"]},
                {"id": "altuve", "name": "Jose Altuve", "pos": "2B", "usage": 0.24, "impact": 4.1, "vorp": 3.3, "status": "Active", "synergy": ["alvarez"]},
                {"id": "tucker", "name": "Kyle Tucker", "pos": "RF", "usage": 0.25, "impact": 5.4, "vorp": 4.5, "status": "Questionable", "synergy": ["alvarez"]},
                {"id": "valdez", "name": "Framber Valdez", "pos": "SP", "usage": 0.27, "impact": 4.7, "vorp": 3.8, "status": "Active", "synergy": ["altuve"]},
                {"id": "hader", "name": "Josh Hader", "pos": "RP", "usage": 0.16, "impact": 2.9, "vorp": 2.3, "status": "Active", "synergy": ["valdez"]},
            ],
        },
        "COL": {
            "id": "COL",
            "name": "Colorado Rockies",
            "zh_name": "科羅拉多洛磯",
            "elo": 1442.0,
            "runs_per_game": 4.21,
            "runs_allowed": 5.62,
            "tactical_style": "High-Altitude Slugfest (高原打擊戰)",
            "record": "61-101",
            "recent_results": ["L", "L", "W", "L", "L", "L", "W", "L", "L", "L"],
            "rest_days": 1,
            "venue": {
                "name": "Coors Field",
                "park_factor": 1.15,
                "altitude_ft": 5200,
                "roof_type": "Open",
                "wind_mph": 12,
                "wind_direction": "Out to LF",
                "temp_f": 78,
                "home_crowd_boost": 0.65,
            },
            "roster": [
                {"id": "tovar", "name": "Ezequiel Tovar", "pos": "SS", "usage": 0.24, "impact": 3.6, "vorp": 2.8, "status": "Active", "synergy": ["doyle"]},
                {"id": "doyle", "name": "Brenton Doyle", "pos": "CF", "usage": 0.22, "impact": 3.8, "vorp": 3.0, "status": "Active", "synergy": ["tovar"]},
                {"id": "mcmahon", "name": "Ryan McMahon", "pos": "3B", "usage": 0.22, "impact": 3.0, "vorp": 2.3, "status": "Active", "synergy": ["tovar"]},
                {"id": "freeland", "name": "Kyle Freeland", "pos": "SP", "usage": 0.24, "impact": 1.8, "vorp": 1.2, "status": "Active", "synergy": ["doyle"]},
                {"id": "bryant", "name": "Kris Bryant", "pos": "DH", "usage": 0.18, "impact": 1.2, "vorp": 0.7, "status": "Out", "synergy": ["mcmahon"]},
            ],
        },
    },
    "soccer": {
        "MCI": {
            "id": "MCI",
            "name": "Manchester City",
            "zh_name": "曼城",
            "elo": 1865.0,
            "xg_for": 2.28,
            "xg_against": 0.94,
            "tactical_style": "Possession Control (高控球傳控)",
            "record": "12-3-3",
            "recent_results": ["W", "W", "D", "W", "L", "W", "W", "D", "W", "W"],
            "rest_days": 4,
            "venue": {
                "name": "Etihad Stadium",
                "pitch_quality": 0.97,
                "home_crowd_boost": 0.76,
                "weather": "陰天微風 (12°C)",
                "rain_prob": 0.25,
                "pitch_width_m": 68,
            },
            "roster": [
                {"id": "haaland", "name": "Erling Haaland", "pos": "ST", "usage": 0.30, "impact": 7.8, "vorp": 6.2, "status": "Active", "synergy": ["kdb", "foden"]},
                {"id": "rodri", "name": "Rodri", "pos": "CDM", "usage": 0.27, "impact": 8.1, "vorp": 6.6, "status": "Out", "synergy": ["kdb", "dias"]},
                {"id": "kdb", "name": "Kevin De Bruyne", "pos": "CAM", "usage": 0.25, "impact": 6.4, "vorp": 5.0, "status": "Questionable", "synergy": ["haaland", "foden"]},
                {"id": "foden", "name": "Phil Foden", "pos": "RW", "usage": 0.23, "impact": 5.6, "vorp": 4.4, "status": "Active", "synergy": ["haaland", "kdb"]},
                {"id": "dias", "name": "Ruben Dias", "pos": "CB", "usage": 0.20, "impact": 4.8, "vorp": 3.7, "status": "Active", "synergy": ["rodri"]},
            ],
        },
        "ARS": {
            "id": "ARS",
            "name": "Arsenal",
            "zh_name": "兵工廠 (阿森納)",
            "elo": 1848.0,
            "xg_for": 2.12,
            "xg_against": 0.86,
            "tactical_style": "Structured High Press (結構高壓逼搶)",
            "record": "12-4-2",
            "recent_results": ["W", "D", "W", "W", "W", "D", "W", "W", "L", "W"],
            "rest_days": 4,
            "venue": {
                "name": "Emirates Stadium",
                "pitch_quality": 0.98,
                "home_crowd_boost": 0.84,
                "weather": "晴朗涼爽 (14°C)",
                "rain_prob": 0.15,
                "pitch_width_m": 68,
            },
            "roster": [
                {"id": "saka", "name": "Bukayo Saka", "pos": "RW", "usage": 0.28, "impact": 7.2, "vorp": 5.8, "status": "Active", "synergy": ["odegaard", "havertz"]},
                {"id": "odegaard", "name": "Martin Odegaard", "pos": "CAM", "usage": 0.27, "impact": 6.9, "vorp": 5.5, "status": "Active", "synergy": ["saka", "rice"]},
                {"id": "saliba", "name": "William Saliba", "pos": "CB", "usage": 0.22, "impact": 6.1, "vorp": 4.9, "status": "Active", "synergy": ["rice"]},
                {"id": "rice", "name": "Declan Rice", "pos": "CDM", "usage": 0.24, "impact": 5.9, "vorp": 4.6, "status": "Active", "synergy": ["odegaard", "saliba"]},
                {"id": "havertz", "name": "Kai Havertz", "pos": "ST", "usage": 0.21, "impact": 4.4, "vorp": 3.3, "status": "Active", "synergy": ["saka", "odegaard"]},
            ],
        },
        "LIV": {
            "id": "LIV",
            "name": "Liverpool",
            "zh_name": "利物浦",
            "elo": 1872.0,
            "xg_for": 2.34,
            "xg_against": 0.92,
            "tactical_style": "Direct Counter-Press (垂直反搶)",
            "record": "14-3-1",
            "recent_results": ["W", "W", "W", "D", "W", "W", "W", "W", "D", "W"],
            "rest_days": 4,
            "venue": {
                "name": "Anfield",
                "pitch_quality": 0.96,
                "home_crowd_boost": 0.92,
                "weather": "微雨風大 (10°C)",
                "rain_prob": 0.55,
                "pitch_width_m": 68,
            },
            "roster": [
                {"id": "salah", "name": "Mohamed Salah", "pos": "RW", "usage": 0.30, "impact": 8.0, "vorp": 6.4, "status": "Active", "synergy": ["taa", "macallister"]},
                {"id": "vvd", "name": "Virgil van Dijk", "pos": "CB", "usage": 0.24, "impact": 6.8, "vorp": 5.4, "status": "Active", "synergy": ["alisson"]},
                {"id": "taa", "name": "Trent Alexander-Arnold", "pos": "RB", "usage": 0.23, "impact": 5.5, "vorp": 4.3, "status": "Active", "synergy": ["salah"]},
                {"id": "macallister", "name": "Alexis Mac Allister", "pos": "CM", "usage": 0.22, "impact": 5.2, "vorp": 4.1, "status": "Active", "synergy": ["salah"]},
                {"id": "alisson", "name": "Alisson Becker", "pos": "GK", "usage": 0.20, "impact": 5.4, "vorp": 4.4, "status": "Questionable", "synergy": ["vvd"]},
            ],
        },
        "CHE": {
            "id": "CHE",
            "name": "Chelsea",
            "zh_name": "切爾西",
            "elo": 1775.0,
            "xg_for": 1.98,
            "xg_against": 1.18,
            "tactical_style": "Vertical Transition (快速縱向轉換)",
            "record": "10-5-3",
            "recent_results": ["W", "W", "D", "W", "L", "W", "D", "W", "W", "D"],
            "rest_days": 3,
            "venue": {
                "name": "Stamford Bridge",
                "pitch_quality": 0.95,
                "home_crowd_boost": 0.77,
                "weather": "多雲 (13°C)",
                "rain_prob": 0.20,
                "pitch_width_m": 67,
            },
            "roster": [
                {"id": "palmer", "name": "Cole Palmer", "pos": "CAM", "usage": 0.30, "impact": 7.4, "vorp": 5.9, "status": "Active", "synergy": ["jackson", "caicedo"]},
                {"id": "caicedo", "name": "Moises Caicedo", "pos": "CDM", "usage": 0.24, "impact": 5.4, "vorp": 4.2, "status": "Active", "synergy": ["palmer"]},
                {"id": "jackson", "name": "Nicolas Jackson", "pos": "ST", "usage": 0.23, "impact": 4.5, "vorp": 3.4, "status": "Active", "synergy": ["palmer"]},
                {"id": "james", "name": "Reece James", "pos": "RB", "usage": 0.20, "impact": 4.3, "vorp": 3.3, "status": "Out", "synergy": ["palmer"]},
                {"id": "colwill", "name": "Levi Colwill", "pos": "CB", "usage": 0.19, "impact": 3.8, "vorp": 2.9, "status": "Active", "synergy": ["caicedo"]},
            ],
        },
        "AVL": {
            "id": "AVL",
            "name": "Aston Villa",
            "zh_name": "阿斯頓維拉",
            "elo": 1762.0,
            "xg_for": 1.76,
            "xg_against": 1.24,
            "tactical_style": "High Line Offside Trap (高位越位陷阱)",
            "record": "9-4-5",
            "recent_results": ["L", "W", "W", "D", "L", "W", "L", "W", "D", "W"],
            "rest_days": 3,
            "venue": {
                "name": "Villa Park",
                "pitch_quality": 0.94,
                "home_crowd_boost": 0.82,
                "weather": "微涼 (11°C)",
                "rain_prob": 0.30,
                "pitch_width_m": 68,
            },
            "roster": [
                {"id": "watkins", "name": "Ollie Watkins", "pos": "ST", "usage": 0.27, "impact": 5.6, "vorp": 4.4, "status": "Active", "synergy": ["rogers", "tielemans"]},
                {"id": "martinez", "name": "Emiliano Martinez", "pos": "GK", "usage": 0.22, "impact": 5.1, "vorp": 4.1, "status": "Active", "synergy": ["konsa"]},
                {"id": "tielemans", "name": "Youri Tielemans", "pos": "CM", "usage": 0.22, "impact": 4.4, "vorp": 3.4, "status": "Active", "synergy": ["watkins"]},
                {"id": "rogers", "name": "Morgan Rogers", "pos": "CAM", "usage": 0.21, "impact": 4.2, "vorp": 3.2, "status": "Active", "synergy": ["watkins"]},
                {"id": "konsa", "name": "Ezri Konsa", "pos": "CB", "usage": 0.19, "impact": 3.9, "vorp": 3.0, "status": "Questionable", "synergy": ["martinez"]},
            ],
        },
        "TOT": {
            "id": "TOT",
            "name": "Tottenham Hotspur",
            "zh_name": "熱刺",
            "elo": 1748.0,
            "xg_for": 2.02,
            "xg_against": 1.48,
            "tactical_style": "Ultra-High Press (極端高位逼搶)",
            "record": "8-3-7",
            "recent_results": ["W", "L", "L", "W", "W", "L", "D", "L", "W", "L"],
            "rest_days": 3,
            "venue": {
                "name": "Tottenham Hotspur Stadium",
                "pitch_quality": 0.98,
                "home_crowd_boost": 0.81,
                "weather": "陰涼 (12°C)",
                "rain_prob": 0.25,
                "pitch_width_m": 68,
            },
            "roster": [
                {"id": "son", "name": "Son Heung-min", "pos": "LW", "usage": 0.28, "impact": 6.0, "vorp": 4.7, "status": "Active", "synergy": ["maddison", "solanke"]},
                {"id": "maddison", "name": "James Maddison", "pos": "CAM", "usage": 0.25, "impact": 5.1, "vorp": 3.9, "status": "Active", "synergy": ["son"]},
                {"id": "vdv", "name": "Micky van de Ven", "pos": "CB", "usage": 0.22, "impact": 5.0, "vorp": 4.0, "status": "Out", "synergy": ["romero"]},
                {"id": "romero", "name": "Cristian Romero", "pos": "CB", "usage": 0.21, "impact": 4.7, "vorp": 3.7, "status": "Questionable", "synergy": ["vdv"]},
                {"id": "solanke", "name": "Dominic Solanke", "pos": "ST", "usage": 0.22, "impact": 4.2, "vorp": 3.2, "status": "Active", "synergy": ["son"]},
            ],
        },
    },
}

# Directed Weighted Matchup Edges (u -> v : positive means u suppresses / dominates v)
MATCHUP_EDGES: Dict[str, List[Dict[str, Any]]] = {
    "basketball": [
        {"from": "holiday", "to": "murray", "weight": 0.42, "note": "外線死亡纏繞壓制擋拆持球"},
        {"from": "holiday", "to": "curry", "weight": 0.35, "note": "繞掩護追防降低三分出手品質"},
        {"from": "jokic", "to": "porzingis", "weight": 0.48, "note": "低位噸位與策應懲罰瘦長型護框"},
        {"from": "jokic", "to": "ad", "weight": 0.34, "note": "高位拉開迫使禁區護框者離開籃下"},
        {"from": "dort", "to": "tatum", "weight": 0.38, "note": "強硬對抗干擾持球單打節奏"},
        {"from": "dort", "to": "lillard", "weight": 0.44, "note": "全場領防壓縮外線出手空間"},
        {"from": "sga", "to": "reaves", "weight": 0.52, "note": "突破第一步與中距離單打絕對錯位"},
        {"from": "giannis", "to": "draymond", "weight": 0.40, "note": "身材與轉換衝擊力壓制矮陣容"},
        {"from": "tatum", "to": "hachimura", "weight": 0.36, "note": "進攻端多層次錯位單打優勢"},
        {"from": "curry", "to": "lopez", "weight": 0.50, "note": "沉退防守遭無限外線拉開懲罰"},
        {"from": "ad", "to": "hartenstein", "weight": 0.32, "note": "機動性與中距離面框優勢"},
    ],
    "baseball": [
        {"from": "ohtani", "to": "rodon", "weight": 0.46, "note": "對速球型左投長打率顯著偏高"},
        {"from": "cole", "to": "freeman", "weight": 0.32, "note": "高角度速球與滑球組合壓制揮棒軌跡"},
        {"from": "judge", "to": "freeland", "weight": 0.58, "note": "高海拔球場對軟投派左投壓倒性長打"},
        {"from": "sale", "to": "harper", "weight": 0.44, "note": "左投大角度滑球有效克制左打長打"},
        {"from": "wheeler", "to": "alvarez", "weight": 0.36, "note": "內角伸卡球與外角滑球壓制拉打"},
        {"from": "valdez", "to": "judge", "weight": 0.30, "note": "極端滾地球率降低飛球全壘打風險"},
        {"from": "soto", "to": "yamamoto", "weight": 0.34, "note": "極致選球紀律迫使配球進入好球帶"},
        {"from": "harper", "to": "glasnow", "weight": 0.28, "note": "對高轉速速球具備優異球棒控制"},
    ],
    "soccer": [
        {"from": "saliba", "to": "haaland", "weight": 0.42, "note": "速度與身體對抗限制禁區搶點空間"},
        {"from": "salah", "to": "vdv", "weight": 0.34, "note": "利用高位防線身後空間打反擊"},
        {"from": "haaland", "to": "romero", "weight": 0.40, "note": "禁區制空權與衝刺壓制激進上搶中衛"},
        {"from": "vvd", "to": "havertz", "weight": 0.38, "note": "空中對抗與位置預判完全鎖死高點"},
        {"from": "palmer", "to": "konsa", "weight": 0.36, "note": "肋部半空間轉身直塞穿透高位越位線"},
        {"from": "saka", "to": "colwill", "weight": 0.35, "note": "右路內切與節奏變化製造一對一突破"},
        {"from": "rice", "to": "kdb", "weight": 0.33, "note": "大範圍掃蕩切斷中路直塞線路"},
        {"from": "son", "to": "taa", "weight": 0.39, "note": "高速前插攻擊進攻型邊後衛身後空檔"},
    ],
}


# Traditional Chinese team names for live ESPN API synchronization
ZH_TEAM_NAMES: Dict[str, Dict[str, str]] = {
    "basketball": {
        "ATL": "亞特蘭大老鷹", "BOS": "波士頓塞爾提克", "BKN": "布魯克林籃網", "CHA": "夏洛特黃蜂",
        "CHI": "芝加哥公牛", "CLE": "克里夫蘭騎士", "DAL": "達拉斯獨行俠", "DEN": "丹佛金塊",
        "DET": "底特律活塞", "GS": "金州勇士", "GSW": "金州勇士", "HOU": "休士頓火箭",
        "IND": "印第安納溜馬", "LAC": "洛杉磯快艇", "LAL": "洛杉磯湖人", "MEM": "曼斐斯灰熊",
        "MIA": "邁阿密熱火", "MIL": "密爾瓦基公鹿", "MIN": "明尼蘇達灰狼", "NO": "紐奧良鵜鶘",
        "NOP": "紐奧良鵜鶘", "NY": "紐約尼克", "NYK": "紐約尼克", "OKC": "奧克拉荷馬雷霆",
        "ORL": "奧蘭多魔術", "PHI": "費城 76 人", "PHX": "鳳凰城太陽", "POR": "波特蘭拓荒者",
        "SAC": "沙加緬度國王", "SA": "聖安東尼奧馬刺", "SAS": "聖安東尼奧馬刺", "TOR": "多倫多暴龍",
        "UTAH": "猶他爵士", "UTA": "猶他爵士", "WSH": "華盛頓巫師", "WAS": "華盛頓巫師",
    },
    "baseball": {
        "ARI": "亞利桑那響尾蛇", "ATL": "亞特蘭大勇士", "BAL": "巴爾的摩金鶯", "BOS": "波士頓紅襪",
        "CHC": "芝加哥小熊", "CHW": "芝加哥白襪", "CIN": "辛辛那提紅人", "CLE": "克里夫蘭守護者",
        "COL": "科羅拉多洛磯", "DET": "底特律老虎", "HOU": "休士頓太空人", "KC": "堪薩斯市皇家",
        "LAA": "洛杉磯天使", "LAD": "洛杉磯道奇", "MIA": "邁阿密馬林魚", "MIL": "密爾瓦基釀酒人",
        "MIN": "明尼蘇達雙城", "NYM": "紐約大都會", "NYY": "紐約洋基", "OAK": "奧克蘭運動家",
        "ATH": "運動家", "PHI": "費城費城人", "PIT": "匹茲堡海盜", "SD": "聖地牙哥教士",
        "SF": "舊金山巨人", "SEA": "西雅圖水手", "STL": "聖路易紅雀", "TB": "坦帕灣光芒",
        "TEX": "德州遊騎兵", "TOR": "多倫多藍鳥", "WSH": "華盛頓國民",
    },
    "soccer": {
        "ARS": "兵工廠 (阿森納)", "AVL": "阿斯頓維拉", "BHA": "布萊頓", "BOU": "伯恩茅斯",
        "BRE": "布倫特福德", "CHE": "切爾西", "CRY": "水晶宮", "EVE": "艾佛頓",
        "FUL": "富勒姆", "IPS": "伊普斯威奇", "LEE": "里茲聯", "LEI": "萊斯特城",
        "LIV": "利物浦", "MCI": "曼城", "MUN": "曼聯", "NEW": "紐卡索聯",
        "NFO": "諾丁漢森林", "SOU": "南安普頓", "SUN": "桑德蘭", "TOT": "熱刺",
        "WHU": "西漢姆聯", "WOL": "狼隊", "BUR": "伯恩利",
    },
}

# Real core star rosters for major live NBA teams beyond the 6 built-in featured teams
LIVE_NBA_STAR_ROSTERS: Dict[str, List[tuple[str, str, float, float]]] = {
    "NYK": [("Jalen Brunson", "PG", 0.31, 5.4), ("Karl-Anthony Towns", "C", 0.28, 4.9), ("Mikal Bridges", "SF", 0.22, 3.2), ("OG Anunoby", "PF", 0.20, 3.4), ("Josh Hart", "SG", 0.16, 2.8)],
    "SAS": [("Victor Wembanyama", "C", 0.32, 7.2), ("De'Aaron Fox", "PG", 0.28, 4.6), ("Devin Vassell", "SG", 0.23, 2.9), ("Stephon Castle", "PG", 0.20, 2.5), ("Jeremy Sochan", "PF", 0.18, 2.2)],
    "MIA": [("Bam Adebayo", "C", 0.26, 4.5), ("Tyler Herro", "SG", 0.28, 4.2), ("Andrew Wiggins", "SF", 0.22, 2.8), ("Jaime Jaquez Jr.", "SF", 0.20, 2.3), ("Terry Rozier", "PG", 0.21, 2.0)],
    "PHI": [("Joel Embiid", "C", 0.34, 6.8), ("Tyrese Maxey", "PG", 0.29, 5.1), ("Paul George", "SF", 0.25, 3.9), ("Kelly Oubre Jr.", "SG", 0.20, 2.2), ("Caleb Martin", "PF", 0.16, 1.9)],
    "MIN": [("Anthony Edwards", "SG", 0.32, 6.1), ("Julius Randle", "PF", 0.26, 3.7), ("Rudy Gobert", "C", 0.16, 4.3), ("Jaden McDaniels", "SF", 0.17, 2.4), ("Mike Conley", "PG", 0.16, 2.1)],
    "DAL": [("Kyrie Irving", "PG", 0.29, 5.0), ("Klay Thompson", "SG", 0.22, 2.5), ("P.J. Washington", "PF", 0.20, 2.4), ("Dereck Lively II", "C", 0.16, 2.7), ("Daniel Gafford", "C", 0.17, 2.5)],
    "PHX": [("Kevin Durant", "PF", 0.30, 5.6), ("Devin Booker", "SG", 0.30, 5.2), ("Bradley Beal", "SG", 0.23, 2.6), ("Tyus Jones", "PG", 0.16, 2.1), ("Grayson Allen", "SF", 0.16, 2.0)],
    "CLE": [("Donovan Mitchell", "SG", 0.31, 5.8), ("Evan Mobley", "PF", 0.23, 4.7), ("Darius Garland", "PG", 0.26, 4.2), ("Jarrett Allen", "C", 0.18, 3.8), ("Max Strus", "SF", 0.16, 2.1)],
    "MEM": [("Ja Morant", "PG", 0.31, 5.3), ("Jaren Jackson Jr.", "PF", 0.27, 4.6), ("Desmond Bane", "SG", 0.25, 3.8), ("Zach Edey", "C", 0.18, 2.3), ("Marcus Smart", "PG", 0.17, 2.1)],
    "ATL": [("Trae Young", "PG", 0.31, 5.0), ("Jalen Johnson", "PF", 0.25, 4.1), ("Dyson Daniels", "SG", 0.18, 3.1), ("De'Andre Hunter", "SF", 0.21, 2.4), ("Clint Capela", "C", 0.15, 2.0)],
}

# Normalize ESPN abbreviations to our built-in IDs where they differ
ESPN_ABBR_ALIAS: Dict[str, Dict[str, str]] = {
    "basketball": {"GS": "GSW", "NY": "NYK", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS"},
    "baseball": {},
    "soccer": {"MNC": "MCI"},
}


def _spread_to_novig_home_prob(odds_obj: Optional[Dict[str, Any]], home_abbr: str, sport: str) -> Optional[float]:
    """
    Convert ESPN closing/pre-game odds (moneyline or point spread) into vig-removed
    implied Home Win Probability (Market Baseline).
    """
    if not odds_obj or not isinstance(odds_obj, dict):
        return None
    # 1. Prefer vig-removed moneyline if present
    h_ml = (odds_obj.get("homeTeamOdds") or {}).get("moneyLine")
    a_ml = (odds_obj.get("awayTeamOdds") or {}).get("moneyLine")
    if isinstance(h_ml, (int, float)) and isinstance(a_ml, (int, float)) and h_ml != 0 and a_ml != 0:
        def ml_to_p(ml: float) -> float:
            return (-ml / (-ml + 100.0)) if ml < 0 else (100.0 / (ml + 100.0))
        ph_raw, pa_raw = ml_to_p(h_ml), ml_to_p(a_ml)
        if ph_raw + pa_raw > 0:
            return round(ph_raw / (ph_raw + pa_raw), 4)

    # 2. Fallback to point spread logistic conversion
    spread = odds_obj.get("spread")
    if isinstance(spread, (int, float)):
        # ESPN `spread` is from home team's perspective (negative = home favored)
        scale = 5.8 if sport == "basketball" else (1.55 if sport == "baseball" else 1.25)
        p_home = 1.0 / (1.0 + math.exp(max(-12.0, min(12.0, float(spread) / scale))))
        return round(max(0.05, min(0.95, p_home)), 4)

    # 3. Parse text details like "SA -5.5" or "BOS -6.5"
    details = (odds_obj.get("details") or "").strip()
    parts = details.split()
    if len(parts) == 2:
        fav_abbr, num_str = parts[0].upper(), parts[1]
        try:
            sp_val = float(num_str)
            # If away team is listed as favorite, home spread is +abs(sp_val)
            home_sp = sp_val if fav_abbr == home_abbr.upper() else abs(sp_val)
            scale = 5.8 if sport == "basketball" else (1.55 if sport == "baseball" else 1.25)
            p_home = 1.0 / (1.0 + math.exp(max(-12.0, min(12.0, home_sp / scale))))
            return round(max(0.05, min(0.95, p_home)), 4)
        except ValueError:
            pass
    return None


def _pregame_win_rate(record_str: str, won: bool, is_draw: bool) -> Optional[float]:
    """Compute leak-free pre-game season win rate by subtracting the game's own result from post-game record."""
    if not record_str or "-" not in record_str:
        return None
    parts = [int(p) for p in record_str.split("-") if p.isdigit()]
    if len(parts) == 2:
        w, l = parts
        if won:
            w = max(0, w - 1)
        else:
            l = max(0, l - 1)
        if w + l == 0:
            return None
        return round(w / (w + l), 4)
    if len(parts) == 3:
        w, d, l = parts
        if is_draw:
            d = max(0, d - 1)
        elif won:
            w = max(0, w - 1)
        else:
            l = max(0, l - 1)
        if w + d + l == 0:
            return None
        return round((w + 0.5 * d) / (w + d + l), 4)
    return None


def _parse_record_win_rate(record_str: str) -> Optional[float]:
    if not record_str or "-" not in record_str:
        return None
    parts = [p for p in record_str.split("-") if p.isdigit()]
    if len(parts) == 2:
        w, l = int(parts[0]), int(parts[1])
        return w / max(1, w + l)
    if len(parts) == 3:
        w, d, l = int(parts[0]), int(parts[1]), int(parts[2])
        return (w + 0.5 * d) / max(1, w + d + l)
    return None


def _format_taipei_time(iso_utc: str) -> tuple[str, str]:
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        tw_tz = timezone(timedelta(hours=8))
        tw = dt.astimezone(tw_tz)
        today_tw = datetime.now(tw_tz).date()
        delta_days = (tw.date() - today_tw).days
        if delta_days == 0:
            day_tag = "今日"
        elif delta_days == 1:
            day_tag = "明日"
        elif delta_days == 2:
            day_tag = "後天"
        elif delta_days < 0:
            day_tag = "近期"
        else:
            day_tag = f"{tw.month}/{tw.day}"
        return tw.strftime("%m/%d %H:%M (台北)"), day_tag
    except Exception:
        return iso_utc, "即將開賽"


class SportsDataFetcher:
    """Unified sports data interface with non-blocking live ESPN sync and local cache fallback."""

    def __init__(self, blocking_startup_sync: bool = False) -> None:
        self._teams: Dict[str, Dict[str, Dict[str, Any]]] = copy.deepcopy(BUILTIN_TEAMS)
        self._live_schedules: Dict[str, List[Dict[str, Any]]] = {
            "basketball": [],
            "baseball": [],
            "soccer": [],
        }
        self._schedule_synced_at: Dict[str, Optional[datetime]] = {
            "basketball": None,
            "baseball": None,
            "soccer": None,
        }
        self._last_sync_at: str = _utc_now_iso()
        self._data_source_status: Dict[str, str] = {
            "basketball": "local_fallback",
            "baseball": "local_fallback",
            "soccer": "local_fallback",
        }
        self._update_counter: int = 0
        self._load_cache_if_exists()
        if blocking_startup_sync:
            self._sync_all_live()
        else:
            # Non-blocking warm-up so Render/FastAPI boots instantly (<0.2s cold start)
            threading.Thread(target=self._sync_all_live, daemon=True).start()

    def _sync_all_live(self) -> None:
        for sp in ("basketball", "baseball", "soccer"):
            self.fetch_public_api_snapshot(sp, timeout=4.0)
        self.fetch_real_injuries("basketball", timeout=4.5)
        self._save_cache()

    def _load_cache_if_exists(self) -> None:
        if CACHE_FILE_PATH.exists():
            try:
                cached = json.loads(CACHE_FILE_PATH.read_text(encoding="utf-8"))
                if isinstance(cached, dict) and "teams" in cached:
                    for sport, teams in cached["teams"].items():
                        if sport in self._teams:
                            for tid, tdata in teams.items():
                                if tid in self._teams[sport]:
                                    self._teams[sport][tid].update(tdata)
                                else:
                                    self._teams[sport][tid] = tdata
                    if isinstance(cached.get("live_schedules"), dict):
                        for sp, games in cached["live_schedules"].items():
                            if sp in self._live_schedules and games:
                                self._live_schedules[sp] = games
                                self._data_source_status[sp] = cached.get("data_source_status", {}).get(sp, "live_api")
                    self._last_sync_at = cached.get("last_sync_at", self._last_sync_at)
            except Exception:
                pass

    def _save_cache(self) -> None:
        payload = {
            "last_sync_at": self._last_sync_at,
            "data_source_status": self._data_source_status,
            "live_schedules": self._live_schedules,
            "teams": self._teams,
        }
        try:
            CACHE_FILE_PATH.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def list_teams(self, sport: str) -> List[Dict[str, Any]]:
        sport = sport.lower()
        if sport not in self._teams:
            raise ValueError(f"Unsupported sport: {sport}")
        return list(self._teams[sport].values())

    def get_team(self, sport: str, team_id: str) -> Dict[str, Any]:
        sport = sport.lower()
        team_id = team_id.upper()
        if sport not in self._teams or team_id not in self._teams[sport]:
            raise ValueError(f"Unknown team {team_id} for sport {sport}")
        return copy.deepcopy(self._teams[sport][team_id])

    def get_matchup_edges(self, sport: str) -> List[Dict[str, Any]]:
        return copy.deepcopy(MATCHUP_EDGES.get(sport.lower(), []))

    def get_sync_meta(self) -> Dict[str, Any]:
        return {
            "last_sync_at": self._last_sync_at,
            "mode": SPORTS_DATA_MODE,
            "sources": dict(self._data_source_status),
            "update_counter": self._update_counter,
        }

    def get_live_schedule(self, sport: str) -> List[Dict[str, Any]]:
        sport = sport.lower()
        last_ts = self._schedule_synced_at.get(sport)
        now_utc = datetime.now(timezone.utc)
        # Auto-refresh if > 30 mins old or if a new Taipei calendar day has started
        tw_tz = timezone(timedelta(hours=8))
        needs_refresh = (
            last_ts is None
            or (now_utc - last_ts).total_seconds() >= 1800
            or last_ts.astimezone(tw_tz).date() != now_utc.astimezone(tw_tz).date()
        )
        if needs_refresh and SPORTS_DATA_MODE != "offline":
            self.fetch_public_api_snapshot(sport, timeout=4.0)
        return copy.deepcopy(self._live_schedules.get(sport, []))

    def _upsert_live_team(
        self,
        sport: str,
        raw_abbr: str,
        display_name: str,
        record_str: str,
        venue_name: Optional[str] = None,
    ) -> str:
        """Update existing team with live record/Elo, or synthesize a full profile for a new team."""
        tid = ESPN_ABBR_ALIAS.get(sport, {}).get(raw_abbr.upper(), raw_abbr.upper())
        win_rate = _parse_record_win_rate(record_str)
        zh_name = ZH_TEAM_NAMES.get(sport, {}).get(tid) or ZH_TEAM_NAMES.get(sport, {}).get(raw_abbr.upper()) or display_name

        if tid in self._teams[sport]:
            team = self._teams[sport][tid]
            if record_str:
                team["record"] = record_str
            if win_rate is not None:
                base_elo = 1750.0 if sport == "soccer" else 1550.0
                live_elo = base_elo + (win_rate - 0.5) * 340.0
                # Weight live season record strongly (70%) so current form reflects real standings
                team["elo"] = round(0.30 * team["elo"] + 0.70 * live_elo, 1)
            # Auto-upgrade any stale cached placeholder roster names to real stars / concise unique labels
            if any("核心主力 #" in p.get("name", "") for p in team.get("roster", [])):
                del self._teams[sport][tid]
            else:
                return tid

        # Build a consistent profile for teams dynamically discovered from ESPN live schedule
        wr = win_rate if win_rate is not None else 0.50
        base_elo = 1740.0 if sport == "soccer" else 1545.0
        elo = round(base_elo + (wr - 0.5) * 340.0, 1)

        # Deterministic recent 10-game sequence matching live win rate
        wins_10 = max(1, min(9, int(round(wr * 10))))
        recent = ["W" if (i * wins_10) % 10 < wins_10 else "L" for i in range(10)]

        star_vorp = round(2.5 + wr * 3.8, 1)
        sec_vorp = round(1.8 + wr * 2.6, 1)
        pos_list = (
            ["PG", "SG", "SF", "PF", "C"]
            if sport == "basketball"
            else (["SP", "DH", "SS", "1B", "CF"] if sport == "baseball" else ["ST", "CAM", "RW", "CDM", "CB"])
        )

        # Use real NBA star names when available, otherwise concise unique Chinese short-name labels (zero truncation collision!)
        short_zh = zh_name[-2:] if len(zh_name) >= 2 else tid
        if sport == "basketball" and tid in LIVE_NBA_STAR_ROSTERS:
            stars = LIVE_NBA_STAR_ROSTERS[tid]
            roster = [
                {
                    "id": f"{tid.lower()}_{idx + 1}",
                    "name": s_name,
                    "pos": s_pos,
                    "usage": s_usg,
                    "impact": round(s_vorp * 1.22, 1),
                    "vorp": s_vorp,
                    "status": "Active",
                    "synergy": [f"{tid.lower()}_2", f"{tid.lower()}_3"] if idx == 0 else ([f"{tid.lower()}_1"] if idx in (1, 2) else []),
                }
                for idx, (s_name, s_pos, s_usg, s_vorp) in enumerate(stars)
            ]
        else:
            role_tags = [
                (f"{short_zh}核心({pos_list[0]})", 0.29, round(star_vorp * 1.25, 1), star_vorp, [f"{tid.lower()}_2", f"{tid.lower()}_3"]),
                (f"{short_zh}副核({pos_list[1]})", 0.25, round(sec_vorp * 1.2, 1), sec_vorp, [f"{tid.lower()}_1"]),
                (f"{short_zh}主力({pos_list[2]})", 0.21, round(sec_vorp * 0.95, 1), round(sec_vorp * 0.8, 1), [f"{tid.lower()}_1"]),
                (f"{short_zh}輪換({pos_list[3]})", 0.18, round(sec_vorp * 0.75, 1), round(sec_vorp * 0.65, 1), []),
                (f"{short_zh}大鎖({pos_list[4]})", 0.16, round(sec_vorp * 0.7, 1), round(sec_vorp * 0.6, 1), []),
            ]
            roster = [
                {
                    "id": f"{tid.lower()}_{idx + 1}",
                    "name": r_name,
                    "pos": pos_list[idx],
                    "usage": r_usg,
                    "impact": r_imp,
                    "vorp": r_vorp,
                    "status": "Active",
                    "synergy": r_syn,
                }
                for idx, (r_name, r_usg, r_imp, r_vorp, r_syn) in enumerate(role_tags)
            ]

        if sport == "basketball":
            team_obj: Dict[str, Any] = {
                "id": tid,
                "name": display_name,
                "zh_name": zh_name,
                "elo": elo,
                "off_rating": round(112.0 + wr * 10.5, 1),
                "def_rating": round(118.0 - wr * 8.5, 1),
                "pace": 99.0,
                "tactical_style": "Live Synced Balanced (即時戰績同步)",
                "record": record_str or "即時賽程",
                "recent_results": recent,
                "rest_days": 1,
                "venue": {
                    "name": venue_name or f"{display_name} Home Arena",
                    "altitude_ft": 500,
                    "indoor": True,
                    "home_crowd_boost": 0.75,
                    "pace_factor": 1.00,
                    "weather": "室內恆溫",
                },
                "roster": roster,
            }
        elif sport == "baseball":
            team_obj = {
                "id": tid,
                "name": display_name,
                "zh_name": zh_name,
                "elo": elo,
                "runs_per_game": round(4.0 + wr * 1.4, 2),
                "runs_allowed": round(5.0 - wr * 1.3, 2),
                "tactical_style": "Live Synced Lineup (即時賽程同步)",
                "record": record_str or "季前/例行賽",
                "recent_results": recent,
                "rest_days": 1,
                "venue": {
                    "name": venue_name or f"{display_name} Ballpark",
                    "park_factor": 1.00,
                    "altitude_ft": 350,
                    "roof_type": "Open",
                    "wind_mph": 6,
                    "wind_direction": "Crosswind",
                    "temp_f": 70,
                    "home_crowd_boost": 0.72,
                },
                "roster": roster,
            }
        else:
            team_obj = {
                "id": tid,
                "name": display_name,
                "zh_name": zh_name,
                "elo": elo,
                "xg_for": round(1.2 + wr * 1.15, 2),
                "xg_against": round(1.7 - wr * 0.8, 2),
                "tactical_style": "Live Synced Tactical Setup (即時戰績同步)",
                "record": record_str or "即時賽程",
                "recent_results": recent,
                "rest_days": 3,
                "venue": {
                    "name": venue_name or f"{display_name} Stadium",
                    "pitch_quality": 0.95,
                    "home_crowd_boost": 0.78,
                    "weather": "多雲 (12°C)",
                    "rain_prob": 0.25,
                    "pitch_width_m": 68,
                },
                "roster": roster,
            }

        self._teams[sport][tid] = team_obj
        return tid

    def fetch_public_api_snapshot(self, sport: str, timeout: float = 4.0) -> Dict[str, Any]:
        """Fetch live public ESPN scoreboard & parse real upcoming matchups, records, and teams."""
        sport = sport.lower()
        url_map = {
            "basketball": f"{NBA_API_BASE_URL}/scoreboard",
            "baseball": "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard",
            "soccer": f"{SOCCER_API_BASE_URL}/scoreboard",
        }
        url = url_map.get(sport)
        if not url or SPORTS_DATA_MODE == "offline":
            self._data_source_status[sport] = "local_demo"
            return {"ok": False, "source": "local_demo", "events_count": 0}

        try:
            # Query default slate + today & tomorrow (single-day ?dates=YYYYMMDD)
            # so we always capture both today's and tomorrow's games every day.
            tw_tz = timezone(timedelta(hours=8))
            today_tw = datetime.now(tw_tz).date()
            query_urls = [
                url,
                f"{url}?dates={today_tw.strftime('%Y%m%d')}",
                f"{url}?dates={(today_tw + timedelta(days=1)).strftime('%Y%m%d')}",
            ]

            seen_ids = set()
            raw_events: List[Dict[str, Any]] = []
            with httpx.Client(timeout=timeout) as client:
                for q_url in query_urls:
                    try:
                        resp = client.get(q_url)
                        resp.raise_for_status()
                        for ev in resp.json().get("events", []):
                            eid = ev.get("id")
                            if eid and eid not in seen_ids:
                                seen_ids.add(eid)
                                raw_events.append(ev)
                    except Exception:
                        continue

            raw_events.sort(key=lambda e: e.get("date", ""))
            parsed_games: List[Dict[str, Any]] = []
            for ev in raw_events[:18]:
                comps = ev.get("competitions") or []
                if not comps:
                    continue
                comp = comps[0]
                competitors = comp.get("competitors") or []
                home_c = next((c for c in competitors if c.get("homeAway") == "home"), None)
                away_c = next((c for c in competitors if c.get("homeAway") == "away"), None)
                if not home_c or not away_c:
                    continue

                venue_name = (comp.get("venue") or {}).get("fullName")
                h_rec = ((home_c.get("records") or [{}])[0]).get("summary", "")
                a_rec = ((away_c.get("records") or [{}])[0]).get("summary", "")

                h_id = self._upsert_live_team(
                    sport,
                    home_c["team"]["abbreviation"],
                    home_c["team"]["displayName"],
                    h_rec,
                    venue_name=venue_name,
                )
                a_id = self._upsert_live_team(
                    sport,
                    away_c["team"]["abbreviation"],
                    away_c["team"]["displayName"],
                    a_rec,
                )

                start_tw, day_tag = _format_taipei_time(ev.get("date", ""))
                odds_list = comp.get("odds") or []
                odds_first = odds_list[0] if (odds_list and isinstance(odds_list[0], dict)) else None
                market_line = ""
                if odds_first:
                    det = odds_first.get("details") or ""
                    ou = odds_first.get("overUnder")
                    market_line = f"{det} · O/U {ou}" if (det and ou) else (det or (f"O/U {ou}" if ou else ""))
                mkt_home_prob = _spread_to_novig_home_prob(odds_first, home_c["team"]["abbreviation"], sport)
                parsed_games.append(
                    {
                        "event_id": ev.get("id", f"{h_id}-{a_id}"),
                        "sport": sport,
                        "start_time_utc": ev.get("date", ""),
                        "start_time_tw": start_tw,
                        "day_tag": day_tag,
                        "status": (ev.get("status", {}).get("type") or {}).get("shortDetail", "Scheduled"),
                        "venue": venue_name or self._teams[sport][h_id]["venue"]["name"],
                        "market_line": market_line,
                        "market_home_prob": round(mkt_home_prob * 100.0, 1) if mkt_home_prob is not None else None,
                        "home_id": h_id,
                        "home_zh": self._teams[sport][h_id]["zh_name"],
                        "home_record": self._teams[sport][h_id]["record"],
                        "away_id": a_id,
                        "away_zh": self._teams[sport][a_id]["zh_name"],
                        "away_record": self._teams[sport][a_id]["record"],
                    }
                )

            if parsed_games:
                self._live_schedules[sport] = parsed_games

            self._schedule_synced_at[sport] = datetime.now(timezone.utc)
            self._data_source_status[sport] = "live_api"
            self._last_sync_at = _utc_now_iso()
            return {"ok": True, "source": "live_api", "events_count": len(parsed_games)}
        except Exception as exc:
            self._data_source_status[sport] = "local_fallback"
            return {"ok": False, "source": "local_fallback", "error": str(exc)[:120], "events_count": 0}

    def fetch_real_injuries(self, sport: str = "basketball", timeout: float = 4.5) -> Dict[str, Any]:
        """Fetch real-time NBA injury report from public ESPN API and sync into team rosters."""
        sport = sport.lower()
        if sport != "basketball" or SPORTS_DATA_MODE == "offline":
            return {"ok": False, "updated_teams": 0}

        url = f"{NBA_API_BASE_URL}/injuries"
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()

            # Build lookup from team displayName -> team_id
            name_to_id = {t["name"].lower(): tid for tid, t in self._teams["basketball"].items()}
            updated_teams = 0
            total_injuries = 0

            for team_entry in data.get("injuries", []):
                t_name = (team_entry.get("displayName") or "").lower()
                tid = name_to_id.get(t_name)
                if not tid:
                    continue

                team = self._teams["basketball"][tid]
                raw_injs = team_entry.get("injuries") or []
                if not raw_injs:
                    continue

                # Keep base roster, remove previously injected ESPN injury rows to avoid duplicates
                base_roster = [p for p in team["roster"] if not p.get("from_espn_injury")]
                existing_names = {p["name"].lower(): p for p in base_roster}

                added = 0
                for inj in raw_injs[:4]:
                    ath = inj.get("athlete") or {}
                    p_name = ath.get("displayName")
                    if not p_name:
                        continue
                    raw_st = (inj.get("status") or "Questionable").strip()
                    norm_st = "Out" if "out" in raw_st.lower() else ("Doubtful" if "doubt" in raw_st.lower() else "Questionable")
                    pos = (ath.get("position") or {}).get("abbreviation", "F")
                    comment = (inj.get("shortComment") or "")[:70]

                    if p_name.lower() in existing_names:
                        existing_names[p_name.lower()]["status"] = norm_st
                        existing_names[p_name.lower()]["injury_note"] = comment
                    elif added < 3:
                        base_roster.append(
                            {
                                "id": f"espn_{tid.lower()}_{added}",
                                "name": p_name,
                                "pos": pos,
                                "usage": 0.18,
                                "impact": 2.4,
                                "vorp": 1.8,
                                "status": norm_st,
                                "synergy": [],
                                "from_espn_injury": True,
                                "injury_note": comment,
                            }
                        )
                        added += 1
                    total_injuries += 1

                team["roster"] = base_roster
                updated_teams += 1

            return {"ok": True, "updated_teams": updated_teams, "total_injuries": total_injuries}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:100], "updated_teams": 0}

    def refresh_market_and_injuries(self, simulate_shift: bool = True) -> List[Dict[str, Any]]:
        """
        Called by the 30-minute scheduler (or manual refresh).
        Attempts public API refresh, then applies realistic injury/weather updates in demo mode
        so win-rate delta (Δ%) tracking and alert banners can be observed live.
        """
        self._update_counter += 1
        changes: List[Dict[str, Any]] = []

        for sport in ("basketball", "baseball", "soccer"):
            self.fetch_public_api_snapshot(sport, timeout=2.5)
        self.fetch_real_injuries("basketball", timeout=3.5)

        if simulate_shift:
            # Deterministically cycle realistic pre-game status updates across sports
            scenarios = [
                ("basketball", "BOS", "porzingis", "Questionable", "Out", "賽前熱身評估未通過，狀態更新為 Out"),
                ("basketball", "BOS", "porzingis", "Out", "Active", "醫療團隊亮綠燈，確認復出先發"),
                ("basketball", "LAL", "ad", "Questionable", "Out", "左膝痠痛加劇，臨時休戰"),
                ("basketball", "LAL", "ad", "Out", "Active", "賽前投籃訓練正常，確認出賽"),
                ("baseball", "LAD", "freeman", "Questionable", "Out", "腳踝緊繃列入每日觀察休兵"),
                ("baseball", "LAD", "freeman", "Out", "Active", "打擊練習手感良好，重返先發打線"),
                ("soccer", "MCI", "kdb", "Questionable", "Active", "訓練恢復良好，進入首發名單"),
                ("soccer", "MCI", "kdb", "Active", "Out", "賽前肌肉緊繃臨時輪休"),
            ]
            # Pick 2 scenarios based on update counter so each refresh shows real observable movement
            picked_indices = [
                (self._update_counter - 1) % len(scenarios),
                (self._update_counter + 3) % len(scenarios),
            ]
            for idx in picked_indices:
                sport, tid, pid, _from_st, to_st, reason = scenarios[idx]
                team = self._teams[sport][tid]
                for player in team["roster"]:
                    if player["id"] == pid and player["status"] != to_st:
                        old_st = player["status"]
                        player["status"] = to_st
                        changes.append(
                            {
                                "sport": sport,
                                "team_id": tid,
                                "team_name": team["zh_name"],
                                "player": player["name"],
                                "old_status": old_st,
                                "new_status": to_st,
                                "reason": reason,
                            }
                        )
                        break

        self._last_sync_at = _utc_now_iso()
        self._save_cache()
        return changes

    def fetch_real_historical_games(
        self,
        sport: str,
        days: int = 30,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        Fetch real completed historical games from ESPN API (cached locally in data/).
        Returns chronologically sorted finished games with real scores for walk-forward backtesting.
        """
        sport = sport.lower()
        cache_path = CACHE_FILE_PATH.parent / f"real_history_{sport}.json"
        now_utc = datetime.now(timezone.utc)
        tw_tz = timezone(timedelta(hours=8))

        # Return fresh cache if < 6 hours old, same Taipei calendar day, and not forced
        if not force_refresh and cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                fetched_at = datetime.fromisoformat(cached.get("fetched_at", "2000-01-01T00:00:00+00:00"))
                same_tw_day = fetched_at.astimezone(tw_tz).date() == now_utc.astimezone(tw_tz).date()
                if same_tw_day and (now_utc - fetched_at).total_seconds() < 21600 and cached.get("days", 0) >= min(days, 30):
                    games = cached.get("games", [])
                    if len(games) >= 12:
                        return {"source": "live_espn_history", "games": games}
            except Exception:
                pass

        url_map = {
            "basketball": f"{NBA_API_BASE_URL}/scoreboard",
            "baseball": "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard",
            "soccer": f"{SOCCER_API_BASE_URL}/scoreboard",
        }
        base_url = url_map.get(sport)
        if not base_url or SPORTS_DATA_MODE == "offline":
            return {"source": "simulated_fallback", "games": self.get_historical_matches(sport, days=days)}

        lookback = min(35, max(18, days))
        tw_tz = timezone(timedelta(hours=8))
        today_tw = datetime.now(tw_tz).date()

        seen_ids = set()
        real_games: List[Dict[str, Any]] = []
        try:
            with httpx.Client(timeout=5.0) as client:
                for d in range(lookback, 0, -1):
                    day_str = (today_tw - timedelta(days=d)).strftime("%Y%m%d")
                    try:
                        resp = client.get(f"{base_url}?dates={day_str}")
                        resp.raise_for_status()
                        for ev in resp.json().get("events", []):
                            eid = ev.get("id")
                            if not eid or eid in seen_ids:
                                continue
                            if not (ev.get("status", {}).get("type") or {}).get("completed"):
                                continue
                            comps = ev.get("competitions") or []
                            if not comps:
                                continue
                            comp = comps[0]
                            cs = comp.get("competitors") or []
                            h = next((c for c in cs if c.get("homeAway") == "home"), None)
                            a = next((c for c in cs if c.get("homeAway") == "away"), None)
                            if not h or not a:
                                continue
                            try:
                                h_score = int(h.get("score", 0))
                                a_score = int(a.get("score", 0))
                            except ValueError:
                                continue

                            seen_ids.add(eid)
                            h_raw = h["team"]["abbreviation"].upper()
                            a_raw = a["team"]["abbreviation"].upper()
                            h_id = ESPN_ABBR_ALIAS.get(sport, {}).get(h_raw, h_raw)
                            a_id = ESPN_ABBR_ALIAS.get(sport, {}).get(a_raw, a_raw)
                            h_zh = ZH_TEAM_NAMES.get(sport, {}).get(h_id) or h["team"]["displayName"]
                            a_zh = ZH_TEAM_NAMES.get(sport, {}).get(a_id) or a["team"]["displayName"]

                            raw_ev_dt = ev.get("date") or ""
                            try:
                                ev_tw = datetime.fromisoformat(raw_ev_dt.replace("Z", "+00:00")).astimezone(tw_tz)
                                date_iso = ev_tw.date().isoformat()
                            except Exception:
                                date_iso = raw_ev_dt[:10] or f"{day_str[:4]}-{day_str[4:6]}-{day_str[6:]}"
                            is_draw = h_score == a_score
                            h_won = h_score > a_score
                            h_rec_str = ((h.get("records") or [{}])[0]).get("summary", "")
                            a_rec_str = ((a.get("records") or [{}])[0]).get("summary", "")
                            odds_list = comp.get("odds") or []
                            odds_first = odds_list[0] if (odds_list and isinstance(odds_list[0], dict)) else None
                            mkt_p = _spread_to_novig_home_prob(odds_first, h_raw, sport)
                            sp_code = {"basketball": "NBA", "baseball": "MLB", "soccer": "EPL"}.get(sport, sport.upper())
                            real_games.append(
                                {
                                    "match_id": f"REAL-{sp_code}-{eid}",
                                    "date": date_iso,
                                    "sport": sport,
                                    "home_id": h_id,
                                    "away_id": a_id,
                                    "home_name": h_zh,
                                    "away_name": a_zh,
                                    "home_score": h_score,
                                    "away_score": a_score,
                                    "margin": h_score - a_score,
                                    "actual_home_win": 1 if h_won else 0,
                                    "is_draw": is_draw,
                                    "home_pre_wr": _pregame_win_rate(h_rec_str, h_won, is_draw),
                                    "away_pre_wr": _pregame_win_rate(a_rec_str, (not h_won) and (not is_draw), is_draw),
                                    "market_home_prob": mkt_p,
                                }
                            )
                    except Exception:
                        continue
        except Exception:
            pass

        real_games.sort(key=lambda g: (g["date"], g["match_id"]))
        if len(real_games) >= 12:
            try:
                cache_path.write_text(
                    json.dumps(
                        {"fetched_at": now_utc.isoformat(), "days": lookback, "games": real_games},
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
            except Exception:
                pass
            return {"source": "live_espn_history", "games": real_games}

        return {"source": "simulated_fallback", "games": self.get_historical_matches(sport, days=days)}

    def get_historical_matches(self, sport: str, days: int = 90) -> List[Dict[str, Any]]:
        """
        Generate a deterministic, realistic historical match dataset for backtesting
        and Knowledge Vault post-mortem seeding.
        """
        sport = sport.lower()
        teams = list(self._teams[sport].values())
        rng = random.Random(f"hist-{sport}-v1")
        total_games = max(24, min(120, int(days * 0.9)))
        today = datetime.now(timezone.utc).date()

        matches: List[Dict[str, Any]] = []
        surprise_reasons = [
            "賽前臨時輪休/傷兵未及時更新",
            "主客場權重過高導致低估客隊",
            "低比分賽事受突發紅牌/失誤影響",
            "近期戰術狀態轉移失真",
        ]

        for i in range(total_games):
            day_offset = int((total_games - i) * (days / total_games))
            match_date = (today - timedelta(days=day_offset)).isoformat()
            home, away = rng.sample(teams, 2)

            # Base true probability derived from Elo + home advantage + minor random injury noise
            home_adv = 45.0 if sport != "soccer" else 65.0
            elo_diff = (home["elo"] + home_adv) - away["elo"]
            true_home_prob = 1.0 / (1.0 + math.pow(10.0, -elo_diff / 400.0))

            # Simulate occasional pre-game surprise (late scratch / red card / weather swing)
            surprise_event = None
            shock = 0.0
            if rng.random() < 0.14:
                surprise_event = rng.choice(surprise_reasons)
                shock = rng.uniform(-0.22, -0.10) if true_home_prob > 0.5 else rng.uniform(0.10, 0.22)

            realized_prob = max(0.05, min(0.95, true_home_prob + shock))
            home_won = 1 if rng.random() < realized_prob else 0

            # Simulated market implied probability (slightly noisy around true prob)
            market_home_prob = max(0.08, min(0.92, true_home_prob + rng.uniform(-0.045, 0.045)))

            sp_code = {"basketball": "NBA", "baseball": "MLB", "soccer": "EPL"}.get(sport, sport.upper())
            matches.append(
                {
                    "match_id": f"{sp_code}-{match_date}-{i:03d}",
                    "date": match_date,
                    "sport": sport,
                    "home_id": home["id"],
                    "away_id": away["id"],
                    "home_name": home["zh_name"],
                    "away_name": away["zh_name"],
                    "actual_home_win": home_won,
                    "market_home_prob": round(market_home_prob, 4),
                    "surprise_event": surprise_event,
                    "injury_noise_home": round(rng.uniform(0.0, 0.12), 3),
                    "injury_noise_away": round(rng.uniform(0.0, 0.12), 3),
                }
            )

        return matches
