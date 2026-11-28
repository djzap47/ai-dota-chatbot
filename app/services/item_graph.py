"""
Dota 2 Item Crafting & Progression Graph.
Resolves recipe trees, recursive subcomponents, mutually exclusive item archetypes,
and starting/phase progression rules across live and bundled item catalogs.
"""

from typing import Any, Dict, List, Optional, Tuple


class DotaItemGraph:
    """
    Intelligent Dota 2 item crafting graph.
    Resolves recipe trees, component dependencies, and absorbs ingredients into completed items.
    """

    REMOVED_KEYS = {"javelin", "helm_of_the_overlord", "angels_demise"}
    EARLY_BOOTS = {"power_treads", "phase_boots", "arcane_boots", "tranquil_boots", "travel_boots"}
    LATE_BOOT_UPGRADES = {"guardian_greaves", "boots_of_bearing", "berserkers_sabatons", "travel_boots_2"}
    FARM_ENGINES = {"bfury", "radiance", "mjollnir", "gleipnir", "maelstrom"}
    DUAL_SWORDS = {"sange_and_yasha", "kaya_and_sange", "yasha_and_kaya"}

    def __init__(self, raw_items: Dict[str, Any]):
        self.raw = raw_items
        self.id_to_key: Dict[int, str] = {}
        self.key_to_item: Dict[str, Dict[str, Any]] = {}
        self.subcomponents: Dict[str, set] = {}

        for key, item in raw_items.items():
            if key in self.REMOVED_KEYS or item.get("is_obsolete"):
                continue
            iid = item.get("id")
            if iid:
                self.id_to_key[iid] = key
            self.key_to_item[key] = {
                "id": iid,
                "key": key,
                "dname": item.get("dname", key.replace("_", " ").title()),
                "cost": item.get("cost") or 0,
                "tier": item.get("tier"),
                "components": item.get("components") or [],
                "created": item.get("created", False),
            }

        self.ingredient_keys: set = set()
        for item in self.key_to_item.values():
            for comp_key in item["components"]:
                if comp_key and not comp_key.startswith("recipe_") and not comp_key.endswith("recipe"):
                    self.ingredient_keys.add(comp_key)

        for key in self.key_to_item:
            self._compute_subcomponents(key)

    def _compute_subcomponents(self, key: str, visited: Optional[set] = None) -> set:
        if key in self.subcomponents:
            return self.subcomponents[key]
        if visited is None:
            visited = set()
        if key in visited:
            return set()
        visited.add(key)

        item = self.key_to_item.get(key)
        if not item:
            return set()

        all_comps = set()
        for comp_key in item["components"]:
            if not comp_key or comp_key.startswith("recipe_") or comp_key.endswith("recipe"):
                continue
            all_comps.add(comp_key)
            all_comps.update(self._compute_subcomponents(comp_key, visited.copy()))

        self.subcomponents[key] = all_comps
        return all_comps

    def is_raw_component(self, key: str) -> bool:
        """Identify basic ingredients that have no recipe and exist to build higher items."""
        item = self.key_to_item.get(key)
        if not item:
            return True
        if key in self.ingredient_keys and not item.get("created"):
            return True
        return False

    def is_standalone_item(self, key: str) -> bool:
        """Standalone purchases not created via recipes (Blink Dagger, Ghost Scepter, Bottle, Gem)."""
        return key in {"blink", "ghost", "bottle", "gem", "ward_dispenser"}

    def is_trivial_consumable(self, key: str) -> bool:
        """Identify consumables and trivial starting items (cost <= 250, not neutral, not created)."""
        item = self.key_to_item.get(key)
        if not item:
            return False
        cost = item.get("cost", 0)
        return cost <= 250 and not item.get("created") and item.get("tier") is None

    def is_subcomponent_of(self, comp_key: str, parent_keys: Any) -> bool:
        """Check if comp_key is a recursive ingredient of any item in parent_keys."""
        for p in parent_keys:
            if comp_key in self.subcomponents.get(p, set()):
                return True
        return False

    def is_completed_boot(self, key: str) -> bool:
        """Identify early upgraded boots and late boot upgrades."""
        return key in self.EARLY_BOOTS or key in self.LATE_BOOT_UPGRADES

    def is_valid_start_item(self, key: str) -> bool:
        """Identify valid starting items (cost <= 600, basic item, not neutral)."""
        item = self.key_to_item.get(key)
        if not item:
            return False
        cost = item.get("cost", 0)
        return (
            0 < cost <= 600
            and not item.get("created")
            and item.get("tier") is None
            and not key.startswith("recipe_")
            and not key.endswith("recipe")
        )

    def absorb_subcomponents(self, item_keys: List[str]) -> List[str]:
        """
        Deduplication rule: If item A is an ingredient of another item B in the list,
        absorb and drop A, and deduplicate identical display names (e.g. Dagon levels).
        """
        all_subs = set()
        for k in item_keys:
            all_subs.update(self.subcomponents.get(k, set()))
        deduped = []
        seen_names = set()
        for k in item_keys:
            if k in all_subs:
                continue
            dname = self.key_to_item.get(k, {}).get("dname", k)
            if dname not in seen_names:
                deduped.append(k)
                seen_names.add(dname)
        return deduped

    def _conflicts_with_selected(self, k: str, selected: List[str]) -> bool:
        if k in self.DUAL_SWORDS and any(s in self.DUAL_SWORDS for s in selected):
            return True
        if k == "bfury" and any(s in {"radiance", "mjollnir", "gleipnir", "maelstrom"} for s in selected):
            return True
        if k == "radiance" and any(s in {"bfury", "mjollnir", "maelstrom"} for s in selected):
            return True
        if k in {"mjollnir", "gleipnir", "maelstrom"} and any(s in {"bfury", "radiance"} for s in selected):
            return True
        return False

    def resolve_hero_build(self, pop_data: Dict[str, Any], allow_bottle: bool = False) -> Dict[str, str]:
        def get_ranked(sec_name: str) -> List[Tuple[str, int]]:
            raw_dict = pop_data.get(sec_name, {})
            ranked = []
            for iid_str, count in sorted(raw_dict.items(), key=lambda x: int(x[1]), reverse=True):
                try:
                    iid = int(iid_str)
                    k = self.id_to_key.get(iid)
                    if k and k not in self.REMOVED_KEYS and not k.startswith("recipe_") and not k.endswith("recipe"):
                        ranked.append((k, int(count)))
                except ValueError:
                    continue
            return ranked

        start_r = get_ranked("start_game_items")
        early_r = get_ranked("early_game_items")
        mid_r = get_ranked("mid_game_items")
        late_r = get_ranked("late_game_items")

        chosen_boot = None
        for k, _ in early_r + mid_r:
            if k in self.EARLY_BOOTS:
                chosen_boot = k
                break
        if not chosen_boot:
            chosen_boot = "boots"
        boot_subs = self.subcomponents.get(chosen_boot, set()) if chosen_boot else set()

        late_candidates = []
        for k, _ in late_r:
            it = self.key_to_item.get(k, {})
            cost = it.get("cost", 0)
            if it.get("tier") is not None or k == "bottle":
                continue
            if self.is_valid_start_item(k) or cost <= 500:
                continue
            if self.is_raw_component(k) and not self.is_standalone_item(k):
                continue
            if k in self.EARLY_BOOTS or k == "hand_of_midas":
                continue
            if self._conflicts_with_selected(k, late_candidates):
                continue
            if cost >= 2200 or it.get("created"):
                if k not in late_candidates:
                    late_candidates.append(k)
        late_keys = self.absorb_subcomponents(late_candidates)[:5]
        late_subcomps = set()
        for k in late_keys:
            if k not in self.LATE_BOOT_UPGRADES:
                late_subcomps.update(self.subcomponents.get(k, set()))

        mid_candidates = []
        has_major_farming_item = any(x in late_keys for x in ["radiance", "bfury"])
        for k, _ in mid_r:
            it = self.key_to_item.get(k, {})
            cost = it.get("cost", 0)
            if it.get("tier") is not None or k == "bottle":
                continue
            if self.is_valid_start_item(k) or cost <= 500:
                continue
            if k in late_keys or k in late_subcomps:
                continue
            if self.is_raw_component(k) and not self.is_standalone_item(k):
                continue
            if k in self.EARLY_BOOTS or k == "hand_of_midas":
                continue
            if self._conflicts_with_selected(k, late_keys + mid_candidates):
                continue
            if cost >= 1400 or it.get("created") or self.is_standalone_item(k):
                if k not in mid_candidates:
                    mid_candidates.append(k)
                    if k in ["radiance", "bfury"]:
                        has_major_farming_item = True
        mid_keys = self.absorb_subcomponents(mid_candidates)[:4]
        mid_subcomps = set()
        for k in mid_keys:
            if k not in self.LATE_BOOT_UPGRADES:
                mid_subcomps.update(self.subcomponents.get(k, set()))

        all_higher_subcomps = late_subcomps.union(mid_subcomps).union(boot_subs)
        early_candidates = [chosen_boot] if chosen_boot else []
        stat_bands = {"wraith_band", "null_talisman", "bracer"}
        stat_band_count = 0
        for k, _ in early_r:
            it = self.key_to_item.get(k, {})
            if it.get("tier") is not None:
                continue
            if k == "bottle" and not allow_bottle:
                continue
            if self.is_completed_boot(k) or k == "boots":
                continue
            if k in stat_bands:
                if stat_band_count >= 1:
                    continue
                stat_band_count += 1
            if k in early_candidates or k in late_keys or k in mid_keys:
                continue
            if self.is_valid_start_item(k) or k in all_higher_subcomps:
                continue
            if self.is_raw_component(k) and not self.is_standalone_item(k):
                continue
            if k == "hand_of_midas" and has_major_farming_item:
                continue
            if self._conflicts_with_selected(k, late_keys + mid_keys + early_candidates):
                continue
            if it.get("created") or self.is_standalone_item(k) or it.get("cost", 0) >= 400:
                early_candidates.append(k)

        if len(early_candidates) < 2 and "magic_wand" not in early_candidates:
            early_candidates.append("magic_wand")
        early_keys = self.absorb_subcomponents(early_candidates)[:4]

        start_keys = []
        for k, _ in start_r:
            it = self.key_to_item.get(k, {})
            if it.get("tier") is not None or k == "boots":
                continue
            if self.is_valid_start_item(k) and k not in start_keys:
                start_keys.append(k)
                if len(start_keys) >= 5:
                    break
        if not start_keys:
            start_keys = ["tango", "branches", "faerie_fire", "magic_stick"]

        def to_dnames(keys: List[str], fallback: str) -> str:
            names = [self.key_to_item[k]["dname"] for k in keys if k in self.key_to_item and self.key_to_item[k]["dname"]]
            return ", ".join(names) if names else fallback

        return {
            "starting": to_dnames(start_keys, "Tango, Iron Branch, Magic Stick, Faerie Fire"),
            "early": to_dnames(early_keys, "Boots of Speed, Magic Wand"),
            "mid": to_dnames(mid_keys, "Blink Dagger, Force Staff, Glimmer Cape"),
            "late": to_dnames(late_keys, "Black King Bar, Scythe of Vyse, Aeon Disk"),
        }
