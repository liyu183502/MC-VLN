"""统计结构模板的材料、实体与入口。"""

from collections import Counter
from math import prod
from typing import BinaryIO

import nbtlib

from mc_common.blocks import AIR
from mc_common.nbt import final_grid, read_root, structure_palettes, structure_size
from .entrances import infer_navigation


def _material_stats(names, states, implicit_void: int) -> dict:
    counts = Counter()
    for state, count in states.items():
        counts[names[state]] += count
    return {
        "block_count": sum(count for name, count in counts.items() if name not in AIR),
        "blocks": dict(sorted(counts.items())),
        "void_count": implicit_void + counts["minecraft:structure_void"],
    }


def _strings(tag, keys, field):
    result = {}
    for key in keys:
        value = tag.get(key)
        if value is not None and not isinstance(value, nbtlib.String):
            raise ValueError(f"{field}.{key}: 需要字符串")
        result[key] = str(value) if value is not None else None
    return result


def _navigation(size, grid, blocks, palette, names, palette_field, use_street_links):
    doors, jigsaws = [], []
    if not any(n.endswith("_door") or n == "minecraft:jigsaw" for n in names):
        return infer_navigation(size, {}, doors, jigsaws, use_street_links)
    cells = {}
    for pos, i in grid.items():
        block = blocks[i]
        state = int(block["state"])
        name = names[state]
        cells[pos] = name
        props = palette[state].get("Properties", {})
        field = f"{palette_field}[{state}].Properties"
        if name.endswith("_door"):
            door = _strings(props, ("half", "facing", "hinge", "open"), field)
            if door["open"] not in ("true", "false", None):
                raise ValueError(f"{field}.open: 需要 true 或 false")
            if door["open"] is not None:
                door["open"] = door["open"] == "true"
            doors.append({"pos": list(pos), "block": name, **door})
        elif name == "minecraft:jigsaw":
            tag = block.get("nbt", {})
            if "nbt" in block and not isinstance(tag, nbtlib.Compound):
                raise ValueError(f"blocks[{i}].nbt: 需要 Compound")
            link = _strings(tag, ("name", "pool", "target", "final_state"), f"blocks[{i}].nbt")
            jigsaws.append({"pos": list(pos), **_strings(props, ("orientation",), field), **link})
            cells[pos] = (link["final_state"] or "").split("[")[0] or None
    return infer_navigation(size, cells, doors, jigsaws, use_street_links)


def read_structure_stats(stream: BinaryIO, *, use_street_links: bool = True) -> dict:
    root = read_root(stream)
    size = structure_size(root)
    palettes = structure_palettes(root)
    grid = final_grid(root, size, palettes)
    blocks = root["blocks"]
    states = Counter(int(blocks[i]["state"]) for i in grid.values())
    entities = root.get("entities")
    if entities is not None and not isinstance(entities, nbtlib.List):
        raise ValueError("entities: 需要实体列表")
    volume = prod(size)
    recorded = len(grid)
    variants = []
    for i, palette in enumerate(palettes):
        names = [str(tag["Name"]) for tag in palette]
        materials = _material_stats(names, states, volume - recorded)
        field = "palette" if "palette" in root else f"palettes[{i}]"
        navigation = _navigation(size, grid, blocks, palette, names, field, use_street_links)
        if i == 0:
            base_materials = materials
            base_navigation = navigation
        variants.append({"palette_index": i, **materials,
                         "navigation_override": navigation if navigation != base_navigation else None})
    stats = {
        "size": list(size),
        "volume": volume,
        "recorded_block_count": recorded,
        "overwritten_block_count": len(blocks) - recorded,
        **base_materials,
        **base_navigation,
        "entity_count": len(entities) if entities is not None else 0,
        "palette_count": len(palettes),
        "palette_variants": variants,
    }
    return stats
