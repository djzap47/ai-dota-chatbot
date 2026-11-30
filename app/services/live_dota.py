"""
Zero-Touch Live Dota 2 Intelligence Engine.
- Automatically detects new Valve patches and refreshes hero/item/patch metadata in memory.
- Fetches and caches live STRATZ Divine/Immortal role-specific item timings, talent rates,
  matchups, and Position 1-5 meta tier lists.
- Dynamically clusters mutually exclusive core item paths (e.g. Battle Fury vs Mjollnir,
  Radiance vs Desolator/Orchid) from real Immortal purchase curves—zero hardcoded hero builds.
- Dynamically computes situational counter-itemization against enemy drafts from ability mechanics.
"""

import json
import logging
import re
import time
from collections import defaultdict
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple

import requests

from app.config import settings
from app.services.item_graph import DotaItemGraph

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
VALVE_DATAFEED = "https://www.dota2.com/datafeed"
STRATZ_GQL = "https://api.stratz.com/graphql"
STEAM_CDN_HERO = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes"
STEAM_CDN_ITEM = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/items"
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DotaTracker/3.0"}

POS_ENUMS = ["POSITION_1", "POSITION_2", "POSITION_3", "POSITION_4", "POSITION_5"]
POS_NAMES = {
    "POSITION_1": "Pos 1 Carry",
    "POSITION_2": "Pos 2 Mid",
    "POSITION_3": "Pos 3 Offlane",
    "POSITION_4": "Pos 4 Soft Support",
    "POSITION_5": "Pos 5 Hard Support",
}

HERO_ALIASES = {
    "am": "anti-mage", "antimage": "anti-mage", "pa": "phantom assassin",
    "wk": "wraith king", "qop": "queen of pain", "sf": "shadow fiend",
    "ta": "templar assassin", "ck": "chaos knight", "dk": "dragon knight",
    "pl": "phantom lancer", "cm": "crystal maiden", "wd": "witch doctor",
    "ss": "shadow shaman", "od": "outworld devourer", "dp": "death prophet",
    "ns": "night stalker", "sb": "spirit breaker", "bara": "spirit breaker",
    "bh": "bounty hunter", "et": "elder titan", "ww": "winter wyvern",
    "mk": "monkey king", "pb": "primal beast", "np": "nature's prophet",
    "furion": "nature's prophet", "ls": "lifestealer", "naix": "lifestealer",
    "wr": "windranger", "aa": "ancient apparition", "tb": "terrorblade",
    "lc": "legion commander", "kotl": "keeper of the light", "potm": "mirana",
    "fv": "faceless void", "void": "faceless void", "aw": "arc warden",
    "wisp": "io", "necro": "necrophos", "alch": "alchemist", "jugg": "juggernaut",
    "jug": "juggernaut", "mag": "magnus", "pango": "pangolier", "timber": "timbersaw",
    "bristle": "bristleback", "bb": "bristleback", "veno": "venomancer",
    "aba": "abaddon", "omni": "omniknight", "cent": "centaur warrunner",
    "centaur": "centaur warrunner", "clock": "clockwerk", "gyro": "gyrocopter",
    "invo": "invoker", "lesh": "leshrac", "morph": "morphling", "nyx": "nyx assassin",
    "ogre": "ogre magi", "spec": "spectre", "storm": "storm spirit",
    "ember": "ember spirit", "tide": "tidehunter", "treant": "treant protector",
    "troll": "troll warlord", "undy": "undying", "venge": "vengeful spirit",
    "sky": "skywrath mage", "beast": "beastmaster", "brew": "brewmaster",
    "brood": "broodmother", "ds": "dark seer", "dw": "dark willow",
    "ench": "enchantress", "grim": "grimstroke", "ld": "lone druid",
    "sk": "sand king", "sd": "shadow demon", "shaman": "shadow shaman",
}

ITEM_ALIASES = {
    "bkb": "black king bar", "mom": "mask of madness", "bf": "battle fury",
    "bfury": "battle fury", "hex": "scythe of vyse", "sheepstick": "scythe of vyse",
    "mkb": "monkey king bar", "sny": "sange and yasha", "kns": "kaya and sange",
    "ynk": "yasha and kaya", "ac": "assault cuirass", "aghs": "aghanim's scepter",
    "scepter": "aghanim's scepter", "shard": "aghanim's shard",
    "bots": "boots of travel", "deso": "desolator", "skadi": "eye of skadi",
    "pike": "hurricane pike", "linkens": "linken's sphere", "euls": "eul's scepter of divinity",
    "shivas": "shiva's guard", "vlads": "vladmir's offering", "greaves": "guardian greaves",
    "bearing": "boots of bearing", "pt": "power treads", "treads": "power treads",
    "halberd": "heaven's halberd", "pipe": "pipe of insight", "crimson": "crimson guard",
    "lotus": "lotus orb", "glimmer": "glimmer cape", "force": "force staff",
    "vessel": "spirit vessel", "urn": "urn of shadows", "atos": "rod of atos",
}

# Competing primary build-defining archetypes for automatic bifurcation (zero hero IDs!)
COMPETING_ENGINE_GROUPS = [
    {"bfury", "radiance", "mjollnir", "gleipnir"},
    {"bfury", "desolator", "diffusal_blade"},
    {"radiance", "desolator", "orchid"},
]
SLOT_EXCLUSIVE_PAIRS = [
    {"sange_and_yasha", "manta", "kaya_and_sange", "yasha_and_kaya"},
]

SKIP_BUILD_ITEMS = {
    "great_famango", "greater_famango", "famango", "cheese", "aegis",
    "refresher_shard", "horn_of_battle_greater", "infused_raindrop",
    "ward_observer", "ward_sentry", "ward_dispenser", "smoke_of_deceit",
    "dust", "blood_grenade", "clarity", "flask", "tango", "enchanted_mango",
    "faerie_fire", "tpscroll", "gem",
}
STEPPING_STONE_COMPONENTS = {
    "pers", "yasha", "sange", "kaya", "headdress", "buckler", "ring_of_basilius",
    "soul_booster", "oblivion_staff", "voodoo_mask", "diadem", "helm_of_iron_will",
    "blitz_knuckles", "shadow_amulet", "cloak", "wind_lace", "specialists_array",
}
CORE_EARLY_MID_CAP = {
    "armlet", "echo_sabre", "maelstrom", "mage_slayer", "witch_blade",
    "falcon_blade", "diffusal_blade", "phylactery", "invis_sword",
    "mask_of_madness", "dragon_lance", "essence_distiller", "rod_of_atos",
    "orb_of_corrosion", "soul_ring", "urn_of_shadows", "pavise", "hand_of_midas",
    "vladmir", "ancient_janggo", "mekansm", "helm_of_the_dominator", "vanguard",
    "blade_mail", "meteor_hammer",
}


