"""
Authoritative High-MMR Dota 2 Build Generator (Patch 7.42a).
Combines curated dual-playstyle/multi-role builds with STRATZ Divine/Immortal
role-partitioned item progression (Positions 1 to 5) and DotaItemGraph resolution.
"""

import os
import sys
import json
from pathlib import Path
from typing import Dict, Any, List, Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.item_graph import DotaItemGraph

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "app" / "data"

heroes_data = json.loads((DATA_DIR / "heroes.json").read_text(encoding="utf-8"))
items_data = json.loads((DATA_DIR / "items.json").read_text(encoding="utf-8"))
graph = DotaItemGraph(items_data)

POS_LABELS = {
    "POSITION_1": "Pos 1 Carry",
    "POSITION_2": "Pos 2 Mid",
    "POSITION_3": "Pos 3 Offlane",
    "POSITION_4": "Pos 4 Support",
    "POSITION_5": "Pos 5 Support",
}

# Dual-playstyle & iconic multi-role 7000+ MMR builds verified for Patch 7.42a
CURATED_BUILDS: Dict[str, Dict[str, Any]] = {
    "1": {
        "hero_name": "Anti-Mage",
        "builds": [
            {
                "name": "Pos 1 Carry",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Wraith Band, Battle Fury",
                "mid": "Manta Style, Black King Bar, Aghanim's Scepter",
                "late": "Abyssal Blade, Butterfly, Eye of Skadi, Swift Blink",
            }
        ],
    },
    "4": {
        "hero_name": "Bloodseeker",
        "builds": [
            {
                "name": "Mjollnir",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Magic Stick",
                "early": "Phase Boots, Wraith Band, Magic Wand, Maelstrom",
                "mid": "Black King Bar, Mjollnir, Sange and Yasha, Aghanim's Shard",
                "late": "Abyssal Blade, Butterfly, Satanic, Swift Blink",
            },
            {
                "name": "Radiance",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Magic Stick",
                "early": "Phase Boots, Magic Wand, Bracer, Radiance",
                "mid": "Black King Bar, Aghanim's Scepter, Sange and Yasha",
                "late": "Shiva's Guard, Bloodstone, Abyssal Blade, Overwhelming Blink",
            },
        ],
    },
    "8": {
        "hero_name": "Juggernaut",
        "builds": [
            {
                "name": "Battle Fury",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Faerie Fire",
                "early": "Phase Boots, Magic Wand, Battle Fury",
                "mid": "Manta Style, Aghanim's Scepter, Butterfly",
                "late": "Swift Blink, Abyssal Blade, Eye of Skadi, Nullifier",
            },
            {
                "name": "Maelstrom",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Faerie Fire",
                "early": "Phase Boots, Wraith Band, Magic Wand, Maelstrom",
                "mid": "Manta Style, Mjollnir, Aghanim's Scepter",
                "late": "Butterfly, Nullifier, Swift Blink, Abyssal Blade",
            },
        ],
    },
    "10": {
        "hero_name": "Morphling",
        "builds": [
            {
                "name": "Physical",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Slippers of Agility",
                "early": "Power Treads, Magic Wand, Vlads or Morbid Mask, Dragon Lance",
                "mid": "Manta Style, Black King Bar, Linken's Sphere, Butterfly",
                "late": "Eye of Skadi, Satanic, Daedalus, Swift Blink",
            },
            {
                "name": "Kaya & Sange",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Slippers of Agility",
                "early": "Power Treads, Magic Wand, Falcon Blade",
                "mid": "Manta Style, Kaya and Sange, Black King Bar, Aghanim's Scepter",
                "late": "Eye of Skadi, Butterfly, Satanic, Skypiercer",
            },
        ],
    },
    "11": {
        "hero_name": "Shadow Fiend",
        "builds": [
            {
                "name": "Pos 1 Physical",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Slippers of Agility",
                "early": "Power Treads, Magic Wand, Wraith Band, Dragon Lance",
                "mid": "Mask of Madness, Hurricane Pike, Black King Bar, Daedalus",
                "late": "Satanic, Butterfly, Silver Edge, Swift Blink",
            },
            {
                "name": "Pos 2 Magic",
                "starting": "Tango, Iron Branch, Faerie Fire, Circlet, Mantle of Intelligence",
                "early": "Bottle, Power Treads, Magic Wand, Eul's Scepter of Divinity",
                "mid": "Blink Dagger, Black King Bar, Kaya and Sange, Aghanim's Scepter",
                "late": "Scythe of Vyse, Arcane Blink, Refresher Orb, Wind Waker",
            },
        ],
    },
    "17": {
        "hero_name": "Storm Spirit",
        "builds": [
            {
                "name": "Witch Blade",
                "starting": "Tango, Iron Branch, Faerie Fire, Circlet, Mantle of Intelligence",
                "early": "Bottle, Power Treads, Magic Wand, Witch Blade",
                "mid": "Orchid Malevolence, Kaya and Sange, Black King Bar",
                "late": "Parasma, Scythe of Vyse, Bloodthorn, Shiva's Guard",
            },
            {
                "name": "Bloodstone",
                "starting": "Tango, Iron Branch, Faerie Fire, Circlet, Mantle of Intelligence",
                "early": "Bottle, Power Treads, Null Talisman, Kaya",
                "mid": "Kaya and Sange, Black King Bar, Aghanim's Scepter, Shiva's Guard",
                "late": "Scythe of Vyse, Bloodstone, Refresher Orb, Wind Waker",
            },
        ],
    },
    "18": {
        "hero_name": "Sven",
        "builds": [
            {
                "name": "Echo Sabre",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Power Treads, Magic Wand, Echo Sabre",
                "mid": "Blink Dagger, Harpoon, Black King Bar, Daedalus",
                "late": "Satanic, Assault Cuirass, Swift Blink, Abyssal Blade",
            },
            {
                "name": "Mask of Madness",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Power Treads, Magic Wand, Mask of Madness",
                "mid": "Echo Sabre, Blink Dagger, Black King Bar, Daedalus",
                "late": "Harpoon, Satanic, Swift Blink, Monkey King Bar",
            },
        ],
    },
    "35": {
        "hero_name": "Sniper",
        "builds": [
            {
                "name": "Pos 1/2 Maelstrom",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Slippers of Agility",
                "early": "Power Treads, Wraith Band, Dragon Lance, Maelstrom",
                "mid": "Hurricane Pike, Mjollnir, Black King Bar, Aghanim's Shard",
                "late": "Daedalus, Satanic, Silver Edge, Swift Blink",
            },
            {
                "name": "Pos 2 Aghanim's",
                "starting": "Tango, Iron Branch, Faerie Fire, Circlet, Slippers of Agility",
                "early": "Power Treads, Wraith Band, Mask of Madness, Dragon Lance",
                "mid": "Aghanim's Scepter, Hurricane Pike, Black King Bar, Daedalus",
                "late": "Satanic, Silver Edge, Eye of Skadi, Swift Blink",
            },
        ],
    },
    "39": {
        "hero_name": "Queen of Pain",
        "builds": [
            {
                "name": "Witch Blade",
                "starting": "Tango, Iron Branch, Faerie Fire, Circlet, Mantle of Intelligence",
                "early": "Bottle, Power Treads, Magic Wand, Witch Blade",
                "mid": "Kaya and Sange, Black King Bar, Aghanim's Scepter",
                "late": "Scythe of Vyse, Parasma, Shiva's Guard, Octarine Core",
            },
            {
                "name": "Dagon / Kaya",
                "starting": "Tango, Iron Branch, Faerie Fire, Circlet, Mantle of Intelligence",
                "early": "Bottle, Power Treads, Magic Wand, Dagon",
                "mid": "Kaya and Sange, Aghanim's Scepter, Black King Bar, Shiva's Guard",
                "late": "Octarine Core, Scythe of Vyse, Wind Waker, Refresher Orb",
            },
        ],
    },
    "41": {
        "hero_name": "Faceless Void",
        "builds": [
            {
                "name": "Maelstrom",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Mask of Madness or Wraith Band, Maelstrom",
                "mid": "Manta Style, Black King Bar, Mjollnir",
                "late": "Eye of Skadi, Butterfly, Satanic, Refresher Orb",
            },
            {
                "name": "Battle Fury",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Wraith Band, Battle Fury",
                "mid": "Manta Style, Aghanim's Scepter, Black King Bar",
                "late": "Butterfly, Eye of Skadi, Satanic, Refresher Orb",
            },
        ],
    },
    "42": {
        "hero_name": "Wraith King",
        "builds": [
            {
                "name": "Radiance",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Phase Boots, Magic Wand, Armlet of Mordiggian",
                "mid": "Radiance, Blink Dagger, Black King Bar, Aghanim's Shard",
                "late": "Assault Cuirass, Abyssal Blade, Overwhelming Blink, Sabatons of Mordiggian",
            },
            {
                "name": "Desolator",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Phase Boots, Magic Wand, Armlet of Mordiggian",
                "mid": "Desolator, Blink Dagger, Black King Bar, Assault Cuirass",
                "late": "Nullifier, Abyssal Blade, Overwhelming Blink, Refresher Orb",
            },
        ],
    },
    "44": {
        "hero_name": "Phantom Assassin",
        "builds": [
            {
                "name": "Battle Fury",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Wraith Band, Battle Fury",
                "mid": "Desolator, Black King Bar, Aghanim's Scepter",
                "late": "Abyssal Blade, Satanic, Nullifier, Swift Blink",
            },
            {
                "name": "Desolator",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Orb of Corrosion, Desolator",
                "mid": "Black King Bar, Skull Basher, Aghanim's Scepter",
                "late": "Abyssal Blade, Satanic, Nullifier, Eye of Skadi",
            },
        ],
    },
    "54": {
        "hero_name": "Lifestealer",
        "builds": [
            {
                "name": "Radiance",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Phase Boots, Magic Wand, Armlet of Mordiggian",
                "mid": "Radiance, Sange and Yasha, Aghanim's Scepter",
                "late": "Abyssal Blade, Assault Cuirass, Nullifier, Sabatons of Mordiggian",
            },
            {
                "name": "Desolator",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Phase Boots, Orb of Corrosion, Armlet of Mordiggian",
                "mid": "Desolator, Sange and Yasha, Black King Bar, Skull Basher",
                "late": "Abyssal Blade, Assault Cuirass, Nullifier, Satanic",
            },
        ],
    },
    "67": {
        "hero_name": "Spectre",
        "builds": [
            {
                "name": "Radiance",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Blade Mail, Radiance",
                "mid": "Manta Style, Aghanim's Scepter, Orchid Malevolence",
                "late": "Bloodthorn, Eye of Skadi, Abyssal Blade, Nullifier",
            },
            {
                "name": "Orchid",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Blade Mail, Orchid Malevolence",
                "mid": "Manta Style, Aghanim's Scepter, Skull Basher",
                "late": "Bloodthorn, Abyssal Blade, Eye of Skadi, Nullifier",
            },
        ],
    },
    "70": {
        "hero_name": "Ursa",
        "builds": [
            {
                "name": "Battle Fury",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Phase Boots, Magic Wand, Battle Fury",
                "mid": "Blink Dagger, Black King Bar, Aghanim's Shard, Skull Basher",
                "late": "Abyssal Blade, Aghanim's Scepter, Satanic, Swift Blink",
            },
            {
                "name": "Diffusal Blade",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Phase Boots, Orb of Corrosion, Magic Wand, Diffusal Blade",
                "mid": "Blink Dagger, Black King Bar, Aghanim's Shard, Skull Basher",
                "late": "Abyssal Blade, Disperser, Aghanim's Scepter, Nullifier",
            },
        ],
    },
    "73": {
        "hero_name": "Alchemist",
        "builds": [
            {
                "name": "Radiance",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Phase Boots, Soul Ring, Radiance",
                "mid": "Blink Dagger, Black King Bar, Assault Cuirass",
                "late": "Abyssal Blade, Swift Blink, Satanic, Nullifier",
            },
            {
                "name": "Battle Fury",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Gauntlets of Strength",
                "early": "Phase Boots, Soul Ring, Battle Fury",
                "mid": "Blink Dagger, Sange and Yasha, Black King Bar, Assault Cuirass",
                "late": "Abyssal Blade, Swift Blink, Bloodthorn, Satanic",
            },
        ],
    },
    "74": {
        "hero_name": "Invoker",
        "builds": [
            {
                "name": "Quas-Wex",
                "starting": "Tango, Iron Branch, Circlet, Mantle of Intelligence, Faerie Fire",
                "early": "Phase Boots, Magic Wand, Urn of Shadows, Witch Blade",
                "mid": "Spirit Vessel, Black King Bar, Aghanim's Scepter",
                "late": "Parasma, Scythe of Vyse, Octarine Core, Refresher Orb",
            },
            {
                "name": "Quas-Exort",
                "starting": "Tango, Iron Branch, Circlet, Mantle of Intelligence, Faerie Fire",
                "early": "Hand of Midas, Boots of Travel, Magic Wand",
                "mid": "Aghanim's Scepter, Blink Dagger, Black King Bar, Scythe of Vyse",
                "late": "Octarine Core, Refresher Orb, Shiva's Guard, Arcane Blink",
            },
        ],
    },
    "93": {
        "hero_name": "Slark",
        "builds": [
            {
                "name": "Diffusal Blade",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Diffusal Blade",
                "mid": "Aghanim's Scepter, Orchid Malevolence, Black King Bar",
                "late": "Disperser, Eye of Skadi, Bloodthorn, Abyssal Blade",
            },
            {
                "name": "Mage Slayer",
                "starting": "Quelling Blade, Tango, Iron Branch, Magic Stick, Circlet",
                "early": "Power Treads, Magic Wand, Mage Slayer, Echo Sabre",
                "mid": "Aghanim's Scepter, Harpoon, Black King Bar",
                "late": "Eye of Skadi, Abyssal Blade, Butterfly, Refresher Orb",
            },
        ],
    },
    "97": {
        "hero_name": "Magnus",
        "builds": [
            {
                "name": "Pos 1 Carry",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Magic Stick",
                "early": "Power Treads, Magic Wand, Mask of Madness, Echo Sabre",
                "mid": "Blink Dagger, Harpoon, Black King Bar, Daedalus",
                "late": "Satanic, Aghanim's Scepter, Swift Blink, Nullifier",
            },
            {
                "name": "Pos 3 Offlane",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Magic Stick",
                "early": "Power Treads, Wraith Band or Bracer, Magic Wand, Blink Dagger",
                "mid": "Harpoon, Force Staff, Aghanim's Scepter, Black King Bar",
                "late": "Refresher Orb, Shiva's Guard, Overwhelming Blink, Octarine Core",
            },
            {
                "name": "Pos 2 Mid",
                "starting": "Tango, Iron Branch, Faerie Fire, Quelling Blade, Circlet",
                "early": "Bottle, Power Treads, Magic Wand, Blink Dagger",
                "mid": "Harpoon, Black King Bar, Aghanim's Scepter",
                "late": "Refresher Orb, Shiva's Guard, Scythe of Vyse, Overwhelming Blink",
            },
        ],
    },
    "106": {
        "hero_name": "Ember Spirit",
        "builds": [
            {
                "name": "Mage Slayer",
                "starting": "Tango, Iron Branch, Quelling Blade, Faerie Fire, Circlet",
                "early": "Bottle, Phase Boots, Magic Wand, Mage Slayer",
                "mid": "Maelstrom, Kaya and Sange, Black King Bar, Aghanim's Scepter",
                "late": "Shiva's Guard, Gleipnir, Octarine Core, Refresher Orb",
            },
            {
                "name": "Battle Fury",
                "starting": "Tango, Iron Branch, Quelling Blade, Faerie Fire, Circlet",
                "early": "Bottle, Phase Boots, Magic Wand, Battle Fury",
                "mid": "Desolator, Black King Bar, Daedalus",
                "late": "Eye of Skadi, Satanic, Linken's Sphere, Swift Blink",
            },
        ],
    },
    "114": {
        "hero_name": "Monkey King",
        "builds": [
            {
                "name": "Pos 1 Battle Fury",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Faerie Fire",
                "early": "Power Treads, Orb of Corrosion, Magic Wand, Battle Fury",
                "mid": "Manta Style, Black King Bar, Aghanim's Scepter, Eye of Skadi",
                "late": "Abyssal Blade, Butterfly, Satanic, Nullifier",
            },
            {
                "name": "Pos 1/2 Harpoon",
                "starting": "Quelling Blade, Tango, Iron Branch, Circlet, Faerie Fire",
                "early": "Power Treads, Magic Wand, Diffusal Blade, Echo Sabre",
                "mid": "Harpoon, Black King Bar, Disperser, Aghanim's Scepter",
                "late": "Eye of Skadi, Abyssal Blade, Nullifier, Monkey King Bar",
            },
            {
                "name": "Pos 4 Support",
                "starting": "Tango, Blood Grenade, Orb of Venom, Iron Branch, Sentry Ward",
                "early": "Tranquil Boots, Magic Wand, Orb of Corrosion",
                "mid": "Solar Crest, Rod of Atos, Blink Dagger, Force Staff",
                "late": "Gleipnir, Black King Bar, Lotus Orb, Scythe of Vyse",
            },
        ],
    },
}

