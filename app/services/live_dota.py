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
from app.services import api_cache
from app.services.item_graph import DotaItemGraph

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
VALVE_DATAFEED = "https://www.dota2.com/datafeed"
OPENDOTA_API = "https://api.opendota.com/api"
STRATZ_GQL = "https://api.stratz.com/graphql"
STEAM_CDN_HERO = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes"
STEAM_CDN_ITEM = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/items"
STEAM_CDN_ABILITY = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/abilities"
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DotaTracker/3.0"}

FALLBACK_NEUTRAL_TIERS: Dict[str, List[str]] = {
    "1": ["chipped_vest", "possessed_mask", "pogo_stick", "kobold_cup", "seeds_of_serenity", "pollywog_charm"],
    "2": ["imp_claw", "mana_draught", "defiant_shell", "crippling_crossbow", "gunpowder_gauntlet", "jidi_pollen_bag"],
    "3": ["serrated_shiv", "ceremonial_robe", "stormcrafter", "rattlecage", "dandelion_amulet", "prophets_pendulum"],
    "4": ["mind_breaker", "minotaur_horn", "giants_ring", "witchbane", "flicker", "dezun_bloodrite"],
    "5": ["stygian_desolator", "pirate_hat", "mirror_shield", "book_of_shadows", "unrelenting_eye", "fallen_sky"],
}