def _norm(text: str) -> str:
    s = re.sub(r"['\u2019]s\b", "", (text or "").lower().strip())
    s = s.replace("'", "").replace("\u2019", "")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _clean_html(raw: Any) -> str:
    if not raw:
        return ""
    txt = " ".join(map(str, raw)) if isinstance(raw, list) else str(raw)
    txt = re.sub(r"<br\s*/?>", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", "", txt).replace("%%", "%")
    return re.sub(r"[ \t]+", " ", txt).strip()


class LiveDotaEngine:
    """Thread-safe, self-updating Dota 2 live catalog, STRATZ clusterer, and draft analyzer."""

    def __init__(self):
        self._lock = Lock()
        self.active_patch: str = "7.42a"
        self.major_patch: str = "7.42"
        self.active_patch_timestamp: int = 1795507200
        self.active_window_days: int = 7
        self._last_patch_check: float = 0.0

        self.heroes: Dict[str, Dict[str, Any]] = {}
        self.items: Dict[str, Dict[str, Any]] = {}
        self.abilities: Dict[str, Dict[str, Any]] = {}
        self.hero_abilities: Dict[str, Dict[str, Any]] = {}
        self.aghs_by_id: Dict[int, Dict[str, Any]] = {}
        self.bundled_builds: Dict[str, Dict[str, Any]] = {}
        self.bundled_matchups: Dict[str, Dict[str, Any]] = {}
        self.raw_popularity: Dict[str, Dict[str, Any]] = {}
        self.removed_item_keys: Dict[str, str] = {
            "javelin": "Removed in Patch 7.42 (Quarterstaff returned at 900g for MoM, Butterfly, and MKB).",
            "helm_of_the_overlord": "Removed in Patch 7.42 (replaced by Ristul's Devotion: Vladmir's Offering + Splintmail + Voodoo Mask).",
            "angels_demise": "Khanda was removed in Patch 7.42 (Phylactery now upgrades into Caduceus with Force Staff + Recipe).",
        }
        self.graph: Optional[DotaItemGraph] = None

        # Live TTL caches (automatically wiped whenever active_patch changes!)
        self._build_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._role_dist_cache: Tuple[float, Dict[int, List[Dict[str, Any]]]] = (0.0, {})
        self._matchup_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}
        self._valve_hero_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}
        self._patch_notes_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}

        self._load_bundled_snapshot()

    def _load_bundled_snapshot(self):
        self.heroes = json.loads((DATA_DIR / "heroes.json").read_text(encoding="utf-8"))
        self.items = json.loads((DATA_DIR / "items.json").read_text(encoding="utf-8"))
        self.abilities = json.loads((DATA_DIR / "abilities.json").read_text(encoding="utf-8"))
        self.hero_abilities = json.loads((DATA_DIR / "hero_abilities.json").read_text(encoding="utf-8"))
        aghs_list = json.loads((DATA_DIR / "aghs_desc.json").read_text(encoding="utf-8"))
        self.aghs_by_id = {int(x["hero_id"]): x for x in aghs_list if x.get("hero_id")}
        self.bundled_builds = json.loads((DATA_DIR / "hero_builds.json").read_text(encoding="utf-8"))
        self.bundled_matchups = json.loads((DATA_DIR / "hero_matchups.json").read_text(encoding="utf-8"))
        pop_path = DATA_DIR / "raw_popularity.json"
        if pop_path.exists():
            self.raw_popularity = json.loads(pop_path.read_text(encoding="utf-8"))
        self._rebuild_indices()

    def _rebuild_indices(self):
        filtered_items = {k: v for k, v in self.items.items() if k not in self.removed_item_keys}
        self.graph = DotaItemGraph(filtered_items)
        self.hero_by_id: Dict[int, Dict[str, Any]] = {}
        self.hero_norm_map: Dict[str, int] = {}
        for hid_str, h in self.heroes.items():
            hid = int(h["id"])
            self.hero_by_id[hid] = h
            self.hero_norm_map[_norm(h["localized_name"])] = hid
            short = h.get("name", "").replace("npc_dota_hero_", "")
            if short:
                self.hero_norm_map[_norm(short)] = hid

        self.item_norm_map: Dict[str, str] = {}
        for ikey, it in self.items.items():
            if ikey.startswith("recipe_"):
                continue
            dname = it.get("dname")
            if dname:
                # Prefer active non-removed, base-level item keys
                if ikey in self.removed_item_keys and _norm(dname) in self.item_norm_map:
                    continue
                if re.match(r"^(dagon|necronomicon|travel_boots)_[2-9]$", ikey):
                    continue
                self.item_norm_map[_norm(dname)] = ikey
            self.item_norm_map[_norm(ikey)] = ikey

    def ensure_fresh_patch(self) -> str:
        """Auto-detect new Dota 2 patches from Valve every 30 minutes and hot-reload metadata."""
        now = time.time()
        if now - self._last_patch_check < 1800:
            return self.active_patch
        with self._lock:
            if now - self._last_patch_check < 1800:
                return self.active_patch
            self._last_patch_check = now

        try:
            res = requests.get(f"{VALVE_DATAFEED}/patchnoteslist?language=english", headers=HTTP_HEADERS, timeout=4)
            if res.status_code == 200:
                patches = res.json().get("patches") or []
                if patches:
                    latest_obj = patches[-1]
                    latest = str(latest_obj.get("patch_number") or self.active_patch)
                    latest_ts = int(latest_obj.get("patch_timestamp") or self.active_patch_timestamp)
                    major_candidates = [p["patch_number"] for p in patches if re.match(r"^\d+\.\d+$", str(p.get("patch_number", "")))]
                    latest_major = major_candidates[-1] if major_candidates else latest.rstrip("abcdefgh")
                    if latest != self.active_patch:
                        logger.info("Detected new Dota 2 patch %s (was %s); hot-reloading catalog.", latest, self.active_patch)
                        self.active_patch_timestamp = latest_ts
                        self._hot_reload_for_new_patch(latest, latest_major)
                    else:
                        self.major_patch = latest_major
                        self.active_patch_timestamp = latest_ts
        except Exception as err:
            logger.debug("Patch check skipped (%s)", type(err).__name__)
        return self.active_patch

    def _hot_reload_for_new_patch(self, new_patch: str, new_major: str):
        try:
            # Pull latest dotaconstants + Valve herolist (catches brand-new heroes immediately)
            for attr_name, fname in [("heroes", "heroes.json"), ("items", "items.json"),
                                     ("abilities", "abilities.json"), ("hero_abilities", "hero_abilities.json")]:
                r = requests.get(f"https://unpkg.com/dotaconstants/build/{fname}", headers=HTTP_HEADERS, timeout=8)
                if r.status_code == 200 and r.json():
                    setattr(self, attr_name, r.json())
            # Also check Valve herolist in case a brand-new hero isn't in dotaconstants yet
            vr = requests.get(f"{VALVE_DATAFEED}/herolist?language=english", headers=HTTP_HEADERS, timeout=6)
            if vr.status_code == 200:
                for vh in (vr.json().get("result", {}).get("data", {}).get("heroes") or []):
                    hid_str = str(vh["id"])
                    if hid_str not in self.heroes:
                        attr_map = {0: "str", 1: "agi", 2: "int", 3: "all"}
                        self.heroes[hid_str] = {
                            "id": vh["id"],
                            "name": vh.get("name", f"npc_dota_hero_{vh['id']}"),
                            "localized_name": vh.get("name_loc", f"Hero {vh['id']}"),
                            "primary_attr": attr_map.get(vh.get("primary_attr"), "all"),
                            "attack_type": "Melee" if vh.get("attack_capability") == 1 else "Ranged",
                            "roles": [],
                        }
            # Detect any newly removed items in the new major patch automatically
            pn_r = requests.get(f"{VALVE_DATAFEED}/patchnotes?version={new_major}&language=english", headers=HTTP_HEADERS, timeout=8)
            if pn_r.status_code == 200:
                pn_js = pn_r.json()
                id_to_key = {v.get("id"): k for k, v in self.items.items() if v.get("id")}
                for it_entry in pn_js.get("items") or []:
                    notes = [_clean_html(n.get("note", "")) for n in it_entry.get("ability_notes") or []]
                    if any("item removed from the game" in n.lower() for n in notes):
                        ikey = id_to_key.get(it_entry.get("ability_id"))
                        if ikey:
                            self.removed_item_keys[ikey] = f"Removed from the game in Patch {new_major}."
        except Exception as err:
            logger.warning("Partial hot-reload warning (%s)", type(err).__name__)

        with self._lock:
            self.active_patch = new_patch
            self.major_patch = new_major
            self._rebuild_indices()
            self._build_cache.clear()
            self._role_dist_cache = (0.0, {})
            self._matchup_cache.clear()
            self._valve_hero_cache.clear()
            self._patch_notes_cache.clear()

    def hero_icon_url(self, hero_id: int) -> str:
        h = self.hero_by_id.get(hero_id, {})
        short = h.get("name", "").replace("npc_dota_hero_", "")
        return f"{STEAM_CDN_HERO}/{short}.png" if short else ""

    def item_icon_url(self, item_key: str) -> str:
        clean_key = re.sub(r"_[2-9]$", "", item_key or "")
        return f"{STEAM_CDN_ITEM}/{clean_key}.png" if clean_key else ""

    def resolve_hero(self, name: str) -> Optional[Dict[str, Any]]:
        if not name:
            return None
        n = _norm(name)
        if n in HERO_ALIASES:
            n = _norm(HERO_ALIASES[n])
        if n in self.hero_norm_map:
            return self.hero_by_id[self.hero_norm_map[n]]
        # Substring fallback (longest hero name match first to avoid 'shadow' ambiguity)
        candidates = []
        for hnorm, hid in self.hero_norm_map.items():
            if len(n) >= 3 and (n in hnorm.split() or hnorm in n or n in hnorm):
                candidates.append((len(hnorm), hid))
        if candidates:
            candidates.sort(key=lambda x: x[0])
            return self.hero_by_id[candidates[0][1]]
        return None

    def resolve_item(self, name: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        if not name:
            return None
        n = _norm(name)
        if n == "khanda":
            return "angels_demise", self.items.get("angels_demise", {"dname": "Khanda"})
        if n in ITEM_ALIASES:
            n = _norm(ITEM_ALIASES[n])
        if n in self.item_norm_map:
            k = self.item_norm_map[n]
            return k, self.items[k]
        for inorm, ikey in self.item_norm_map.items():
            if len(n) >= 3 and (n in inorm or inorm in n):
                return ikey, self.items[ikey]
        return None

    def parse_role_enum(self, role_text: Optional[str]) -> Optional[str]:
        if not role_text:
            return None
        r = role_text.lower().strip()
        if any(x in r for x in ("1", "carry", "safelane", "safe lane", "pos1")):
            return "POSITION_1"
        if any(x in r for x in ("2", "mid", "middle", "pos2")):
            return "POSITION_2"
        if any(x in r for x in ("3", "offlane", "off lane", "pos3")):
            return "POSITION_3"
        if any(x in r for x in ("4", "soft support", "roam", "pos4")):
            return "POSITION_4"
        if any(x in r for x in ("5", "hard support", "pos5")):
            return "POSITION_5"
        if "support" in r:
            return "SUPPORT_ANY"
        return None

    def _stratz_post(self, query: str, timeout: int = 8) -> Dict[str, Any]:
        if not settings.STRATZ_API_KEY:
            return {}
        headers = {
            "Authorization": f"Bearer {settings.STRATZ_API_KEY}",
            "User-Agent": "STRATZ_API",
            "Content-Type": "application/json",
        }
        res = requests.post(STRATZ_GQL, json={"query": query}, headers=headers, timeout=timeout)
        if res.status_code == 200:
            js = res.json()
            return js.get("data") or {}
        return {}

    def get_all_role_distributions(self) -> Dict[int, List[Dict[str, Any]]]:
        """
        Fetch and cache pure IMMORTAL Ranked All Pick match & win counts across Positions 1-5
        strictly within the last <=7 days AND clipped to active_patch_timestamp so pre-patch
        games never inflate counts or distort post-patch win rates (2h TTL).
        """
        self.ensure_fresh_patch()
        now = time.time()
        ts, cached = self._role_dist_cache
        if cached and (now - ts < 7200):
            return cached

        all_ids = sorted(self.hero_by_id.keys())
        subqueries = "\n".join(
            f"p{i}: winDay(heroIds: {json.dumps(all_ids)}, bracketIds: [IMMORTAL], positionIds: [POSITION_{i}], gameModeIds: [ALL_PICK_RANKED], take: 7) {{ heroId day matchCount winCount }}\n"
            f"h{i}: winHour(heroIds: {json.dumps(all_ids)}, bracketIds: [IMMORTAL], positionIds: [POSITION_{i}], gameModeIds: [ALL_PICK_RANKED], take: 36) {{ heroId hour matchCount winCount }}"
            for i in range(1, 6)
        )
        q = f"query {{ heroStats {{\n{subqueries}\n}} }}"
        try:
            data = self._stratz_post(q, timeout=14)
            hs = data.get("heroStats") or {}
            all_days = {
                int(r["day"])
                for i in range(1, 6)
                for r in (hs.get(f"p{i}") or [])
                if r.get("day") is not None
            }
            all_hours = {
                int(r["hour"])
                for i in range(1, 6)
                for r in (hs.get(f"h{i}") or [])
                if r.get("hour") is not None
            }
            if not all_days and not all_hours:
                return cached

            now_ref = max(all_hours) if all_hours else (max(all_days) + 86400)
            # Use a tight ~48-60h live window (latest completed UTC day + live ~30h winHour)
            # so falling heroes drop immediately instead of coasting on 5-day-old spikes!
            latest_completed_day = max(all_days) if all_days else 0
            recent_floor = latest_completed_day if latest_completed_day else (now_ref - 2 * 86400)
            patch_ts = self.active_patch_timestamp or 0
            window_start_ts = max(recent_floor, patch_ts)

            grouped: Dict[int, Dict[str, List[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
            latest_completed_day_end = (max(all_days) + 86400) if all_days else 0
            active_span_start: Optional[int] = None

            # 1. Sum all completed post-patch UTC days within the <=7-day window
            for i in range(1, 6):
                pos = f"POSITION_{i}"
                for r in hs.get(f"p{i}") or []:
                    day_val = int(r.get("day") or 0)
                    if day_val < window_start_ts:
                        continue
                    active_span_start = day_val if active_span_start is None else min(active_span_start, day_val)
                    hid = int(r["heroId"])
                    grouped[hid][pos][0] += int(r.get("matchCount") or 0)
                    grouped[hid][pos][1] += int(r.get("winCount") or 0)

            # 2. Add live hourly buckets not yet rolled into winDay (e.g. yesterday/today up to current hour)
            hour_floor = max(window_start_ts, latest_completed_day_end)
            for i in range(1, 6):
                pos = f"POSITION_{i}"
                for r in hs.get(f"h{i}") or []:
                    hr_val = int(r.get("hour") or 0)
                    if hr_val < hour_floor:
                        continue
                    active_span_start = hr_val if active_span_start is None else min(active_span_start, hr_val)
                    hid = int(r["heroId"])
                    grouped[hid][pos][0] += int(r.get("matchCount") or 0)
                    grouped[hid][pos][1] += int(r.get("winCount") or 0)

            # Fallback if a brand-new patch just dropped and neither day nor hour >= window_start_ts has rows yet
            if not grouped and all_days:
                fallback_day = max(all_days)
                active_span_start = fallback_day
                for i in range(1, 6):
                    pos = f"POSITION_{i}"
                    for r in hs.get(f"p{i}") or []:
                        if int(r.get("day") or 0) == fallback_day:
                            hid = int(r["heroId"])
                            grouped[hid][pos][0] += int(r.get("matchCount") or 0)
                            grouped[hid][pos][1] += int(r.get("winCount") or 0)

            if active_span_start is not None:
                self.active_window_days = max(1, min(7, round((now_ref - active_span_start + 3600) / 86400)))

            out: Dict[int, List[Dict[str, Any]]] = {}
            for hid, pmap in grouped.items():
                tot = sum(v[0] for v in pmap.values()) or 1
                entries = []
                for pos, (mc, wc) in pmap.items():
                    if mc <= 0:
                        continue
                    entries.append({
                        "position": pos,
                        "label": POS_NAMES[pos],
                        "matches": int(mc),
                        "wins": int(wc),
                        "win_rate": round(wc / mc * 100, 1),
                        "pick_share": round(mc / tot * 100, 1),
                    })
                entries.sort(key=lambda x: x["matches"], reverse=True)
                out[hid] = entries
            if out:
                self._role_dist_cache = (now, out)
                return out
        except Exception as err:
            logger.warning("Live role distribution lookup fallback (%s)", type(err).__name__)
        return cached

    def _item_entry(self, item_key: str, avg_min: Optional[float] = None, pick_rate: Optional[float] = None) -> Dict[str, Any]:
        it = self.graph.key_to_item.get(item_key) or self.items.get(item_key) or {}
        dname = it.get("dname") or item_key.replace("_", " ").title()
        entry: Dict[str, Any] = {
            "key": item_key,
            "name": dname,
            "icon": self.item_icon_url(item_key),
            "cost": it.get("cost") or 0,
        }
        if avg_min is not None and avg_min > 0:
            entry["min"] = round(avg_min)
        if pick_rate is not None and pick_rate > 0:
            entry["pick_pct"] = round(pick_rate, 1)
        return entry

    def _cluster_single_path(
        self,
        hero_id: int,
        pos: str,
        role_matches: int,
        start_rows: List[Dict[str, Any]],
        boot_rows: List[Dict[str, Any]],
        full_agg: List[Tuple[str, int, int, float, int]],
        forced_engine: Optional[str] = None,
        excluded_engines: Optional[set] = None,
        variant_suffix: str = "",
    ) -> Dict[str, Any]:
        excluded = set(excluded_engines or set())
        is_mid = pos == "POSITION_2"
        is_support = pos in {"POSITION_4", "POSITION_5"}
        graph = self.graph

        # 1. Mid Bottle check (never on non-mid!)
        mid_buys_bottle = False
        if is_mid and hero_id not in {82, 59, 61, 80, 35}:
            pop_early = sorted(
                self.raw_popularity.get(str(hero_id), {}).get("early_game_items", {}).items(),
                key=lambda kv: int(kv[1]),
                reverse=True,
            )[:6]
            if any(str(iid) == "41" for iid, _ in pop_early) or not pop_early:
                mid_buys_bottle = True

        # 2. Starting Items (budget <= 600g; <= 475g if rushing Bottle mid!)
        budget_cap = 475 if mid_buys_bottle else 600
        spent = 0
        start_keys: List[str] = []
        for row in start_rows:
            k = graph.id_to_key.get(row["itemId"])
            if not k or k in {"boots", "ward_observer"}:
                continue
            if not is_support and k in {"ward_sentry", "smoke_of_deceit"}:
                continue
            if graph.is_valid_start_item(k) and k not in start_keys:
                c = graph.key_to_item[k]["cost"]
                if spent + c <= budget_cap:
                    start_keys.append(k)
                    spent += c
                if len(start_keys) >= 5:
                    break
        if len(start_keys) < 3:
            start_keys = (
                ["tango", "blood_grenade", "branches", "magic_stick", "ward_sentry"]
                if is_support
                else (["tango", "branches", "faerie_fire", "quelling_blade"] if mid_buys_bottle
                      else ["tango", "quelling_blade", "branches", "circlet", "magic_stick"])
            )

        # 3. Primary Boot
        chosen_boot: Optional[str] = None
        boot_min = 5.0
        for row in boot_rows:
            k = graph.id_to_key.get(row["itemId"])
            if k in graph.EARLY_BOOTS:
                chosen_boot = k
                boot_min = 6.0 if k != "travel_boots" else 11.0
                break
        if not chosen_boot and hero_id != 91:
            chosen_boot = "arcane_boots" if is_support else "power_treads"

        early_items: List[Tuple[str, float, float]] = []
        if mid_buys_bottle:
            early_items.append(("bottle", 2.0, 75.0))
        if chosen_boot:
            early_items.append((chosen_boot, boot_min, 85.0))

        selected_keys: List[str] = [x[0] for x in early_items]
        stat_bands = {"wraith_band", "null_talisman", "bracer"}
        stat_used = 0
        timing_map = {k: (avg_t, mc / max(1, role_matches) * 100) for k, mc, _, avg_t, _ in full_agg}

        def conflicts(cand: str, cur: List[str]) -> bool:
            if cand in excluded:
                return True
            if graph._conflicts_with_selected(cand, cur):
                return True
            for grp in SLOT_EXCLUSIVE_PAIRS:
                if cand in grp and any(s in grp for s in cur):
                    return True
            return False

        # If a specific build engine is forced (e.g. Battle Fury vs Mjollnir), seed it at its natural timing!
        forced_early = False
        forced_mid = False
        if forced_engine and forced_engine in timing_map:
            f_min, f_pct = timing_map[forced_engine]
            if f_min <= 15.0:
                forced_early = True
            else:
                forced_mid = True

        # 4. Early Game (strictly actual purchase time <= 14.0m, NEVER Aghanim's Shard before 15:00!)
        early_cap = 3 if is_support else 4
        for k, mc, wc, avg_t, cost in full_agg:
            if len(early_items) >= (early_cap - (1 if forced_early else 0)):
                break
            if k in selected_keys or k == "aghanims_shard" or conflicts(k, selected_keys):
                continue
            if k in stat_bands:
                if is_support or stat_used >= 1:
                    continue
                stat_used += 1
            if avg_t <= 14.0 and k not in graph.LATE_BOOT_UPGRADES and cost <= 4200:
                early_items.append((k, avg_t, mc / max(1, role_matches) * 100))
                selected_keys.append(k)

        if forced_early and forced_engine not in selected_keys:
            f_min, f_pct = timing_map[forced_engine]
            early_items.append((forced_engine, f_min, f_pct))
            selected_keys.append(forced_engine)

        if len(early_items) < 2 and "magic_wand" not in selected_keys:
            early_items.append(("magic_wand", 5.0, 60.0))
            selected_keys.append("magic_wand")

        early_items.sort(key=lambda x: x[1])

        # 5. Mid Game (14m - 29m; realistic Pos 4/5 networth = 2-3 items, Core = 3 items)
        mid_cap = 3 if is_support else 3
        mid_keys: List[str] = []
        if forced_mid and forced_engine not in selected_keys:
            mid_keys.append(forced_engine)
            selected_keys.append(forced_engine)

        has_early_engine = any(x in selected_keys for x in ("bfury", "radiance", "maelstrom", "diffusal_blade", "desolator", "witch_blade", "echo_sabre"))
        for k, mc, wc, avg_t, cost in full_agg:
            if len(mid_keys) >= mid_cap:
                break
            if k in selected_keys or k in stat_bands or k in {"magic_wand", "hand_of_midas"}:
                continue
            if k in {"bfury", "radiance"} and has_early_engine:
                continue
            if conflicts(k, selected_keys):
                continue
            if not is_support and (cost >= 5200 or avg_t >= 30.0 or k in graph.LATE_BOOT_UPGRADES):
                continue
            if is_support and (cost >= 4300 or avg_t >= 31.0):
                continue
            if cost >= 1400 or graph.is_standalone_item(k) or k == "aghanims_shard":
                mid_keys.append(k)
                selected_keys.append(k)

        # 6. Late Game (29m+ luxury / situational closers; realistic 3 items)
        late_cap = 3
        late_keys: List[str] = []
        for k, mc, wc, avg_t, cost in full_agg:
            if len(late_keys) >= late_cap + 1:
                break
            if k in selected_keys or k in stat_bands or conflicts(k, selected_keys):
                continue
            if not is_support and (k in CORE_EARLY_MID_CAP or cost < 3500):
                continue
            if is_support and (cost < 2100 or k in {"urn_of_shadows", "soul_ring", "pavise", "falcon_blade", "echo_sabre", "armlet", "maelstrom"}):
                continue
            late_keys.append(k)
            selected_keys.append(k)

        # Component absorption across mid + late, then top up if < 3
        merged_ml = graph.absorb_subcomponents(mid_keys + late_keys)
        clean_mid = [k for k in merged_ml if k in mid_keys][:mid_cap]
        clean_late = [k for k in merged_ml if k not in clean_mid][:late_cap]

        for k, mc, wc, avg_t, cost in full_agg:
            if k in [e[0] for e in early_items] or k in clean_mid or k in clean_late:
                continue
            if k in stat_bands or k in {"magic_wand", "hand_of_midas", "orb_of_corrosion", "soul_ring"}:
                continue
            if k in {"bfury", "radiance"} and has_early_engine:
                continue
            if conflicts(k, [e[0] for e in early_items] + clean_mid + clean_late):
                continue
            if graph.is_subcomponent_of(k, clean_mid + clean_late):
                continue
            if len(clean_mid) < (2 if is_support else 3) and cost >= 1400 and cost < 5000:
                clean_mid.append(k)
            elif len(clean_late) < (2 if is_support else 3) and ((is_support and cost >= 2100) or (not is_support and cost >= 3500 and k not in CORE_EARLY_MID_CAP)):
                clean_late.append(k)

        final_ml = graph.absorb_subcomponents(clean_mid + clean_late)
        sorted_ml = sorted(
            final_ml,
            key=lambda x: (
                1 if x in graph.LATE_BOOT_UPGRADES else 0,
                timing_map.get(x, (25.0, 0))[0],
            ),
        )
        clean_mid = sorted_ml[:mid_cap]
        clean_late = sorted_ml[mid_cap:mid_cap + late_cap]

        # Clean early subcomponents except boots
        early_non_boot_subs = set()
        for k, _, _ in early_items:
            if k not in graph.EARLY_BOOTS and k != "boots":
                early_non_boot_subs.update(graph.subcomponents.get(k, set()))
        clean_early = [(k, t, p) for k, t, p in early_items if k not in early_non_boot_subs][:early_cap]

        base_label = POS_NAMES.get(pos, "Standard")
        full_label = f"{base_label} — {variant_suffix}" if variant_suffix else base_label

        start_objs = [self._item_entry(k) for k in start_keys]
        early_objs = [self._item_entry(k, avg_min=t, pick_rate=p) for k, t, p in clean_early]
        mid_objs = [self._item_entry(k, avg_min=timing_map.get(k, (22.0, 0))[0], pick_rate=timing_map.get(k, (0, 0))[1]) for k in clean_mid]
        late_objs = [self._item_entry(k, avg_min=timing_map.get(k, (34.0, 0))[0], pick_rate=timing_map.get(k, (0, 0))[1]) for k in clean_late]

        return {
            "name": full_label,
            "position": pos,
            "starting": ", ".join(x["name"] for x in start_objs),
            "early": ", ".join(f"{x['name']} (~{x['min']}m)" if x.get("min") and x["cost"] >= 1400 else x["name"] for x in early_objs),
            "mid": ", ".join(f"{x['name']} (~{x['min']}m)" if x.get("min") else x["name"] for x in mid_objs),
            "late": ", ".join(f"{x['name']} (~{x['min']}m)" if x.get("min") else x["name"] for x in late_objs),
            "starting_plain": ", ".join(x["name"] for x in start_objs),
            "early_plain": ", ".join(x["name"] for x in early_objs),
            "mid_plain": ", ".join(x["name"] for x in mid_objs),
            "late_plain": ", ".join(x["name"] for x in late_objs),
            "phases_rich": {
                "starting": start_objs,
                "early": early_objs,
                "mid": mid_objs,
                "late": late_objs,
            },
        }

    def fetch_live_hero_build(
        self,
        hero_name: str,
        role: Optional[str] = None,
        enemy_heroes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Fetch live STRATZ Divine/Immortal role-clustered builds + dynamic enemy counter-items."""
        patch = self.ensure_fresh_patch()
        hero = self.resolve_hero(hero_name)
        if not hero:
            return {"error": f"Hero '{hero_name}' not found."}

        hid = int(hero["id"])
        hname = hero["localized_name"]
        req_pos = self.parse_role_enum(role)

        # Determine target positions dynamically from live Divine/Immortal pick shares
        all_dists = self.get_all_role_distributions()
        hero_dists = all_dists.get(hid, [])
        dist_by_pos = {d["position"]: d for d in hero_dists}

        if req_pos == "SUPPORT_ANY":
            p4 = dist_by_pos.get("POSITION_4", {}).get("matches", 0)
            p5 = dist_by_pos.get("POSITION_5", {}).get("matches", 0)
            target_positions = ["POSITION_4" if p4 > p5 else "POSITION_5"]
        elif req_pos in POS_NAMES:
            target_positions = [req_pos]
        elif hero_dists:
            target_positions = [hero_dists[0]["position"]]
            for d in hero_dists[1:]:
                if d["pick_share"] >= 18.0 and d["matches"] >= 150 and len(target_positions) < 2:
                    target_positions.append(d["position"])
        else:
            target_positions = ["POSITION_1"]

        cache_key = f"{patch}:{hid}:{','.join(target_positions)}"
        now = time.time()
        cached_entry = self._build_cache.get(cache_key)
        variants: List[Dict[str, Any]] = []

        if cached_entry and (now - cached_entry[0] < 7200):
            variants = cached_entry[1]["variants"]
        elif settings.STRATZ_API_KEY:
            try:
                subq = []
                for idx, pos in enumerate(target_positions):
                    subq.append(f"""
                    s_{idx}: itemStartingPurchase(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ itemId matchCount winCount }}
                    b_{idx}: itemBootPurchase(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ itemId matchCount winCount }}
                    f_{idx}: itemFullPurchase(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}], matchLimit: 0) {{ itemId matchCount winCount time }}
                    """)
                data = self._stratz_post("query { heroStats {\n" + "\n".join(subq) + "\n} }", timeout=10)
                hs = data.get("heroStats") or {}

                for idx, pos in enumerate(target_positions):
                    raw_full = hs.get(f"f_{idx}") or []
                    if not raw_full:
                        continue
                    s_agg: Dict[int, List[int]] = defaultdict(lambda: [0, 0])
                    for r in hs.get(f"s_{idx}") or []:
                        if r["matchCount"] > s_agg[r["itemId"]][0]:
                            s_agg[r["itemId"]] = [r["matchCount"], r["winCount"]]
                    start_rows = [{"itemId": iid, "matchCount": mc, "winCount": wc}
                                  for iid, (mc, wc) in sorted(s_agg.items(), key=lambda kv: kv[1][0], reverse=True)]
                    boot_rows = sorted(hs.get(f"b_{idx}") or [], key=lambda x: x["matchCount"], reverse=True)

                    f_map: Dict[int, List[float]] = defaultdict(lambda: [0, 0, 0.0])
                    for r in raw_full:
                        iid = r["itemId"]
                        mc = r["matchCount"]
                        f_map[iid][0] += mc
                        f_map[iid][1] += r["winCount"]
                        f_map[iid][2] += mc * float(r.get("time") or 0)

                    full_agg: List[Tuple[str, int, int, float, int]] = []
                    for iid, (mc, wc, wt) in sorted(f_map.items(), key=lambda kv: kv[1][0], reverse=True):
                        k = self.graph.id_to_key.get(iid)
                        if not k or k in SKIP_BUILD_ITEMS or k in STEPPING_STONE_COMPONENTS or k in self.removed_item_keys:
                            continue
                        it = self.graph.key_to_item.get(k, {})
                        if it.get("tier") is not None or k in self.graph.EARLY_BOOTS or k == "boots":
                            continue
                        if self.graph.is_raw_component(k) and not self.graph.is_standalone_item(k):
                            continue
                        if hid == 82 and k in {"bfury", "radiance"}:
                            continue
                        full_agg.append((k, int(mc), int(wc), round(wt / mc, 1), int(it.get("cost") or 0)))

                    boot_total_mc = sum(int(r.get("matchCount") or 0) for r in boot_rows)
                    role_mc = max(
                        boot_total_mc,
                        dist_by_pos.get(pos, {}).get("matches") or 0,
                        max((x[1] for x in full_agg[:3]), default=500),
                    )

                    # Automatic Multi-Build Bifurcation: check if 2 competing core engines both have >=16% adoption!
                    split_engines: List[Tuple[str, float, float]] = []
                    if pos in {"POSITION_1", "POSITION_2", "POSITION_3"} and len(target_positions) == 1:
                        item_stats = {k: (mc / max(1, role_mc) * 100, wc / max(1, mc) * 100) for k, mc, wc, _, _ in full_agg}
                        for grp in COMPETING_ENGINE_GROUPS:
                            viable = [(ek, item_stats[ek][0], item_stats[ek][1]) for ek in grp if item_stats.get(ek, (0, 0))[0] >= 16.0]
                            if len(viable) >= 2:
                                viable.sort(key=lambda x: x[1], reverse=True)
                                split_engines = viable[:2]
                                break

                    if len(split_engines) == 2:
                        (e1, p1, wr1), (e2, p2, wr2) = split_engines
                        n1 = self.graph.key_to_item[e1]["dname"]
                        n2 = self.graph.key_to_item[e2]["dname"]
                        v1 = self._cluster_single_path(hid, pos, role_mc, start_rows, boot_rows, full_agg,
                                                       forced_engine=e1, excluded_engines={e2}, variant_suffix=n1)
                        v1["pick_share"] = round(p1, 1)
                        v1["win_rate"] = round(wr1, 1)
                        v2 = self._cluster_single_path(hid, pos, role_mc, start_rows, boot_rows, full_agg,
                                                       forced_engine=e2, excluded_engines={e1}, variant_suffix=n2)
                        v2["pick_share"] = round(p2, 1)
                        v2["win_rate"] = round(wr2, 1)
                        variants.extend([v1, v2])
                    else:
                        v = self._cluster_single_path(hid, pos, role_mc, start_rows, boot_rows, full_agg)
                        if pos in dist_by_pos:
                            v["pick_share"] = dist_by_pos[pos]["pick_share"]
                            v["win_rate"] = dist_by_pos[pos]["win_rate"]
                        variants.append(v)

                if variants:
                    self._build_cache[cache_key] = (now, {"variants": variants})
            except Exception as err:
                logger.warning("Live STRATZ build clustering fallback (%s)", type(err).__name__)

        # Fallback to bundled snapshot if offline or low-sample
        if not variants:
            bundled = self.bundled_builds.get(str(hid), {}).get("builds", [])
            for b in bundled:
                phases_rich = {}
                for ph in ("starting", "early", "mid", "late"):
                    items_ph = []
                    for part in b.get(ph, "").split(","):
                        primary_nm = part.split(" or ")[0].strip()
                        res_it = self.resolve_item(primary_nm)
                        if res_it:
                            items_ph.append(self._item_entry(res_it[0]))
                        elif primary_nm:
                            items_ph.append({"key": "", "name": primary_nm, "icon": "", "cost": 0})
                    phases_rich[ph] = items_ph
                variants.append({
                    "name": b.get("name", "Standard"),
                    "position": req_pos or "POSITION_1",
                    "starting": b["starting"],
                    "early": b["early"],
                    "mid": b["mid"],
                    "late": b["late"],
                    "starting_plain": b["starting"],
                    "early_plain": b["early"],
                    "mid_plain": b["mid"],
                    "late_plain": b["late"],
                    "phases_rich": phases_rich,
                })

        counter_adaptations = []
        if enemy_heroes:
            counter_adaptations = self.compute_counter_itemization(hid, variants[0].get("position", "POSITION_1"), enemy_heroes)

        overall_wr = None
        overall_matches = sum(d["matches"] for d in hero_dists)
        if overall_matches > 0:
            overall_wr = round(sum(d["wins"] for d in hero_dists) / overall_matches * 100, 1)

        return {
            "hero_id": hid,
            "hero_name": hname,
            "hero_icon": self.hero_icon_url(hid),
            "patch": patch,
            "win_rate": overall_wr,
            "matches": overall_matches,
            "role_distribution": hero_dists[:4],
            "variants": variants,
            "counter_adaptations": counter_adaptations,
        }

    def compute_counter_itemization(
        self,
        hero_id: int,
        position: str,
        enemy_names: List[str],
    ) -> List[Dict[str, Any]]:
        """Dynamically inspect enemy heroes' actual abilities & mechanics to recommend situational items."""
        is_support = position in {"POSITION_4", "POSITION_5"}
        is_offlane = position == "POSITION_3"
        hero_obj = self.hero_by_id.get(hero_id, {})
        is_ranged = hero_obj.get("attack_type") == "Ranged"

        matchups = self.fetch_live_matchups_by_id(hero_id)
        vs_wr_map = matchups.get("vs_map", {})

        adaptations: List[Dict[str, Any]] = []
        seen_enemies = set()

        for raw_enemy in enemy_names[:5]:
            ehero = self.resolve_hero(raw_enemy)
            if not ehero or int(ehero["id"]) == hero_id or int(ehero["id"]) in seen_enemies:
                continue
            ehid = int(ehero["id"])
            seen_enemies.add(ehid)
            ename = ehero["localized_name"]
            ekey = ehero.get("name", "")
            h_abs = self.hero_abilities.get(ekey, {})

            threats: List[Tuple[int, str]] = []
            scored_recs: Dict[str, int] = defaultdict(int)

            def add_recs(priority: int, threat_label: str, keys: List[str]):
                threats.append((priority, threat_label))
                for idx_k, k in enumerate(keys):
                    scored_recs[k] = max(scored_recs[k], priority - idx_k)

            flat_abs = [a for a in h_abs.get("abilities", []) if isinstance(a, str) and not a.startswith("generic_")]
            for ab_k in flat_abs:
                ab = self.abilities.get(ab_k, {})
                dname = ab.get("dname", "")
                desc = (ab.get("desc") or "").lower()
                bkb = ab.get("bkbpierce", "No")
                disp = ab.get("dispellable", "")
                beh = str(ab.get("behavior", "")).lower()
                raw_cd = ab.get("cd")
                if isinstance(raw_cd, list):
                    cd_vals = [float(x) for x in raw_cd if re.match(r"^\d+(\.\d+)?$", str(x))]
                    max_cd = max(cd_vals) if cd_vals else 0.0
                elif raw_cd and re.match(r"^\d+(\.\d+)?$", str(raw_cd)):
                    max_cd = float(raw_cd)
                else:
                    max_cd = 0.0

                # 1. Evasion / Blind (top priority for right-click cores)
                if ("evasion" in desc or "evade" in desc or "miss" in desc) and not is_support:
                    add_recs(100, f"{dname} (evasion/blind)", ["monkey_king_bar", "bloodthorn"])
                # 2. High-value Passives for Break
                if "passive" in beh and ehid in {99, 59, 44, 67, 29, 98, 102} and not is_support:
                    add_recs(92, f"{dname} (passive broken by Silver Edge)", ["silver_edge"])
                # 3. BKB-Piercing Unit-Target Lockdown Ultimates (Duel, Doom, Grip, Roar, Lasso, Dismember, Rupture)
                if (
                    bkb == "Yes"
                    and "unit target" in beh
                    and max_cd >= 25.0
                    and any(w in desc or w in dname.lower() for w in ("stun", "disabl", "taunt", "duel", "doom", "lasso", "grip", "roar", "rupture", "curse", "scythe"))
                ):
                    add_recs(
                        95,
                        f"{dname} (pierces BKB)",
                        ["lotus_orb", "aeon_disk", "solar_crest", "force_staff"] if is_support else ["sphere", "sange_and_yasha", "satanic"],
                    )
                elif bkb == "Yes" and ("taunt" in desc or "chronosphere" in desc or "black hole" in desc or "reverse polarity" in desc):
                    add_recs(
                        94,
                        f"{dname} (AoE BKB-piercing lockdown)",
                        ["aeon_disk", "blink", "wind_waker"] if is_support else ["satanic", "skadi", "sange_and_yasha"],
                    )
                # 4. Silences & Roots dispellable by Basic Dispel
                if ("silence" in desc or "root" in desc or "hex" in desc) and disp == "Yes":
                    add_recs(
                        90,
                        f"{dname} (dispellable disable/silence)",
                        ["lotus_orb", "cyclone", "glimmer_cape"] if is_support else ["manta", "black_king_bar", "satanic"],
                    )
                # 5. Heavy Regen / Lifesteal / Morph
                if any(w in desc for w in ("regenerat", "lifesteal", "heals", "strength gain")) and ehid in {59, 10, 36, 73, 99, 54, 91, 102, 42}:
                    add_recs(
                        88,
                        f"{dname} (high sustain/regen)",
                        ["spirit_vessel"] if is_support else (["shivas_guard", "spirit_vessel"] if is_offlane else ["skadi", "nullifier"]),
                    )
                # 6. Illusions / Summons
                if "illusion" in desc and ehid in {12, 89, 81, 109}:
                    add_recs(
                        86,
                        f"{dname} (illusions)",
                        ["glimmer_cape", "ghost"] if is_support else (["crimson_guard", "shivas_guard"] if is_offlane else ["mjollnir", "radiance"]),
                    )
                # 7. Heavy Physical / Crit Burst vs Supports
                if is_support and ("critical" in desc or ehid in {44, 70, 41, 114, 6}):
                    add_recs(85, f"{dname} (heavy physical burst)", ["ghost", "solar_crest", "force_staff"])

            rec_keys = [k for k, _ in sorted(scored_recs.items(), key=lambda kv: kv[1], reverse=True)]
            if not rec_keys:
                rec_keys = ["force_staff", "glimmer_cape"] if is_support else (["pipe", "lotus_orb"] if is_offlane else (["hurricane_pike", "black_king_bar"] if is_ranged else ["black_king_bar", "nullifier"]))

            dedup_items = []
            seen_ik = set()
            for ik in rec_keys:
                if ik not in seen_ik and ik in self.items and ik not in self.removed_item_keys:
                    dedup_items.append(self._item_entry(ik))
                    seen_ik.add(ik)
                if len(dedup_items) >= 3:
                    break

            sorted_threats = [lbl for _, lbl in sorted(threats, key=lambda x: x[0], reverse=True)]
            adaptations.append({
                "enemy_name": ename,
                "enemy_icon": self.hero_icon_url(ehid),
                "matchup_wr": vs_wr_map.get(ename),
                "threats": list(dict.fromkeys(sorted_threats))[:2] or [f"{ename} burst/control"],
                "recommended_items": dedup_items,
            })

        return adaptations

    def fetch_live_matchups_by_id(self, hero_id: int) -> Dict[str, Any]:
        now = time.time()
        cached = self._matchup_cache.get(hero_id)
        if cached and (now - cached[0] < 7200):
            return cached[1]

        vs_map: Dict[str, float] = {}
        strong: List[str] = []
        counters: List[str] = []

        if settings.STRATZ_API_KEY:
            try:
                q = f"""
                query {{
                  heroStats {{
                    matchUp(heroId: {hero_id}, bracketBasicIds: [DIVINE_IMMORTAL], take: 200) {{
                      vs {{ heroId2 matchCount winCount }}
                    }}
                  }}
                }}
                """
                data = self._stratz_post(q, timeout=7)
                mu = ((data.get("heroStats") or {}).get("matchUp") or [{}])[0]
                valid = []
                for v in mu.get("vs") or []:
                    opp = self.hero_by_id.get(v.get("heroId2"))
                    mc = v.get("matchCount") or 0
                    if opp and mc >= 20:
                        wr = round((v.get("winCount") or 0) / mc * 100, 1)
                        vs_map[opp["localized_name"]] = wr
                        valid.append((opp["localized_name"], wr, mc))
                if valid:
                    strong = [f"{n} ({w}% WR)" for n, w, _ in sorted(valid, key=lambda x: x[1], reverse=True)[:6]]
                    counters = [f"{n} ({w}% WR)" for n, w, _ in sorted(valid, key=lambda x: x[1])[:6]]
            except Exception as err:
                logger.debug("Live matchup fallback (%s)", type(err).__name__)

        if not counters:
            bm = self.bundled_matchups.get(str(hero_id), {})
            strong = bm.get("strong_against", [])
            counters = bm.get("counters", [])

        payload = {"strong_against": strong, "counters": counters, "vs_map": vs_map}
        self._matchup_cache[hero_id] = (now, payload)
        return payload

    def fetch_live_hero_details(self, hero_name: str) -> Dict[str, Any]:
        """Fetch live Valve hero abilities, Scepter/Shard, exact Talent values + STRATZ Immortal talent rates & recent patch notes."""
        patch = self.ensure_fresh_patch()
        hero = self.resolve_hero(hero_name)
        if not hero:
            return {"error": f"Hero '{hero_name}' not found."}
        hid = int(hero["id"])
        hname = hero["localized_name"]
        now = time.time()

        # Check live Valve herodata cache (6h TTL per patch)
        vhero = None
        vcached = self._valve_hero_cache.get(hid)
        if vcached and (now - vcached[0] < 21600):
            vhero = vcached[1]
        else:
            try:
                r = requests.get(f"{VALVE_DATAFEED}/herodata?language=english&hero_id={hid}", headers=HTTP_HEADERS, timeout=6)
                if r.status_code == 200:
                    hlist = r.json().get("result", {}).get("data", {}).get("heroes") or []
                    if hlist:
                        vhero = hlist[0]
                        self._valve_hero_cache[hid] = (now, vhero)
            except Exception:
                pass

        # Format abilities & upgrades
        ab_lines = []
        scepter_lines = []
        shard_lines = []
        talent_lines = []

        if vhero:
            bonus_lookup: Dict[Tuple[str, str], str] = {}
            for ab in (vhero.get("abilities") or []) + (vhero.get("facet_abilities") or []):
                ab_title = _clean_html(ab.get("name_loc", ""))
                ab_desc = _clean_html(ab.get("desc_loc", ""))
                sv_stats = []
                for sv in ab.get("special_values") or []:
                    vn = (sv.get("name") or "").lower()
                    vals = sv.get("values_float") or []
                    heading = _clean_html(sv.get("heading_loc", "")).rstrip(":")
                    if heading and vals and any(float(x) != 0 for x in vals):
                        fmt_v = "/".join(str(int(float(x))) if float(x).is_integer() else f"{float(x):g}" for x in vals)
                        pct = "%" if sv.get("is_percentage") else ""
                        sv_stats.append(f"{heading.title()}: {fmt_v}{pct}")
                    for b in sv.get("bonuses") or []:
                        bv = float(b.get("value") or 0)
                        fv = str(int(bv)) if bv.is_integer() else f"{bv:g}"
                        bonus_lookup[(b.get("name", ""), vn)] = fv
                        bonus_lookup[(b.get("name", ""), f"bonus_{vn}")] = fv

                cds = [x for x in (ab.get("cooldowns") or []) if x]
                mcs = [x for x in (ab.get("mana_costs") or []) if x]
                tags = []
                if ab.get("ability_is_innate"):
                    tags.append("Innate")
                if cds:
                    tags.append("CD: " + "/".join(f"{float(x):g}" for x in cds) + "s")
                if mcs:
                    tags.append("Mana: " + "/".join(f"{float(x):g}" for x in mcs))
                if ab_title and ab_desc:
                    ab_lines.append(f"• {ab_title}" + (f" [{', '.join(tags)}]" if tags else "") + f": {ab_desc}" + (f" ({'; '.join(sv_stats[:4])})" if sv_stats else ""))
                scep_loc = _clean_html(ab.get("scepter_loc", ""))
                shard_loc = _clean_html(ab.get("shard_loc", ""))
                if scep_loc or (ab.get("ability_is_granted_by_scepter") and ab_desc):
                    scepter_lines.append(f"{ab_title}: {scep_loc or ab_desc}")
                if shard_loc or (ab.get("ability_is_granted_by_shard") and ab_desc):
                    shard_lines.append(f"{ab_title}: {shard_loc or ab_desc}")

            raw_talents = vhero.get("talents") or []
            for idx in range(0, min(len(raw_talents), 8), 2):
                lvl = 10 + (idx // 2) * 5
                pair_names = []
                for t in raw_talents[idx:idx + 2]:
                    tk = t.get("name", "")
                    loc = t.get("name_loc", "")
                    def _sub_b(m, tkey=tk):
                        sgn, vname = m.group(1) or "", m.group(2).lower()
                        val = bonus_lookup.get((tkey, vname)) or (bonus_lookup.get((tkey, vname[6:])) if vname.startswith("bonus_") else None)
                        if val is not None:
                            return f"{sgn}{val.lstrip('+-') if sgn else val}"
                        return self.abilities.get(tkey, {}).get("dname", sgn)
                    resolved = _clean_html(re.sub(r"([+-]?)\{s:([^}]+)\}", _sub_b, loc))
                    if "{s:" in resolved or not resolved:
                        resolved = self.abilities.get(tk, {}).get("dname", tk)
                    pair_names.append(resolved)
                talent_lines.append(f"Lvl {lvl}: {' OR '.join(pair_names)}")
        else:
            # Bundled fallback
            h_abs = self.hero_abilities.get(hero.get("name", ""), {})
            for ab_k in h_abs.get("abilities", []):
                if isinstance(ab_k, str) and not ab_k.startswith("generic_"):
                    abd = self.abilities.get(ab_k, {})
                    if abd.get("desc"):
                        ab_lines.append(f"• {abd.get('dname', ab_k)}: {_clean_html(abd.get('desc'))}")
            ag = self.aghs_by_id.get(hid, {})
            if ag.get("scepter_desc"):
                scepter_lines.append(_clean_html(ag["scepter_desc"]))
            if ag.get("shard_desc"):
                shard_lines.append(_clean_html(ag["shard_desc"]))
            by_l = defaultdict(list)
            for t in h_abs.get("talents", []):
                by_l[t.get("level", 1) * 5 + 5].append(self.abilities.get(t["name"], {}).get("dname", t["name"]))
            talent_lines = [f"Lvl {l}: {' OR '.join(v)}" for l, v in sorted(by_l.items())]

        # Check recent patch changes for this hero
        recent_changes = []
        for ver in dict.fromkeys([self.major_patch, self.active_patch]):
            pnotes = self.fetch_live_patch_notes(ver, hero_filter=hname)
            if pnotes.get("hero_changes"):
                recent_changes.append(f"Patch {ver}: " + " | ".join(pnotes["hero_changes"]))

        return {
            "hero_name": hname,
            "patch": patch,
            "primary_attr": str(hero.get("primary_attr", "")).upper().replace("ALL", "UNIVERSAL"),
            "attack_type": hero.get("attack_type", ""),
            "roles": hero.get("roles", []),
            "abilities": ab_lines,
            "aghanims_scepter": " | ".join(scepter_lines) or "No Scepter upgrade.",
            "aghanims_shard": " | ".join(shard_lines) or "No Shard upgrade.",
            "talents": talent_lines,
            "recent_patch_changes": recent_changes,
        }

    def fetch_live_item_details(self, item_name: str) -> Dict[str, Any]:
        self.ensure_fresh_patch()
        res = self.resolve_item(item_name)
        if not res:
            return {"error": f"Item '{item_name}' not found."}
        ikey, it = res
        dname = it.get("dname") or item_name
        if ikey in self.removed_item_keys:
            return {
                "item_name": dname,
                "status": "REMOVED",
                "patch": self.active_patch,
                "note": self.removed_item_keys[ikey],
            }
        comps = [self.items.get(c, {}).get("dname", c) for c in (it.get("components") or []) if c and not c.startswith("recipe_")]
        if any(str(c).startswith("recipe_") for c in (it.get("components") or [])) or it.get("recipeCost"):
            comps.append(f"Recipe ({it.get('recipeCost') or ''}g)".replace(" ()g", "").strip())
        stats = []
        for a in it.get("attrib") or []:
            val = a.get("value")
            if val and str(val) != "0":
                disp = _clean_html(a.get("display") or a.get("header") or a.get("key", ""))
                vstr = "/".join(map(str, val)) if isinstance(val, list) else str(val)
                stats.append(disp.replace("{value}", vstr) if "{value}" in disp else f"{disp.rstrip(':')} {vstr}")
        effects = []
        for ab in it.get("abilities") or []:
            effects.append(f"{ab.get('type', '').title()} - {ab.get('title', '')}: {_clean_html(ab.get('description'))}")
        for nk in ("notes", "hint", "desc"):
            if _clean_html(it.get(nk)):
                effects.append(_clean_html(it.get(nk)))

        return {
            "item_name": dname,
            "key": ikey,
            "icon": self.item_icon_url(ikey),
            "patch": self.active_patch,
            "cost": it.get("cost") or 0,
            "neutral_tier": it.get("tier"),
            "components": comps or ["Bought directly from shop"],
            "stats": stats,
            "effects": effects,
        }

    def fetch_live_patch_notes(self, version: Optional[str] = None, hero_filter: Optional[str] = None) -> Dict[str, Any]:
        self.ensure_fresh_patch()
        ver = (version or self.active_patch).strip().lstrip("vV")
        now = time.time()
        raw_pn = None
        cached = self._patch_notes_cache.get(ver)
        if cached and (now - cached[0] < 10800):
            raw_pn = cached[1]
        else:
            try:
                r = requests.get(f"{VALVE_DATAFEED}/patchnotes?version={ver}&language=english", headers=HTTP_HEADERS, timeout=8)
                if r.status_code == 200 and r.json().get("success", True):
                    raw_pn = r.json()
                    self._patch_notes_cache[ver] = (now, raw_pn)
            except Exception:
                pass

        if not raw_pn:
            return {"patch": ver, "general": [], "item_changes": [], "hero_changes": []}

        gen_lines = []
        for sec in raw_pn.get("general_notes") or []:
            for g in (sec.get("generic") or [])[:14]:
                nt = _clean_html(g.get("note", ""))
                if nt and not g.get("hide_dot"):
                    gen_lines.append(nt)

        id_to_item = {int(v["id"]): v.get("dname", k) for k, v in self.items.items() if v.get("id")}
        item_lines = []
        for it_e in (raw_pn.get("items") or [])[:25]:
            aid = it_e.get("ability_id")
            if aid is None or aid < 0:
                continue
            inm = id_to_item.get(aid, f"Item {aid}")
            tag = _clean_html(it_e.get("title", ""))
            notes = [_clean_html(n.get("note", "")) for n in (it_e.get("ability_notes") or [])[:2] if _clean_html(n.get("note", ""))]
            if notes:
                item_lines.append(f"{inm}" + (f" ({tag})" if tag else "") + f": {'; '.join(notes)}")

        target_hero = self.resolve_hero(hero_filter) if hero_filter else None
        target_hid = int(target_hero["id"]) if target_hero else None
        ab_id_to_name = {int(v["id"]): v.get("dname", k) for k, v in self.abilities.items() if str(v.get("id", "")).isdigit()}
        hero_lines = []
        for h_e in raw_pn.get("heroes") or []:
            hid = h_e.get("hero_id")
            if target_hid is not None and hid != target_hid:
                continue
            hnm = self.hero_by_id.get(hid, {}).get("localized_name", f"Hero {hid}")
            parts = [_clean_html(n.get("note", "")) for n in (h_e.get("hero_notes") or [])[:3] if _clean_html(n.get("note", ""))]
            for ab_e in (h_e.get("abilities") or [])[:4]:
                ab_nm = ab_id_to_name.get(ab_e.get("ability_id"), "Ability")
                for an in (ab_e.get("ability_notes") or [])[:2]:
                    ant = _clean_html(an.get("note", ""))
                    if ant:
                        parts.append(f"{ab_nm}: {ant}")
            if parts:
                hero_lines.append(f"{hnm}: {'; '.join(parts[:5])}")
            if target_hid is None and len(hero_lines) >= 20:
                break

        return {
            "patch": ver,
            "general": gen_lines[:15],
            "item_changes": item_lines[:20],
            "hero_changes": hero_lines,
        }

    def fetch_immortal_tier_list(self, position: Optional[str] = None, limit: int = 12) -> Dict[str, Any]:
        """Return live Pos 1-5 pure Immortal Ranked Meta Tier List (<=7d & post-patch) with Bayesian S/A/B tiers."""
        patch = self.ensure_fresh_patch()
        pos_enum = self.parse_role_enum(position) if position and position.upper() != "ALL" else None
        if pos_enum == "SUPPORT_ANY":
            pos_enum = "POSITION_5"

        dists = self.get_all_role_distributions()
        ranked = []

        if dists:
            if pos_enum:
                pool_total = sum(
                    e["matches"]
                    for entries in dists.values()
                    for e in entries
                    if e["position"] == pos_enum
                )
                min_matches = max(150, int(pool_total * 0.008))
            else:
                pool_total = sum(e["matches"] for entries in dists.values() for e in entries)
                min_matches = max(250, int(pool_total * 0.003))

            prior_games = 350.0
            for hid, entries in dists.items():
                h = self.hero_by_id.get(hid)
                if not h:
                    continue
                if pos_enum:
                    row = next((e for e in entries if e["position"] == pos_enum), None)
                    if not row or row["matches"] < min_matches or row["pick_share"] < 12.0:
                        continue
                    wr = row["win_rate"]
                    mc = row["matches"]
                    wc = row["wins"]
                    role_label = POS_NAMES[pos_enum]
                else:
                    tot_m = sum(e["matches"] for e in entries)
                    tot_w = sum(e["wins"] for e in entries)
                    if tot_m < min_matches:
                        continue
                    wr = round(tot_w / tot_m * 100, 1)
                    mc = tot_m
                    wc = tot_w
                    role_label = entries[0]["label"] if entries else "Core"

                # Empirical Bayes shrunk win rate (keeps S > A > B strictly monotonic while penalizing tiny samples)
                adj_wr = ((wc + 0.50 * prior_games) / (mc + prior_games)) * 100.0
                tier = "S" if adj_wr >= 52.0 else ("A" if adj_wr >= 50.8 else "B")
                ranked.append({
                    "hero_id": hid,
                    "hero_name": h["localized_name"],
                    "hero_icon": self.hero_icon_url(hid),
                    "role": role_label,
                    "win_rate": wr,
                    "matches": mc,
                    "tier": tier,
                    "_score": adj_wr,
                })

        ranked.sort(key=lambda x: (x["_score"], x["win_rate"]), reverse=True)
        for r in ranked:
            r.pop("_score", None)

        return {
            "patch": patch,
            "window_days": self.active_window_days,
            "position": POS_NAMES.get(pos_enum, "All Roles") if pos_enum else "All Roles",
            "heroes": ranked[: max(1, min(limit, 30))],
        }


live_engine = LiveDotaEngine()