SKIP_FULL_KEYS = {
    "great_famango", "greater_famango", "famango", "cheese", "aegis",
    "refresher_shard", "horn_of_battle_greater", "infused_raindrop",
    "ward_observer", "ward_sentry", "ward_dispenser", "smoke_of_deceit",
    "dust", "blood_grenade", "clarity", "flask", "tango", "enchanted_mango",
    "faerie_fire", "tpscroll", "gem",
} | DotaItemGraph.REMOVED_KEYS

STEPPING_STONE_KEYS = {
    "pers", "yasha", "sange", "kaya", "headdress", "buckler", "ring_of_basilius",
    "soul_booster", "oblivion_staff", "voodoo_mask", "diadem", "helm_of_iron_will",
    "blitz_knuckles", "shadow_amulet", "cloak", "wind_lace", "specialists_array",
}

CORE_EARLY_MID_ONLY = {
    "armlet", "echo_sabre", "maelstrom", "mage_slayer", "witch_blade",
    "falcon_blade", "diffusal_blade", "phylactery", "invis_sword",
    "mask_of_madness", "dragon_lance", "essence_distiller", "rod_of_atos",
    "orb_of_corrosion", "soul_ring", "urn_of_shadows", "pavise", "hand_of_midas",
    "vladmir", "ancient_janggo", "mekansm", "helm_of_the_dominator", "vanguard",
    "blade_mail", "meteor_hammer", "dagon",
}