ROLE_IMMORTAL_BENCHMARKS: Dict[str, Dict[str, int]] = {
    "POSITION_1": {"gpm": 680, "xpm": 760, "lh10": 62},
    "POSITION_2": {"gpm": 620, "xpm": 740, "lh10": 58},
    "POSITION_3": {"gpm": 530, "xpm": 640, "lh10": 48},
    "POSITION_4": {"gpm": 370, "xpm": 500, "lh10": 18},
    "POSITION_5": {"gpm": 320, "xpm": 450, "lh10": 12},
}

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
        self._neutral_tiers_cache: Tuple[float, Dict[str, List[str]]] = (0.0, {})
        self._dryad_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}
        self._match_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}

        self._load_bundled_snapshot()

    def _load_bundled_snapshot(self):
        self.heroes = json.loads((DATA_DIR / "heroes.json").read_text(encoding="utf-8"))
        self.items = json.loads((DATA_DIR / "items.json").read_text(encoding="utf-8"))
        self.abilities = json.loads((DATA_DIR / "abilities.json").read_text(encoding="utf-8"))
        ab_ids_path = DATA_DIR / "ability_ids.json"
        self.ability_ids: Dict[str, str] = json.loads(ab_ids_path.read_text(encoding="utf-8")) if ab_ids_path.exists() else {}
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

        self.ability_id_to_key: Dict[int, str] = {}
        self.ability_key_to_id: Dict[str, int] = {}
        for aid_str, akey in (getattr(self, "ability_ids", None) or {}).items():
            if str(aid_str).isdigit() and akey:
                aid_int = int(aid_str)
                self.ability_id_to_key[aid_int] = akey
                self.ability_key_to_id[akey] = aid_int
        for akey, ab in self.abilities.items():
            aid = ab.get("id")
            if str(aid).isdigit():
                aid_int = int(aid)
                self.ability_id_to_key.setdefault(aid_int, akey)
                self.ability_key_to_id.setdefault(akey, aid_int)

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
                                     ("abilities", "abilities.json"), ("ability_ids", "ability_ids.json"),
                                     ("hero_abilities", "hero_abilities.json")]:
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
            self._neutral_tiers_cache = (0.0, {})
            self._dryad_cache.clear()
            api_cache.purge_expired_or_prefix()

    def hero_icon_url(self, hero_id: int) -> str:
        h = self.hero_by_id.get(hero_id, {})
        short = h.get("name", "").replace("npc_dota_hero_", "")
        return f"{STEAM_CDN_HERO}/{short}.png" if short else ""

    def item_icon_url(self, item_key: str) -> str:
        clean_key = re.sub(r"_[2-9]$", "", item_key or "")
        return f"{STEAM_CDN_ITEM}/{clean_key}.png" if clean_key else ""

    def ability_icon_url(self, ability_key: str) -> str:
        if not ability_key or ability_key.startswith(("generic_", "special_bonus_")):
            return ""
        return f"{STEAM_CDN_ABILITY}/{ability_key}.png"

    def _l2_get(self, cache_key: str) -> Optional[Any]:
        return api_cache.get_cached_payload(cache_key)

    def _l2_set(self, cache_key: str, payload: Any, ttl_seconds: int) -> None:
        api_cache.set_cached_payload(cache_key, payload, ttl_seconds)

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
        over the freshest ~48-60h live window (latest completed UTC day + live winHour)
        clipped to active_patch_timestamp (30m TTL in L1 + Supabase L2).
        """
        self.ensure_fresh_patch()
        now = time.time()
        ts, cached = self._role_dist_cache
        if cached and (now - ts < 1800):
            return cached

        l2_key = f"role_dist:v2:{self.active_patch}"
        l2_data = self._l2_get(l2_key)
        if isinstance(l2_data, dict) and l2_data.get("dists"):
            restored = {int(k): v for k, v in l2_data["dists"].items()}
            self.active_window_days = int(l2_data.get("window_days") or self.active_window_days)
            self._role_dist_cache = (now, restored)
            return restored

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
                self._l2_set(
                    l2_key,
                    {"window_days": self.active_window_days, "dists": {str(k): v for k, v in out.items()}},
                    1800,
                )
                return out
        except Exception as err:
            logger.warning("Live role distribution lookup fallback (%s)", type(err).__name__)
        return cached

    def get_active_neutral_tiers(self) -> Dict[str, List[str]]:
        """Load active Patch Tier 1-5 neutral artifact keys from Valve itemlist (6h L1+L2 cached)."""
        now = time.time()
        ts, cached = self._neutral_tiers_cache
        if cached and (now - ts < 21600):
            return cached

        l2_key = f"valve_neutrals:{self.active_patch}"
        l2_data = self._l2_get(l2_key)
        if isinstance(l2_data, dict) and l2_data.get("1"):
            self._neutral_tiers_cache = (now, l2_data)
            return l2_data

        tiers: Dict[str, List[str]] = {str(t): [] for t in range(1, 6)}
        try:
            res = requests.get(f"{VALVE_DATAFEED}/itemlist?language=english", headers=HTTP_HEADERS, timeout=6)
            if res.status_code == 200:
                vitems = (res.json().get("result") or {}).get("data", {}).get("itemabilities") or []
                for it in vitems:
                    nt = it.get("neutral_item_tier")
                    if nt is not None and 0 <= int(nt) <= 4:
                        ikey = str(it.get("name", "")).replace("item_", "")
                        if ikey and not ikey.startswith("enhancement_") and ikey in self.items:
                            tiers[str(int(nt) + 1)].append(ikey)
        except Exception:
            pass

        for t_str, fb_list in FALLBACK_NEUTRAL_TIERS.items():
            if not tiers[t_str]:
                tiers[t_str] = [k for k in fb_list if k in self.items]

        self._neutral_tiers_cache = (now, tiers)
        self._l2_set(l2_key, tiers, 21600)
        return tiers

    def _recommend_neutral_items(self, hero_id: int, pos: str) -> Dict[str, List[Dict[str, Any]]]:
        """Score active Tier 1-5 neutral artifacts for a hero + role using real item stats & mechanics."""
        tiers = self.get_active_neutral_tiers()
        hero = self.hero_by_id.get(hero_id, {})
        is_support = pos in {"POSITION_4", "POSITION_5"}
        is_offlane = pos == "POSITION_3"
        is_ranged = hero.get("attack_type") == "Ranged"
        attr = hero.get("primary_attr", "all")

        # Role priority keywords matched against item description/attrib/notes
        if is_support:
            kw_weights = {
                "cast range": 18, "mana": 14, "cooldown": 14, "heal": 14, "movement speed": 10,
                "gold": 12, "barrier": 10, "invisible": 10, "spell": 8, "dispel": 12, "banish": 10,
            }
            preferred_bonus = {"kobold_cup", "pollywog_charm", "mana_draught", "jidi_pollen_bag", "ceremonial_robe", "prophets_pendulum", "flicker", "witchbane", "book_of_shadows", "book_of_the_dead"}
        elif is_offlane:
            kw_weights = {
                "armor": 15, "health": 14, "magic resistance": 12, "barrier": 12, "cooldown": 10,
                "debuff": 10, "slow": 8, "status": 10, "aoe": 8, "speed": 6,
            }
            preferred_bonus = {"chipped_vest", "pogo_stick", "tumblers_toy", "defiant_shell", "crippling_crossbow", "rattlecage", "dandelion_amulet", "minotaur_horn", "giants_ring", "mirror_shield", "fallen_sky"}
        else:
            kw_weights = {
                "attack speed": 18, "attack damage": 18, "lifesteal": 15, "critical": 16,
                "true strike": 14, "armor": 10, "agility": 12, "all attributes": 12,
                "attack range": 16 if is_ranged else 0, "spell": 10 if attr == "int" else 2,
                "magic resistance": 8, "evasion": 10,
            }
            preferred_bonus = {"possessed_mask", "occult_bracelet", "imp_claw", "gunpowder_gauntlet", "serrated_shiv", "stormcrafter", "mind_breaker", "minotaur_horn", "stygian_desolator", "pirate_hat", "unrelenting_eye"}

        result: Dict[str, List[Dict[str, Any]]] = {}
        for t_str in ("1", "2", "3", "4", "5"):
            scored = []
            for ikey in tiers.get(t_str, []):
                it = self.items.get(ikey, {})
                blob = " ".join([
                    _clean_html(it.get("hint", "")),
                    _clean_html(it.get("notes", "")),
                    " ".join(_clean_html(a.get("display") or a.get("header") or a.get("key", "")) for a in (it.get("attrib") or [])),
                ]).lower()
                score = 20 if ikey in preferred_bonus else 0
                for kw, wt in kw_weights.items():
                    if wt > 0 and kw in blob:
                        score += wt
                if "attack range" in blob and not is_ranged:
                    score -= 10
                scored.append((score, ikey))
            scored.sort(key=lambda x: x[0], reverse=True)
            top_entries = []
            for _, ikey in scored[:2]:
                entry = self._item_entry(ikey)
                entry["tier"] = int(t_str)
                top_entries.append(entry)
            result[t_str] = top_entries
        return result

    def _build_skill_and_talent_data(
        self,
        hero_id: int,
        amax_rows: List[Dict[str, Any]],
        amin_rows: List[Dict[str, Any]],
        tal_rows: List[Dict[str, Any]],
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """Reconstruct live Divine/Immortal skill priority, Lvl 1-6 sequence, and Lv 10-25 talent stats."""
        hero = self.hero_by_id.get(hero_id, {})
        hkey = hero.get("name", "")
        h_abs = self.hero_abilities.get(hkey, {})
        raw_abs = [a for a in (h_abs.get("abilities") or []) if isinstance(a, str) and not a.startswith("generic_")]

        # Identify levelable active/passive abilities in order Q, W, E, ..., R
        levelable: List[Dict[str, Any]] = []
        slot_letters = ["Q", "W", "E", "D", "F"]
        non_ult_idx = 0
        for ab_k in raw_abs:
            ab = self.abilities.get(ab_k, {})
            dname = ab.get("dname") or ""
            beh = str(ab.get("behavior", "")).lower()
            if not dname or ab.get("is_innate") or "hidden" in beh:
                continue
            aid = int(ab["id"]) if str(ab.get("id", "")).isdigit() else self.ability_key_to_id.get(ab_k, 0)
            # Detect ultimate heuristically via last levelable skill / R slot or 3-point CD/mana scaling
            cds = ab.get("cd")
            is_ult = False
            if isinstance(cds, list) and len(cds) == 3 and len(levelable) >= 3:
                is_ult = True
            elif len(levelable) >= 3 and non_ult_idx >= 3:
                is_ult = True

            if is_ult:
                slot = "R"
            else:
                slot = slot_letters[min(non_ult_idx, len(slot_letters) - 1)]
                non_ult_idx += 1

            levelable.append({
                "key": ab_k,
                "id": aid,
                "name": dname,
                "slot": slot,
                "is_ult": is_ult,
                "icon": self.ability_icon_url(ab_k),
            })

        by_aid = {x["id"]: x for x in levelable if x["id"]}
        non_ults = [x for x in levelable if not x["is_ult"]]
        ults = [x for x in levelable if x["is_ult"]]

        # 1. Rank Max Priority via abilityMaxLevel weighted toward early max levels (<= 11)
        max_scores: Dict[int, float] = defaultdict(float)
        for row in amax_rows or []:
            aid = int(row.get("abilityId") or 0)
            lvl = int(row.get("level") or 18)
            mc = int(row.get("matchCount") or 0)
            if aid in by_aid and not by_aid[aid]["is_ult"] and lvl <= 12:
                weight = 1.6 if lvl <= 8 else (1.2 if lvl <= 10 else 0.7)
                max_scores[aid] += mc * weight

        max_order_objs = sorted(non_ults, key=lambda x: max_scores.get(x["id"], 0.0), reverse=True)
        max_order = [
            {"key": x["key"], "name": x["name"], "slot": x["slot"], "icon": x["icon"]}
            for x in max_order_objs[:3]
        ]

        # 2. Reconstruct Lvl 1-6 skill order from abilityMinLevel (when each skill is 1st unlocked) + #1 max priority
        first_lvl_avg: Dict[int, float] = {}
        min_tot: Dict[int, List[float]] = defaultdict(lambda: [0.0, 0.0])
        for row in amin_rows or []:
            aid = int(row.get("abilityId") or 0)
            lvl = int(row.get("level") or 99)
            mc = int(row.get("matchCount") or 0)
            if aid in by_aid and not by_aid[aid]["is_ult"] and 1 <= lvl <= 6:
                min_tot[aid][0] += mc
                min_tot[aid][1] += mc * lvl
        for aid, (mc, weighted_lvl) in min_tot.items():
            if mc > 0:
                first_lvl_avg[aid] = weighted_lvl / mc

        unlock_order = sorted(non_ults, key=lambda x: first_lvl_avg.get(x["id"], 10.0)) if first_lvl_avg else max_order_objs
        lvl_picks: List[Optional[Dict[str, Any]]] = [None] * 6
        counts: Dict[str, int] = defaultdict(int)

        def can_skill(ab_obj: Dict[str, Any], char_lvl: int) -> bool:
            c = counts[ab_obj["key"]]
            max_allowed = 3 if char_lvl >= 5 else (2 if char_lvl >= 3 else 1)
            return c < max_allowed

        # Level 6: Ultimate if hero has one
        if ults:
            lvl_picks[5] = ults[0]
            counts[ults[0]["key"]] += 1

        # Level 1 & 2: Top two distinct unlocked abilities (preferring different slots)
        p_idx = 0
        for ab_obj in unlock_order:
            if p_idx >= 2:
                break
            lvl_picks[p_idx] = ab_obj
            counts[ab_obj["key"]] += 1
            p_idx += 1

        # Fill Levels 3, 4, 5 (unlock 3rd basic skill around Lvl 4 if commonly skilled early, otherwise pump #1 max skill!)
        primary_max = max_order_objs[0] if max_order_objs else (non_ults[0] if non_ults else None)
        third_skill = unlock_order[2] if len(unlock_order) >= 3 else None
        for idx in range(6):
            if lvl_picks[idx] is not None:
                continue
            char_lvl = idx + 1
            chosen = None
            if char_lvl == 4 and third_skill and third_skill["id"] in first_lvl_avg and first_lvl_avg[third_skill["id"]] <= 4.6 and can_skill(third_skill, char_lvl):
                chosen = third_skill
            elif primary_max and can_skill(primary_max, char_lvl):
                chosen = primary_max
            else:
                for cand in max_order_objs:
                    if can_skill(cand, char_lvl):
                        chosen = cand
                        break
            if chosen:
                lvl_picks[idx] = chosen
                counts[chosen["key"]] += 1

        first_6 = [
            {
                "level": i + 1,
                "key": ab["key"],
                "name": ab["name"],
                "slot": ab["slot"],
                "icon": ab["icon"],
            }
            for i, ab in enumerate(lvl_picks)
            if ab is not None
        ]

        # 3. Talents (Levels 10, 15, 20, 25) matched with STRATZ pick/win rates
        tal_map: Dict[int, Tuple[int, int]] = {}
        for row in tal_rows or []:
            aid = int(row.get("abilityId") or 0)
            tal_map[aid] = (int(row.get("matchCount") or 0), int(row.get("winCount") or 0))

        by_tier: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for t in h_abs.get("talents") or []:
            tk = t.get("name", "")
            ab_t = self.abilities.get(tk, {})
            dname = ab_t.get("dname") or tk.replace("special_bonus_", "").replace("_", " ").title()
            dname = re.sub(r"\{s:[^}]+\}", "", dname).strip()
            aid = int(ab_t["id"]) if str(ab_t.get("id", "")).isdigit() else self.ability_key_to_id.get(tk, 0)
            mc, wc = tal_map.get(aid, (0, 0))
            lvl = int(t.get("level", 1)) * 5 + 5
            by_tier[lvl].append({
                "name": dname,
                "matches": mc,
                "win_rate": round(wc / mc * 100, 1) if mc > 0 else None,
            })

        talents_out: List[Dict[str, Any]] = []
        for lvl in sorted(by_tier.keys()):
            pair = by_tier[lvl][:2]
            tot_mc = sum(c["matches"] for c in pair)
            best_idx = 0
            best_score = -1.0
            for idx_c, c in enumerate(pair):
                mc = c.pop("matches", 0)
                c["pick_pct"] = round(mc / tot_mc * 100, 1) if tot_mc > 0 else None
                # Score recommended talent by empirical Bayes WR weighted with adoption share
                if tot_mc > 0 and c["win_rate"] is not None:
                    score = c["win_rate"] + (c["pick_pct"] or 0) * 0.04
                    if score > best_score:
                        best_score = score
                        best_idx = idx_c
            for idx_c, c in enumerate(pair):
                c["recommended"] = (tot_mc > 0 and idx_c == best_idx)
            talents_out.append({"level": lvl, "choices": pair})

        return {"max_order": max_order, "first_6_levels": first_6}, talents_out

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

        cache_key = f"build:v3:{patch}:{hid}:{','.join(target_positions)}"
        now = time.time()
        cached_entry = self._build_cache.get(cache_key)
        variants: List[Dict[str, Any]] = []

        if cached_entry and (now - cached_entry[0] < 7200):
            variants = cached_entry[1]["variants"]
        else:
            l2_entry = self._l2_get(cache_key)
            if isinstance(l2_entry, dict) and l2_entry.get("variants"):
                variants = l2_entry["variants"]
                self._build_cache[cache_key] = (now, l2_entry)
            elif settings.STRATZ_API_KEY:
                try:
                    subq = []
                    for idx, pos in enumerate(target_positions):
                        subq.append(f"""
                        s_{idx}: itemStartingPurchase(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ itemId matchCount winCount }}
                        b_{idx}: itemBootPurchase(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ itemId matchCount winCount }}
                        f_{idx}: itemFullPurchase(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}], matchLimit: 0) {{ itemId matchCount winCount time }}
                        amax_{idx}: abilityMaxLevel(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ abilityId level matchCount winCount }}
                        amin_{idx}: abilityMinLevel(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ abilityId level matchCount winCount }}
                        tal_{idx}: talent(heroId: {hid}, bracketBasicIds: [DIVINE_IMMORTAL], positionIds: [{pos}]) {{ abilityId matchCount winCount }}
                        """)
                    data = self._stratz_post("query { heroStats {\n" + "\n".join(subq) + "\n} }", timeout=12)
                    hs = data.get("heroStats") or {}

                    for idx, pos in enumerate(target_positions):
                        raw_full = hs.get(f"f_{idx}") or []
                        if not raw_full:
                            continue
                        skill_build, talents = self._build_skill_and_talent_data(
                            hid,
                            hs.get(f"amax_{idx}") or [],
                            hs.get(f"amin_{idx}") or [],
                            hs.get(f"tal_{idx}") or [],
                        )
                        neutral_items = self._recommend_neutral_items(hid, pos)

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
                            v1["skill_build"] = skill_build
                            v1["talents"] = talents
                            v1["neutral_items"] = neutral_items
                            v2 = self._cluster_single_path(hid, pos, role_mc, start_rows, boot_rows, full_agg,
                                                           forced_engine=e2, excluded_engines={e1}, variant_suffix=n2)
                            v2["pick_share"] = round(p2, 1)
                            v2["win_rate"] = round(wr2, 1)
                            v2["skill_build"] = skill_build
                            v2["talents"] = talents
                            v2["neutral_items"] = neutral_items
                            variants.extend([v1, v2])
                        else:
                            v = self._cluster_single_path(hid, pos, role_mc, start_rows, boot_rows, full_agg)
                            if pos in dist_by_pos:
                                v["pick_share"] = dist_by_pos[pos]["pick_share"]
                                v["win_rate"] = dist_by_pos[pos]["win_rate"]
                            v["skill_build"] = skill_build
                            v["talents"] = talents
                            v["neutral_items"] = neutral_items
                            variants.append(v)

                    if variants:
                        cache_payload = {"variants": variants}
                        self._build_cache[cache_key] = (now, cache_payload)
                        self._l2_set(cache_key, cache_payload, 7200)
                except Exception as err:
                    logger.warning("Live STRATZ build clustering fallback (%s)", type(err).__name__)

        # Fallback to bundled snapshot if offline or low-sample
        if not variants:
            bundled = self.bundled_builds.get(str(hid), {}).get("builds", [])
            fb_skill, fb_talents = self._build_skill_and_talent_data(hid, [], [], [])
            fb_neutrals = self._recommend_neutral_items(hid, req_pos or "POSITION_1")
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
                    "skill_build": fb_skill,
                    "talents": fb_talents,
                    "neutral_items": fb_neutrals,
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
        patch = self.ensure_fresh_patch()
        now = time.time()
        cached = self._matchup_cache.get(hero_id)
        if cached and (now - cached[0] < 7200):
            return cached[1]

        l2_key = f"matchup:v2:{patch}:{hero_id}"
        l2_val = self._l2_get(l2_key)
        if isinstance(l2_val, dict) and (l2_val.get("counters") or l2_val.get("vs_map")):
            self._matchup_cache[hero_id] = (now, l2_val)
            return l2_val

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
        if vs_map:
            self._l2_set(l2_key, payload, 7200)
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

    def fetch_hero_dryads(self, hero_ids: List[int]) -> Dict[int, Dict[str, Dict[int, Tuple[int, int]]]]:
        """
        Batch-fetch and cache (L1 + L2) STRATZ vs/with matchup counts for drafted hero IDs.
        Returns {hero_id: {"vs": {other_hid: (matches, hero_wins)}, "with": {other_hid: (matches, wins)}}}.
        """
        patch = self.ensure_fresh_patch()
        now = time.time()
        result: Dict[int, Dict[str, Dict[int, Tuple[int, int]]]] = {}
        missing: List[int] = []

        for hid in dict.fromkeys(hero_ids):
            c = self._dryad_cache.get(hid)
            if c and (now - c[0] < 7200):
                result[hid] = c[1]
                continue
            l2_key = f"dryad:v1:{patch}:{hid}"
            l2_val = self._l2_get(l2_key)
            if isinstance(l2_val, dict) and ("vs" in l2_val or "with" in l2_val):
                restored = {
                    "vs": {int(k): tuple(v) for k, v in (l2_val.get("vs") or {}).items()},
                    "with": {int(k): tuple(v) for k, v in (l2_val.get("with") or {}).items()},
                }
                self._dryad_cache[hid] = (now, restored)
                result[hid] = restored
            else:
                missing.append(hid)

        if missing and settings.STRATZ_API_KEY:
            try:
                q = f"""
                query {{
                  heroStats {{
                    matchUp(heroIds: {json.dumps(missing)}, bracketBasicIds: [DIVINE_IMMORTAL], take: 200) {{
                      heroId
                      vs {{ heroId2 matchCount winCount }}
                      with {{ heroId2 matchCount winCount }}
                    }}
                  }}
                }}
                """
                data = self._stratz_post(q, timeout=10)
                for row in (data.get("heroStats") or {}).get("matchUp") or []:
                    hid = int(row.get("heroId") or 0)
                    if not hid:
                        continue
                    vs_dict = {
                        int(v["heroId2"]): (int(v["matchCount"]), int(v["winCount"]))
                        for v in (row.get("vs") or [])
                        if v.get("heroId2") and (v.get("matchCount") or 0) >= 20
                    }
                    with_dict = {
                        int(w["heroId2"]): (int(w["matchCount"]), int(w["winCount"]))
                        for w in (row.get("with") or [])
                        if w.get("heroId2") and (w.get("matchCount") or 0) >= 20
                    }
                    entry = {"vs": vs_dict, "with": with_dict}
                    self._dryad_cache[hid] = (now, entry)
                    result[hid] = entry
                    self._l2_set(
                        f"dryad:v1:{patch}:{hid}",
                        {
                            "vs": {str(k): list(v) for k, v in vs_dict.items()},
                            "with": {str(k): list(v) for k, v in with_dict.items()},
                        },
                        7200,
                    )
            except Exception as err:
                logger.debug("Dryad matchup batch fallback (%s)", type(err).__name__)
        return result

    def _hero_mechanic_tags(self, hero_id: int) -> set:
        """Derive combat/draft mechanic tags for a hero from its abilities & base attributes."""
        hero = self.hero_by_id.get(hero_id, {})
        hkey = hero.get("name", "")
        h_abs = self.hero_abilities.get(hkey, {})
        tags = set()
        if hero.get("attack_type") == "Melee":
            tags.add("melee")
        else:
            tags.add("ranged")
        roles_lower = {r.lower() for r in (hero.get("roles") or [])}
        if "disabler" in roles_lower:
            tags.add("disable")
        if "durable" in roles_lower:
            tags.add("frontline")
        for ab_k in h_abs.get("abilities") or []:
            if not isinstance(ab_k, str) or ab_k.startswith("generic_"):
                continue
            ab = self.abilities.get(ab_k, {})
            desc = (ab.get("desc") or "").lower()
            beh = str(ab.get("behavior", "")).lower()
            bkb = ab.get("bkbpierce", "No")
            if "illusion" in desc and hero_id in {12, 89, 81, 109}:
                tags.add("illusions")
            if any(w in desc for w in ("blink", "puck", "orb", "remnant", "ball lightning", "leap", "elusive")) or "escape" in roles_lower:
                tags.add("mobile")
            if any(w in desc for w in ("regenerat", "lifesteal", "heals", "strength gain")) and hero_id in {59, 10, 36, 73, 99, 54, 91, 102, 42, 98}:
                tags.add("high_sustain")
            if any(w in desc for w in ("cleave", "split shot", "bounce", "glaive")) or ("point target" in beh and "damage" in desc) or ("no target" in beh and "damage" in desc):
                tags.add("aoe_clear")
            if any(w in desc for w in ("silence", "hex", "stun", "root", "shackle", "coil")) and ("unit target" in beh or "point target" in beh):
                tags.add("catch")
            if bkb == "Yes" and any(w in desc for w in ("stun", "taunt", "duel", "doom", "lasso", "grip", "roar", "chronosphere", "black hole", "reverse polarity")):
                tags.add("bkb_pierce_cc")
            if "break" in desc:
                tags.add("break_skill")
            if "heal" in desc or "barrier" in desc or "invulnerable" in desc or "banish" in desc or "shallow grave" in desc:
                tags.add("save")
        return tags

    def recommend_last_pick(
        self,
        role: str = "POSITION_1",
        ally_heroes: Optional[List[str]] = None,
        enemy_heroes: Optional[List[str]] = None,
        top_n: int = 5,
    ) -> Dict[str, Any]:
        """Rank the Top N last-pick heroes for a role using live STRATZ with/vs win-rates + draft mechanics."""
        patch = self.ensure_fresh_patch()
        pos_enum = self.parse_role_enum(role) or "POSITION_1"
        if pos_enum == "SUPPORT_ANY":
            pos_enum = "POSITION_5"

        allies: List[Dict[str, Any]] = []
        enemies: List[Dict[str, Any]] = []
        picked_ids = set()
        for raw_a in (ally_heroes or [])[:4]:
            h = self.resolve_hero(raw_a)
            if h and int(h["id"]) not in picked_ids:
                picked_ids.add(int(h["id"]))
                allies.append({"hero_id": int(h["id"]), "hero_name": h["localized_name"], "hero_icon": self.hero_icon_url(int(h["id"]))})
        for raw_e in (enemy_heroes or [])[:5]:
            h = self.resolve_hero(raw_e)
            if h and int(h["id"]) not in picked_ids:
                picked_ids.add(int(h["id"]))
                enemies.append({"hero_id": int(h["id"]), "hero_name": h["localized_name"], "hero_icon": self.hero_icon_url(int(h["id"]))})

        dists = self.get_all_role_distributions()
        pool_total = sum(e["matches"] for entries in dists.values() for e in entries if e["position"] == pos_enum) if dists else 0
        min_matches = max(120, int(pool_total * 0.005))

        candidates: List[Tuple[int, float, int]] = []
        for hid, h in self.hero_by_id.items():
            if hid in picked_ids:
                continue
            entries = dists.get(hid, []) if dists else []
            if entries:
                row = next((e for e in entries if e["position"] == pos_enum), None)
                if not row or row["matches"] < min_matches or row["pick_share"] < 10.0:
                    continue
                base_wr = float(row["win_rate"])
                mc = int(row["matches"])
                # Bayesian base score
                adj_wr = ((row["wins"] + 0.5 * 350.0) / (mc + 350.0)) * 100.0
                candidates.append((hid, round(adj_wr, 2), mc))
            elif not dists:
                roles = {r.lower() for r in (h.get("roles") or [])}
                pos_ok = (
                    (pos_enum == "POSITION_1" and "carry" in roles)
                    or (pos_enum == "POSITION_2" and ("nuker" in roles or "carry" in roles or "escape" in roles))
                    or (pos_enum == "POSITION_3" and ("durable" in roles or "initiator" in roles))
                    or (pos_enum in {"POSITION_4", "POSITION_5"} and "support" in roles)
                )
                if pos_ok:
                    candidates.append((hid, 50.0, 500))

        dryads = self.fetch_hero_dryads([x["hero_id"] for x in allies + enemies]) if (allies or enemies) else {}
        enemy_tags = {e["hero_id"]: self._hero_mechanic_tags(e["hero_id"]) for e in enemies}
        ally_tags = {a["hero_id"]: self._hero_mechanic_tags(a["hero_id"]) for a in allies}

        scored: List[Dict[str, Any]] = []
        for hid, base_wr, mc in candidates:
            c_tags = self._hero_mechanic_tags(hid)
            hname = self.hero_by_id[hid]["localized_name"]
            counter_deltas: List[Tuple[float, str]] = []
            synergy_deltas: List[Tuple[float, str]] = []
            reasons: List[str] = []

            for e in enemies:
                eid = e["hero_id"]
                ename = e["hero_name"]
                e_vs = (dryads.get(eid) or {}).get("vs", {}).get(hid)
                if e_vs and e_vs[0] >= 30:
                    emc, ewc = e_vs
                    # Candidate WR vs Enemy = 100 - Enemy WR vs Candidate
                    c_vs_e_wr = (emc - ewc) / emc * 100.0
                    delta = max(-6.5, min(6.5, c_vs_e_wr - base_wr))
                    counter_deltas.append((delta, f"{round(c_vs_e_wr, 1)}% WR vs {ename} ({delta:+.1f}%)"))
                et = enemy_tags.get(eid, set())
                if "illusions" in et and "aoe_clear" in c_tags:
                    counter_deltas.append((1.2, f"AoE/cleave answers {ename} illusions"))
                if "mobile" in et and "catch" in c_tags:
                    counter_deltas.append((1.0, f"Reliable catch vs mobile {ename}"))
                if "high_sustain" in et and "break_skill" in c_tags:
                    counter_deltas.append((1.2, f"Applies Break vs {ename}"))

            for a in allies:
                aid = a["hero_id"]
                aname = a["hero_name"]
                a_with = (dryads.get(aid) or {}).get("with", {}).get(hid)
                if a_with and a_with[0] >= 30:
                    wmc, wwc = a_with
                    c_with_a_wr = wwc / wmc * 100.0
                    delta = max(-5.0, min(5.0, c_with_a_wr - base_wr))
                    synergy_deltas.append((delta, f"{round(c_with_a_wr, 1)}% WR with {aname} ({delta:+.1f}%)"))
                at = ally_tags.get(aid, set())
                if aid == 97 and "melee" in c_tags and pos_enum == "POSITION_1":
                    synergy_deltas.append((1.4, "Melee carry scales massively with Empower"))
                elif "bkb_pierce_cc" in at and "ranged" in c_tags and pos_enum in {"POSITION_1", "POSITION_2"}:
                    synergy_deltas.append((0.9, f"Free damage follow-up during {aname} setup"))

            total_counter = sum(d for d, _ in counter_deltas)
            total_synergy = sum(d for d, _ in synergy_deltas)
            draft_score = base_wr + total_counter + total_synergy

            best_pos_reasons = sorted(
                [x for x in counter_deltas + synergy_deltas if x[0] > 0.3],
                key=lambda x: x[0],
                reverse=True,
            )
            reasons = [lbl for _, lbl in best_pos_reasons[:3]]
            if not reasons:
                reasons = [f"Strong {POS_NAMES[pos_enum]} meta pick ({base_wr:.1f}% WR)"]

            scored.append({
                "hero_id": hid,
                "hero_name": hname,
                "hero_icon": self.hero_icon_url(hid),
                "base_wr": round(base_wr, 1),
                "matches": mc,
                "counter_delta": round(total_counter, 1),
                "synergy_delta": round(total_synergy, 1),
                "draft_score": round(draft_score, 1),
                "reasons": reasons,
            })

        scored.sort(key=lambda x: (x["draft_score"], x["base_wr"]), reverse=True)
        top_recs = []
        for idx, rec in enumerate(scored[: max(1, min(top_n, 10))], 1):
            rec["rank"] = idx
            top_recs.append(rec)

        return {
            "card_type": "draft_recommendations",
            "patch": patch,
            "role": POS_NAMES.get(pos_enum, "Pos 1 Carry"),
            "position": pos_enum,
            "allies": allies,
            "enemies": enemies,
            "recommendations": top_recs,
        }

    def _fetch_opendota_match(self, match_id: int) -> Optional[Dict[str, Any]]:
        l2_key = f"od_match:{match_id}"
        cached = self._match_cache.get(match_id)
        if cached:
            return cached[1]
        l2_val = self._l2_get(l2_key)
        if isinstance(l2_val, dict) and l2_val.get("players"):
            self._match_cache[match_id] = (time.time(), l2_val)
            return l2_val
        try:
            r = requests.get(f"{OPENDOTA_API}/matches/{match_id}", headers=HTTP_HEADERS, timeout=10)
            if r.status_code == 200:
                js = r.json()
                if js and isinstance(js, dict) and js.get("players"):
                    self._match_cache[match_id] = (time.time(), js)
                    # Only keep compact fields in L2 so Supabase JSONB stays light
                    compact = {
                        "match_id": js.get("match_id", match_id),
                        "duration": js.get("duration"),
                        "radiant_win": js.get("radiant_win"),
                        "players": [
                            {
                                "account_id": p.get("account_id"),
                                "personaname": p.get("personaname"),
                                "player_slot": p.get("player_slot"),
                                "hero_id": p.get("hero_id"),
                                "lane_role": p.get("lane_role"),
                                "kills": p.get("kills"),
                                "deaths": p.get("deaths"),
                                "assists": p.get("assists"),
                                "gold_per_min": p.get("gold_per_min"),
                                "xp_per_min": p.get("xp_per_min"),
                                "net_worth": p.get("net_worth"),
                                "hero_damage": p.get("hero_damage"),
                                "tower_damage": p.get("tower_damage"),
                                "last_hits": p.get("last_hits"),
                                "denies": p.get("denies"),
                                "lh_t": (p.get("lh_t") or [])[:12],
                                "purchase_log": p.get("purchase_log") or [],
                                **{f"item_{s}": p.get(f"item_{s}") for s in range(6)},
                                "item_neutral": p.get("item_neutral"),
                            }
                            for p in js.get("players") or []
                        ],
                    }
                    self._l2_set(l2_key, compact, 21600)
                    return compact
        except Exception as err:
            logger.debug("OpenDota match fetch failed (%s)", type(err).__name__)
        return None

    def _fetch_stratz_match_fallback(self, match_id: int) -> Optional[Dict[str, Any]]:
        if not settings.STRATZ_API_KEY:
            return None
        try:
            q = f"""
            query {{
              match(id: {match_id}) {{
                id durationSeconds didRadiantWin
                players {{
                  steamAccountId isRadiant heroId position kills deaths assists
                  goldPerMinute experiencePerMinute networth heroDamage towerDamage numLastHits numDenies
                  item0Id item1Id item2Id item3Id item4Id item5Id neutral0Id
                }}
              }}
            }}
            """
            data = self._stratz_post(q, timeout=10)
            m = data.get("match")
            if not m or not m.get("players"):
                return None
            rad_idx, dire_idx = 0, 128
            players = []
            for p in m["players"]:
                is_rad = bool(p.get("isRadiant"))
                slot = rad_idx if is_rad else dire_idx
                if is_rad:
                    rad_idx += 1
                else:
                    dire_idx += 1
                players.append({
                    "account_id": p.get("steamAccountId"),
                    "player_slot": slot,
                    "hero_id": p.get("heroId"),
                    "position": p.get("position"),
                    "kills": p.get("kills") or 0,
                    "deaths": p.get("deaths") or 0,
                    "assists": p.get("assists") or 0,
                    "gold_per_min": p.get("goldPerMinute") or 0,
                    "xp_per_min": p.get("experiencePerMinute") or 0,
                    "net_worth": p.get("networth") or 0,
                    "hero_damage": p.get("heroDamage") or 0,
                    "tower_damage": p.get("towerDamage") or 0,
                    "last_hits": p.get("numLastHits") or 0,
                    "denies": p.get("numDenies") or 0,
                    "item_0": p.get("item0Id"),
                    "item_1": p.get("item1Id"),
                    "item_2": p.get("item2Id"),
                    "item_3": p.get("item3Id"),
                    "item_4": p.get("item4Id"),
                    "item_5": p.get("item5Id"),
                    "item_neutral": p.get("neutral0Id"),
                })
            return {"match_id": m.get("id", match_id), "duration": m.get("durationSeconds") or 0, "radiant_win": m.get("didRadiantWin"), "players": players}
        except Exception as err:
            logger.debug("STRATZ fallback match failed (%s)", type(err).__name__)
        return None

    def analyze_match(
        self,
        match_or_account_id: str,
        hero_hint: Optional[str] = None,
        account_id_hint: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Analyze a finished Dota 2 match by Match ID or 32/64-bit Steam Friend ID,
        comparing farm, KDA, item timings, and enemy counters against Immortal benchmarks.
        """
        patch = self.ensure_fresh_patch()
        digits = re.sub(r"\D", "", str(match_or_account_id or ""))
        if not digits:
            return {"error": "Please provide a valid Dota 2 Match ID or Steam Friend ID."}

        raw_id = int(digits)
        if raw_id >= 76561197960265728:
            raw_id -= 76561197960265728

        target_account_id = account_id_hint
        target_hero_obj = self.resolve_hero(hero_hint) if hero_hint else None
        target_hid = int(target_hero_obj["id"]) if target_hero_obj else None

        # Distinguish 32-bit Steam Friend ID (< 4.3B) vs Match ID (>= 4.3B)
        if raw_id < 4_300_000_000:
            target_account_id = raw_id
            try:
                rm = requests.get(f"{OPENDOTA_API}/players/{target_account_id}/recentMatches", headers=HTTP_HEADERS, timeout=8)
                recent = rm.json() if rm.status_code == 200 else []
            except Exception:
                recent = []
            if not isinstance(recent, list) or not recent:
                return {
                    "error": f"No recent public matches found for Steam Account ID {target_account_id}. "
                             "Ensure 'Expose Public Match Data' is enabled in Dota 2 Settings -> Social."
                }
            chosen_m = None
            if target_hid is not None:
                chosen_m = next((x for x in recent if x.get("hero_id") == target_hid), None)
            if chosen_m is None:
                chosen_m = recent[0]
            match_id = int(chosen_m["match_id"])
        else:
            match_id = raw_id

        match_data = self._fetch_opendota_match(match_id) or self._fetch_stratz_match_fallback(match_id)
        if not match_data or not match_data.get("players"):
            return {"error": f"Match {match_id} could not be loaded from OpenDota or STRATZ."}

        players = match_data["players"]
        target_player = None
        if target_account_id is not None:
            target_player = next((p for p in players if p.get("account_id") == target_account_id), None)
        if target_player is None and target_hid is not None:
            target_player = next((p for p in players if p.get("hero_id") == target_hid), None)
        if target_player is None:
            target_player = max(players, key=lambda p: p.get("gold_per_min") or 0)

        hid = int(target_player.get("hero_id") or 0)
        hero = self.hero_by_id.get(hid, {})
        hname = hero.get("localized_name", f"Hero {hid}")
        is_radiant = int(target_player.get("player_slot") or 0) < 128
        won = (is_radiant and bool(match_data.get("radiant_win"))) or ((not is_radiant) and (not bool(match_data.get("radiant_win"))))

        team_players = [p for p in players if (int(p.get("player_slot") or 0) < 128) == is_radiant]
        enemy_players = [p for p in players if (int(p.get("player_slot") or 0) < 128) != is_radiant]
        enemy_names = [self.hero_by_id[int(ep["hero_id"])]["localized_name"] for ep in enemy_players if int(ep.get("hero_id") or 0) in self.hero_by_id]

        # Infer Pos 1-5 role
        pos_enum = target_player.get("position")
        if pos_enum not in POS_NAMES:
            team_sorted = sorted(team_players, key=lambda p: p.get("gold_per_min") or 0, reverse=True)
            farm_rank = next((i for i, tp in enumerate(team_sorted) if tp is target_player), 0)
            if farm_rank >= 4:
                pos_enum = "POSITION_5"
            elif farm_rank == 3:
                pos_enum = "POSITION_4"
            elif target_player.get("lane_role") == 2 and farm_rank <= 2:
                pos_enum = "POSITION_2"
            elif farm_rank == 0:
                pos_enum = "POSITION_1"
            elif farm_rank == 1:
                pos_enum = "POSITION_2"
            else:
                pos_enum = "POSITION_3"

        imm_build = self.fetch_live_hero_build(hname, role=pos_enum, enemy_heroes=enemy_names)
        imm_timing: Dict[str, int] = {}
        for var in imm_build.get("variants") or []:
            for ph_items in (var.get("phases_rich") or {}).values():
                for it in ph_items:
                    if it.get("key") and it.get("min"):
                        imm_timing.setdefault(it["key"], int(it["min"]))

        duration_sec = int(match_data.get("duration") or 1800)
        duration_min = max(1, round(duration_sec / 60))
        duration_str = f"{duration_sec // 60}:{duration_sec % 60:02d}"
        gpm = int(target_player.get("gold_per_min") or 0)
        xpm = int(target_player.get("xp_per_min") or 0)
        kills = int(target_player.get("kills") or 0)
        deaths = int(target_player.get("deaths") or 0)
        assists = int(target_player.get("assists") or 0)
        nw = int(target_player.get("net_worth") or 0)
        lh = int(target_player.get("last_hits") or 0)
        dn = int(target_player.get("denies") or 0)
        hd = int(target_player.get("hero_damage") or 0)
        td = int(target_player.get("tower_damage") or 0)
        lh_t = target_player.get("lh_t") or []
        lh10 = int(lh_t[10]) if len(lh_t) > 10 else None

        bench = ROLE_IMMORTAL_BENCHMARKS.get(pos_enum, ROLE_IMMORTAL_BENCHMARKS["POSITION_1"])

        # Final items + purchase timings vs Immortal avg
        final_items: List[Dict[str, Any]] = []
        owned_keys = set()
        for slot in range(6):
            iid = target_player.get(f"item_{slot}")
            k = self.graph.id_to_key.get(iid) if iid else None
            if k:
                owned_keys.add(k)
                final_items.append(self._item_entry(k))
        n_iid = target_player.get("item_neutral")
        if n_iid:
            nk = self.graph.id_to_key.get(n_iid)
            if nk:
                final_items.append(self._item_entry(nk))

        item_timings: List[Dict[str, Any]] = []
        seen_log_keys = set()
        for entry in target_player.get("purchase_log") or []:
            k = entry.get("key")
            t_sec = int(entry.get("time") or 0)
            if not k or t_sec <= 0 or k in seen_log_keys:
                continue
            it = self.items.get(k, {})
            cost = int(it.get("cost") or 0)
            if cost >= 1400 or k in self.graph.EARLY_BOOTS:
                seen_log_keys.add(k)
                bought_min = round(t_sec / 60)
                imm_avg = imm_timing.get(k)
                delta = (bought_min - imm_avg) if imm_avg is not None else None
                item_timings.append({
                    "key": k,
                    "name": it.get("dname", k.replace("_", " ").title()),
                    "icon": self.item_icon_url(k),
                    "bought_min": bought_min,
                    "immortal_avg_min": imm_avg,
                    "delta_min": delta,
                })

        # Audit enemy counters vs owned/purchased items
        counter_audit = imm_build.get("counter_adaptations") or []
        missing_counters = []
        purchased_or_owned = owned_keys | seen_log_keys
        for ca in counter_audit:
            recs = ca.get("recommended_items") or []
            if recs and not any(r.get("key") in purchased_or_owned for r in recs):
                missing_counters.append(f"Skipped {recs[0]['name']} vs {ca['enemy_name']} ({'; '.join(ca.get('threats') or [])})")

        coaching_points: List[str] = []
        if gpm < bench["gpm"] - 60 and pos_enum in {"POSITION_1", "POSITION_2", "POSITION_3"}:
            coaching_points.append(f"Farm pace lagged Immortal {POS_NAMES[pos_enum]} benchmark ({gpm} vs {bench['gpm']} avg GPM).")
        elif gpm >= bench["gpm"]:
            coaching_points.append(f"Strong economy: {gpm} GPM exceeded the Immortal {POS_NAMES[pos_enum]} benchmark ({bench['gpm']}).")
        if lh10 is not None and pos_enum in {"POSITION_1", "POSITION_2", "POSITION_3"}:
            diff10 = lh10 - bench["lh10"]
            coaching_points.append(f"10-min CS: {lh10} last hits ({diff10:+d} vs {bench['lh10']} Immortal benchmark).")
        for tl in item_timings:
            if tl["delta_min"] is not None and abs(tl["delta_min"]) >= 2:
                word = "slower" if tl["delta_min"] > 0 else "faster"
                coaching_points.append(f"{tl['name']} at {tl['bought_min']}:00 ({abs(tl['delta_min'])}m {word} than ~{tl['immortal_avg_min']}:00 Immortal avg).")
        if deaths >= max(6, duration_min // 5):
            coaching_points.append(f"High death count ({deaths} deaths in {duration_str}) slowed key item spikes.")
        coaching_points.extend(missing_counters[:2])

        if not coaching_points:
            coaching_points.append(f"Solid overall {POS_NAMES[pos_enum]} performance ({kills}/{deaths}/{assists}, {gpm} GPM).")

        return {
            "card_type": "match_analysis",
            "patch": patch,
            "match_id": match_id,
            "result": "Victory" if won else "Defeat",
            "duration": duration_str,
            "hero_id": hid,
            "hero_name": hname,
            "hero_icon": self.hero_icon_url(hid),
            "role": POS_NAMES[pos_enum],
            "player_name": target_player.get("personaname") or hname,
            "stats": {
                "kda": f"{kills}/{deaths}/{assists}",
                "gpm": gpm,
                "gpm_bench": bench["gpm"],
                "xpm": xpm,
                "xpm_bench": bench["xpm"],
                "net_worth": nw,
                "last_hits": lh,
                "denies": dn,
                "lh10": lh10,
                "lh10_bench": bench["lh10"],
                "hero_damage": hd,
                "tower_damage": td,
            },
            "final_items": final_items,
            "item_timings": item_timings[:8],
            "enemies": [
                {"hero_name": en, "hero_icon": self.hero_icon_url(int(self.resolve_hero(en)["id"]))}
                for en in enemy_names if self.resolve_hero(en)
            ],
            "counter_adaptations": counter_audit,
            "coaching_points": coaching_points[:5],
            "replay_parsed": bool(item_timings),
        }


live_engine = LiveDotaEngine()
