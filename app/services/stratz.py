import requests
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from app.config import settings
from app.models import Hero, HeroStat
from app.database import SessionLocal

STRATZ_API_URL = "https://api.stratz.com/graphql"

def get_headers() -> dict:
    token = settings.STRATZ_API_KEY
    if not token:
        raise ValueError("STRATZ_API_KEY is not set in the environment variables.")
    return {
        "Authorization": f"Bearer {token}",
        "User-Agent": "STRATZ_API",
        "Content-Type": "application/json"
    }

def fetch_hero_stats() -> dict:
    """
    Fetch hero definitions (including official Valve roles) and 
    the latest single-day Immortal statistics from STRATZ GraphQL API.
    """
    query = """
    query {
      constants {
        heroes {
          id
          displayName
          roles {
            roleId
          }
        }
      }
      heroStats {
        winDay(bracketIds: [IMMORTAL], gameModeIds: [ALL_PICK_RANKED], take: 7) {
          heroId
          day
          winCount
          matchCount
        }
        winHour(bracketIds: [IMMORTAL], gameModeIds: [ALL_PICK_RANKED], take: 36) {
          heroId
          hour
          winCount
          matchCount
        }
      }
    }
    """

    response = requests.post(STRATZ_API_URL, json={'query': query}, headers=get_headers(), timeout=30)
    
    if response.status_code != 200:
        raise Exception(f"STRATZ API returned {response.status_code}: {response.text}")
        
    data = response.json()
    
    if 'errors' in data:
        raise Exception(f"STRATZ API Error: {data['errors']}")

    heroes_data = data['data']['constants']['heroes']
    stats_data = data['data']['heroStats']['winDay']
    hours_data = data['data']['heroStats'].get('winHour') or []
    
    # Map hero metadata: {hero_id: {'name': displayName, 'roles': 'CARRY, ESCAPE, ...'}}
    hero_meta = {}
    for hero in heroes_data:
        h_id = hero['id']
        name = hero['displayName']
        roles_list = [r['roleId'] for r in (hero.get('roles') or []) if r and 'roleId' in r]
        roles_str = ", ".join(roles_list)
        hero_meta[h_id] = {
            'name': name,
            'roles': roles_str
        }
    
    # Aggregate pure Immortal Ranked All Pick games over the freshest ~48-60h live window (latest completed day + live hours), clipped to active patch
    all_days = {stat['day'] for stat in stats_data if 'day' in stat}
    all_hours = {h['hour'] for h in hours_data if 'hour' in h}
    latest_day = max(all_days, default=None)
    now_ref = max(all_hours) if all_hours else ((latest_day + 86400) if latest_day is not None else 0)
    recent_floor = latest_day if latest_day is not None else (now_ref - 2 * 86400 if now_ref else 0)
    patch_ts = 0
    try:
        from app.services.live_dota import live_engine
        live_engine.ensure_fresh_patch()
        patch_ts = live_engine.active_patch_timestamp or 0
    except Exception:
        pass
    window_start = max(recent_floor, patch_ts)
    hour_floor = max(window_start, (latest_day + 86400) if latest_day is not None else 0)

    agg_counts = {}
    for stat in stats_data:
        if stat.get('day', 0) < window_start:
            continue
        hero_id = stat['heroId']
        prev = agg_counts.get(hero_id, (0, 0))
        agg_counts[hero_id] = (prev[0] + stat.get('matchCount', 0), prev[1] + stat.get('winCount', 0))

    for hr in hours_data:
        if hr.get('hour', 0) < hour_floor:
            continue
        hero_id = hr['heroId']
        prev = agg_counts.get(hero_id, (0, 0))
        agg_counts[hero_id] = (prev[0] + hr.get('matchCount', 0), prev[1] + hr.get('winCount', 0))

    if not agg_counts and latest_day is not None:
        for stat in stats_data:
            if stat.get('day') == latest_day:
                hero_id = stat['heroId']
                prev = agg_counts.get(hero_id, (0, 0))
                agg_counts[hero_id] = (prev[0] + stat.get('matchCount', 0), prev[1] + stat.get('winCount', 0))

    stats_map = {}
    for hero_id, (match_count, win_count) in agg_counts.items():
        win_rate = round((win_count / match_count * 100), 2) if match_count > 0 else 0.0
        stats_map[hero_id] = {
            'match_count': match_count,
            'win_count': win_count,
            'win_rate': win_rate
        }
        
    return {
        'heroes': hero_meta,
        'stats': stats_map,
        'latest_day': latest_day
    }


def sync_hero_stats(db: Session) -> int:
    """
    Fetch latest data from STRATZ and upsert into Supabase.
    Guarantees exactly ONE up-to-date stat record per hero.
    """
    data = fetch_hero_stats()
    hero_meta = data['heroes']
    stats_map = data['stats']
    
    updated_count = 0
    
    for hero_id, meta in hero_meta.items():
        # 1. Upsert Hero with official roles
        hero = db.query(Hero).filter(Hero.id == hero_id).first()
        if hero:
            hero.name = meta['name']
            hero.roles = meta['roles']
        else:
            hero = Hero(id=hero_id, name=meta['name'], roles=meta['roles'])
            db.add(hero)
            
        # 2. Upsert HeroStat for the latest day
        if hero_id in stats_map:
            stat_data = stats_map[hero_id]
            stat = db.query(HeroStat).filter(HeroStat.hero_id == hero_id).first()
            if stat:
                stat.hero_name = meta['name']
                stat.match_count = stat_data['match_count']
                stat.win_count = stat_data['win_count']
                stat.win_rate = stat_data['win_rate']
                stat.recorded_at = func.now()
            else:
                stat = HeroStat(
                    hero_id=hero_id,
                    hero_name=meta['name'],
                    match_count=stat_data['match_count'],
                    win_count=stat_data['win_count'],
                    win_rate=stat_data['win_rate']
                )
                db.add(stat)
            updated_count += 1
            
    db.commit()
    return updated_count


def run_scraper_task() -> int:
    """Entrypoint that manages its own database session (for cron jobs or CLI)."""
    db = SessionLocal()
    try:
        return sync_hero_stats(db)
    finally:
        db.close()