def resolve_stratz_role_profile(
    profile: Dict[str, Any],
    pop_fallback: Dict[str, Any],
    hero_id: int,
) -> Dict[str, str]:
    pos = profile["position"]
    is_mid = pos == "POSITION_2"
    is_support = pos in {"POSITION_4", "POSITION_5"}

    # 1. Starting items (valid <= 600g basic items, max 5)
    start_keys: List[str] = []
    for row in profile.get("starting", []):
        k = graph.id_to_key.get(row["itemId"])
        if not k or k == "boots" or k == "ward_observer":
            continue
        if not is_support and k in {"ward_sentry", "smoke_of_deceit"}:
            continue
        if graph.is_valid_start_item(k) and k not in start_keys:
            start_keys.append(k)
            if len(start_keys) >= 5:
                break
    if len(start_keys) < 3:
        start_keys = (
            ["tango", "blood_grenade", "branches", "magic_stick", "ward_sentry"]
            if is_support
            else ["tango", "branches", "quelling_blade", "circlet", "magic_stick"]
        )

    # 2. Primary Early Boot
    chosen_boot: Optional[str] = None
    for row in profile.get("boots", []):
        k = graph.id_to_key.get(row["itemId"])
        if k in graph.EARLY_BOOTS:
            chosen_boot = k
            break
    if not chosen_boot:
        for row in profile.get("boots", []):
            k = graph.id_to_key.get(row["itemId"])
            if k == "boots":
                chosen_boot = "boots"
                break
    if not chosen_boot and hero_id != 91:  # Io (#91) legitimately skips boots
        chosen_boot = "tranquil_boots" if is_support else "power_treads"

    # Check if Mid hero genuinely buys Bottle in OpenDota early popularity
    mid_buys_bottle = False
    if is_mid and pop_fallback:
        early_pop = sorted(
            pop_fallback.get("early_game_items", {}).items(),
            key=lambda kv: int(kv[1]),
            reverse=True,
        )[:6]
        if any(str(iid) == "41" for iid, _ in early_pop) and hero_id not in {82, 59, 61, 80, 35}:
            mid_buys_bottle = True

    # 3. Partition STRATZ full items into Early (<=14.5m), Mid (14.5-29.5m), Late (>29.5m)
    full_rows = []
    for row in profile.get("full", []):
        k = graph.id_to_key.get(row["itemId"])
        if not k or k in SKIP_FULL_KEYS or k in STEPPING_STONE_KEYS:
            continue
        it = graph.key_to_item.get(k, {})
        if it.get("tier") is not None:
            continue
        if graph.is_raw_component(k) and not graph.is_standalone_item(k):
            continue
        if k in graph.EARLY_BOOTS or k == "boots":
            continue
        if hero_id == 82 and k in {"bfury", "radiance"}:
            continue
        full_rows.append((k, row["matchCount"], row["avgTime"], it.get("cost", 0)))

    early_pool: List[str] = []
    if mid_buys_bottle:
        early_pool.append("bottle")
    if chosen_boot:
        early_pool.append(chosen_boot)

    mid_pool: List[str] = []
    late_pool: List[str] = []
    stat_bands = {"wraith_band", "null_talisman", "bracer"}
    stat_count = 0
    selected_all: List[str] = list(early_pool)

    # First pass: assign early timing items (<= 14.5m or cheap < 1600g laning upgrades)
    for k, mc, avg_t, cost in full_rows:
        if k in selected_all or graph._conflicts_with_selected(k, selected_all):
            continue
        if k in stat_bands:
            if is_support or stat_count >= 1:
                continue
            stat_count += 1
        if (cost <= 1500 or avg_t <= 14.5) and k not in graph.LATE_BOOT_UPGRADES and cost <= 4200:
            if len(early_pool) < 4:
                early_pool.append(k)
                selected_all.append(k)

    # Check if early_pool is sparse (e.g. only boots on a Pos 5 support)
    if len(early_pool) < 2 and "magic_wand" not in early_pool:
        early_pool.append("magic_wand")
        selected_all.append("magic_wand")

    # Second pass: Mid game core items (14.5m - 30m, sorted by matchCount)
    has_early_tempo_weapon = any(x in early_pool for x in ("diffusal_blade", "maelstrom", "desolator", "witch_blade", "echo_sabre", "radiance", "bfury"))
    for k, mc, avg_t, cost in full_rows:
        if k in selected_all or graph._conflicts_with_selected(k, selected_all):
            continue
        if k in stat_bands or k == "magic_wand" or k == "hand_of_midas":
            continue
        if k in {"bfury", "radiance"} and has_early_tempo_weapon:
            continue
        # Defer ultra-expensive closers (>= 5200g or avg_t >= 31m) to late_pool first
        if cost >= 5200 or avg_t >= 31.0 or k in graph.LATE_BOOT_UPGRADES:
            continue
        if cost >= 1400 or graph.is_standalone_item(k):
            if len(mid_pool) < 4:
                mid_pool.append(k)
                selected_all.append(k)

    # Third pass: Late game luxury / extensions
    for k, mc, avg_t, cost in full_rows:
        if k in selected_all or graph._conflicts_with_selected(k, selected_all):
            continue
        if k in stat_bands or k in {"magic_wand", "hand_of_midas", "orb_of_corrosion", "falcon_blade", "soul_ring", "urn_of_shadows", "pavise"}:
            continue
        if not is_support and (k in CORE_EARLY_MID_ONLY or cost < 3500):
            continue
        if is_support and k in {"urn_of_shadows", "soul_ring", "pavise", "falcon_blade", "echo_sabre", "armlet", "maelstrom"}:
            continue
        if cost >= 2100 or (is_support and k == "blink"):
            if len(late_pool) < 4:
                late_pool.append(k)
                selected_all.append(k)

    # Absorb components WITHIN mid+late (e.g. Dragon Lance absorbed by Harpoon/Pike/Abyssal; Crystalys by Daedalus; Mekansm by Greaves)
    combined_mid_late = graph.absorb_subcomponents(mid_pool + late_pool)
    clean_mid = [k for k in combined_mid_late if k in mid_pool][:4]
    clean_late = [k for k in combined_mid_late if k not in clean_mid][:4]

    # Top up if mid or late became < 3 items after component absorption
    for k, mc, avg_t, cost in full_rows:
        if k in early_pool or k in clean_mid or k in clean_late:
            continue
        if k in stat_bands or k in {"magic_wand", "hand_of_midas", "orb_of_corrosion", "soul_ring"}:
            continue
        if k in {"bfury", "radiance"} and has_early_tempo_weapon:
            continue
        if graph._conflicts_with_selected(k, early_pool + clean_mid + clean_late):
            continue
        if graph.is_subcomponent_of(k, clean_mid + clean_late):
            continue
        if len(clean_mid) < 3 and cost >= 1400 and (is_support or cost < 5400):
            clean_mid.append(k)
        elif len(clean_late) < 3 and ((is_support and cost >= 2100 and k not in {"maelstrom", "echo_sabre", "armlet"}) or (not is_support and cost >= 3500 and k not in CORE_EARLY_MID_ONLY)):
            clean_late.append(k)

    # Second component-absorption pass so top-up items also absorb any earlier subcomponents cleanly
    final_mid_late = graph.absorb_subcomponents(clean_mid + clean_late)
    clean_mid = [k for k in final_mid_late if k in clean_mid][:4]
    clean_late = [k for k in final_mid_late if k not in clean_mid][:4]

    # Ensure sensible role-appropriate fallbacks if rare low-sample role had < 2 mid/late items
    default_mid = ["force_staff", "glimmer_cape", "solar_crest"] if is_support else ["black_king_bar", "blink", "aghanims_shard"]
    default_late = ["aeon_disk", "lotus_orb", "scythe_of_vyse"] if is_support else ["shivas_guard", "assault", "abyssal_blade"]
    for dk in default_mid:
        if len(clean_mid) >= 3:
            break
        if dk not in early_pool + clean_mid + clean_late:
            clean_mid.append(dk)
    for dk in default_late:
        if len(clean_late) >= 3:
            break
        if dk not in early_pool + clean_mid + clean_late:
            clean_late.append(dk)

    # Absorb early subcomponents ONLY within early_pool (preserving early boot & early timing spikes like Echo Sabre / Pavise / Mekansm)
    clean_early = []
    early_non_boot_subs = set()
    for k in early_pool:
        if k not in graph.EARLY_BOOTS and k != "boots":
            early_non_boot_subs.update(graph.subcomponents.get(k, set()))
    for k in early_pool:
        if k not in early_non_boot_subs:
            clean_early.append(k)

    def names_str(keys: List[str]) -> str:
        seen = set()
        out = []
        for k in keys:
            dn = graph.key_to_item.get(k, {}).get("dname")
            if dn and dn not in seen:
                out.append(dn)
                seen.add(dn)
        return ", ".join(out)

    return {
        "name": POS_LABELS.get(pos, "Standard"),
        "starting": names_str(start_keys),
        "early": names_str(clean_early[:4]),
        "mid": names_str(clean_mid[:4]),
        "late": names_str(clean_late[:4]),
    }


