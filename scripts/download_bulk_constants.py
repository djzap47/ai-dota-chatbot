"""
Download bulk Dota 2 constants (heroes, items, abilities, hero_abilities, aghs_desc)
from the dotaconstants CDN into app/data/.

Usage:
    python scripts/download_bulk_constants.py
"""

import json
from pathlib import Path
import requests

DATA_DIR = Path(__file__).resolve().parents[1] / "app" / "data"
CDN_BASE = "https://unpkg.com/dotaconstants/build"
FILES = ("heroes.json", "items.json", "abilities.json", "ability_ids.json", "hero_abilities.json", "aghs_desc.json")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print("Fetching bulk Dota 2 constants from dotaconstants CDN...")
    for fname in FILES:
        res = requests.get(f"{CDN_BASE}/{fname}", timeout=20)
        res.raise_for_status()
        payload = res.json()
        with open(DATA_DIR / fname, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        print(f"  Saved {fname} ({len(payload)} entries)")
    print("Saved all bulk Dota constants to app/data/ successfully.")


if __name__ == "__main__":
    main()
