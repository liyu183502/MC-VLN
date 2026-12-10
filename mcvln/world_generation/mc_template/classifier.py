"""根据原生资源路径分类，并应用下游放置器的静态筛选条件。"""

import re

_VILLAGE_STYLES = {"desert", "plains", "savanna", "snowy", "taiga"}
_VILLAGE_DIRS = {
    "streets": "road", "terminators": "road_end", "town_centers": "town_center",
    "animals": "entity", "villagers": "entity", "decays": "terrain_patch",
}
_FACILITIES = {
    "armorer", "butcher", "butchers", "cartographer", "fisher", "fletcher",
    "library", "mason", "masons", "shepherd", "shepherds", "stable", "tannery",
    "temple", "smith", "weaponsmith",
}
_PIECE_FAMILIES = {"bastion", "end_city", "igloo", "woodland_mansion", "pillager_outpost"}
_STANDALONE = {"house", "farm", "animal_pen", "facility", "town_center", "whole_ship", "portal"}


def _village_use(parts: list[str]) -> str:
    parent, name = parts[-2:]
    if parent in _VILLAGE_DIRS:
        return _VILLAGE_DIRS[parent]
    words = set(name.split("_"))
    if "lamp" in words or "decoration" in words or "accessory" in words:
        return "decoration"
    if name == "iron_golem":
        return "entity"
    if name == "well_bottom":
        return "component"
    if parent == "houses":
        if "farm" in words:
            return "farm"
        if {"animal", "pen"} <= words:
            return "animal_pen"
        if {"meeting", "point"} <= words:
            return "town_center"
        if words & _FACILITIES:
            return "facility"
        if words & {"house", "cottage"}:
            return "house"
    return "unknown"


def classify_path(template_id: str) -> dict:
    namespace, path = template_id.split(":", 1)
    parts = path.split("/")
    family = parts[0]
    category, use, style, environments = "unknown", "unknown", None, []
    if namespace == "minecraft" and len(parts) > 1:
        if family == "village":
            category, use = family, _village_use(parts)
            if parts[1] in _VILLAGE_STYLES:
                style = parts[1]
                environments = [style]
        elif family == "shipwreck":
            category = family
            name = parts[-1].split("_")
            if "full" in name or parts[-1].startswith("with_mast"):
                use = "whole_ship"
            elif "backhalf" in name or "fronthalf" in name:
                use = "ship_fragment"
            environments = ["ocean", "beach"]
        elif family in _PIECE_FAMILIES:
            category, use = family, "component"
        elif family in {"underwater_ruin", "fossil", "nether_fossils", "ruined_portal"}:
            category = family
            use = {"underwater_ruin": "ruin", "ruined_portal": "portal"}.get(family, "fossil")
            if family == "underwater_ruin":
                environments = ["ocean"]
    return {"category": category, "subcategory": use, "style": style,
            "suitable_environments": environments,
            "abandoned": family == "village" and "zombie" in parts[1:-1]}


def selection(classification: dict, size: list[int]) -> dict:
    placeable = max(size) <= 48
    use = classification["subcategory"]
    reasons = ["within_48_blocks_per_axis" if placeable else "axis_exceeds_48",
               f"path_use:{use}"]
    if classification["abandoned"]:
        reasons.append("abandoned_village_variant")
    return {
        "placeable": placeable,
        "standalone_candidate": placeable and use in _STANDALONE and not classification["abandoned"],
        "selection_reasons": reasons,
        "allowed_rotations": [0, 90, 180, 270],
    }


def _worldgen_class(record):
    if not record["placeable"]:
        return None
    category, use = record["category"], record["subcategory"]
    name = record["template_id"].rsplit("/", 1)[-1]
    if category == "village":
        if use == "decoration":
            return "prop", "prop"
        if record["ground_level_y"] is not None:
            if record["standalone_candidate"]:
                return "core_building", "complete_building"
            if record["abandoned"] and use in {"house", "facility", "town_center", "farm", "animal_pen"}:
                return "abandoned_building", "complete_building"
    if category == "pillager_outpost" and name not in {"feature_plate", "base_plate"}:
        if name in {"watchtower", "watchtower_overgrown"}:
            return "special_landmark", "complete_building"
        return "special_landmark", "camp_component"
    if record["template_id"] == "minecraft:igloo/top":
        return "special_landmark", "complete_building"
    if category == "ruined_portal" or (category == "shipwreck" and use == "whole_ship"):
        return "special_landmark", "standalone_landmark"
    return None


def _placement_ground(record):
    if record["ground_level_y"] is not None:
        return record["ground_level_y"], record["ground_level_source"]
    for anchor in ("bottom", "entrance", "feature"):
        heights = {j["pos"][1] for j in record["jigsaws"] if j["name"] == f"minecraft:{anchor}"}
        if len(heights) == 1:
            return heights.pop(), f"{anchor}_jigsaw"
    if record["template_id"] == "minecraft:igloo/top":
        return 1, "floor_layer_heuristic"
    if record["category"] == "ruined_portal":
        return 1, "base_layer_heuristic"
    if record["subcategory"] == "whole_ship":
        return 0, "hull_keel_heuristic"
    raise ValueError(f"{record['template_id']}: 候选模板缺少唯一的对齐高度证据")


def _keywords(record, tier, kind):
    category = record["category"]
    tags = {tier, kind, category, record["subcategory"], "abandoned" if record["abandoned"] else "normal"}
    if record["style"]:
        tags.add(record["style"])
    # 只引入受控用途词。house 由 subcategory 提供，避免误标 armorer_house 等工坊。
    words = set(re.findall(r"[a-z]+", record["template_id"].rsplit("/", 1)[-1]))
    tags.update(words & (_FACILITIES | {"watchtower", "tent", "cage", "targets", "logs",
                                        "portal", "mast", "lamp", "small", "medium", "large"}))
    for plural, singular in (("butchers", "butcher"), ("masons", "mason"), ("shepherds", "shepherd")):
        if plural in tags:
            tags.remove(plural)
            tags.add(singular)
    if "big" in words:
        tags.add("large")
    if "weaponsmith" in words or {"weapon", "smith"} <= words:
        tags.update(("weaponsmith", "smith"))
    if {"tool", "smith"} <= words:
        tags.update(("tool_smith", "smith"))
    if category == "pillager_outpost":
        tags.add("outpost")
    if {"giant", "portal"} <= words:
        tags.add("giant_portal")
    return sorted(tags)


def _malformed_final_state(state):
    if not state or not state.strip():
        return True
    depth = 0
    for char in state:
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def worldgen_templates(records):
    """从全库记录派生静态候选索引，共用原始 NBT 路径。"""
    candidates = []
    for record in records:
        classification = _worldgen_class(record)
        if classification is None:
            continue
        tier, kind = classification
        ground_y, source = _placement_ground(record)
        blocks = {block for variant in record["palette_variants"] for block in variant["blocks"]}
        candidates.append({
            **record, "worldgen_tier": tier, "structure_kind": kind,
            "placement_ground_y": ground_y, "placement_ground_source": source,
            "placement_verified": False, "has_structure_block": "minecraft:structure_block" in blocks,
            "has_jigsaw": "minecraft:jigsaw" in blocks, "has_lava": "minecraft:lava" in blocks,
            "has_water": "minecraft:water" in blocks,
            "malformed_final_state_count": sum(_malformed_final_state(j["final_state"]) for j in record["jigsaws"]),
            "keywords": _keywords(record, tier, kind),
        })
    return sorted(candidates, key=lambda record: record["template_id"])