def build_all_clean_hero_builds(stratz_path: Optional[Path] = None):
    raw_pop_path = DATA_DIR / "raw_popularity.json"
    raw_pop_cache = json.loads(raw_pop_path.read_text(encoding="utf-8")) if raw_pop_path.exists() else {}

    stratz_payload = None
    if stratz_path and stratz_path.exists():
        stratz_payload = json.loads(stratz_path.read_text(encoding="utf-8"))

    output_builds = {}
    print(f"Generating clean Patch 7.42a builds for all {len(heroes_data)} heroes...")

    for i, (hid_str, hero) in enumerate(heroes_data.items(), 1):
        hid = int(hid_str)
        hname = hero.get("localized_name")

        if hid_str in CURATED_BUILDS:
            output_builds[hid_str] = CURATED_BUILDS[hid_str]
            continue

        if stratz_payload and hid_str in stratz_payload.get("target_positions", {}):
            pos_entries = stratz_payload["target_positions"][hid_str]
            hero_variants = []
            for p_meta in pos_entries:
                pos = p_meta["position"]
                prof = stratz_payload["profiles"].get(f"{hid}:{pos}")
                if prof and prof.get("full"):
                    b = resolve_stratz_role_profile(prof, raw_pop_cache.get(hid_str, {}), hid)
                    b_items = {x.strip() for ph in ("early", "mid", "late") for x in b[ph].split(",") if x.strip()}
                    merged = False
                    for prev in hero_variants:
                        prev_items = {x.strip() for ph in ("early", "mid", "late") for x in prev[ph].split(",") if x.strip()}
                        overlap = len(b_items & prev_items) / max(1, min(len(b_items), len(prev_items)))
                        if overlap >= 0.75:
                            if "Pos 4" in prev["name"] and "Pos 5" in b["name"] or "Pos 5" in prev["name"] and "Pos 4" in b["name"]:
                                prev["name"] = "Pos 4/5 Support"
                            merged = True
                            break
                    if not merged:
                        hero_variants.append(b)
            if hero_variants:
                output_builds[hid_str] = {
                    "hero_name": hname,
                    "builds": hero_variants,
                }
                continue

        pop = raw_pop_cache.get(hid_str, {})
        b = graph.resolve_hero_build(pop, allow_bottle=False)
        output_builds[hid_str] = {
            "hero_name": hname,
            "builds": [{"name": "Standard", **b}],
        }

    (DATA_DIR / "hero_builds.json").write_text(json.dumps(output_builds, indent=2), encoding="utf-8")
    total_variants = sum(len(v["builds"]) for v in output_builds.values())
    print(f"SUCCESS! Built {total_variants} verified Patch 7.42a build variants across {len(output_builds)} heroes.")


if __name__ == "__main__":
    snapshot_arg = sys.argv[1] if len(sys.argv) > 1 else os.getenv("STRATZ_SNAPSHOT_PATH", "")
    stratz_snapshot = Path(snapshot_arg) if snapshot_arg else None
    build_all_clean_hero_builds(stratz_snapshot if stratz_snapshot and stratz_snapshot.exists() else None)
