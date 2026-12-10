"""读取 Minecraft 原生结构 NBT，按调色板分别统计材料。"""

import gzip
from collections import Counter
from io import BytesIO
from math import prod
from numbers import Integral
from typing import BinaryIO
from zlib import error as ZlibError

import nbtlib

from .entrances import AIR, infer_navigation


class _NBTBuffer(BytesIO):
    # nbtlib 会把读不满的数值解释为 0，包括表示 Compound 结束的标签。
    def read(self, size: int | None = -1) -> bytes:
        if size is None or size < 0:
            return super().read()
        data = super().read(size)
        if len(data) != size:
            raise ValueError(f"NBT 数据长度无效或不完整，字节位置 {self.tell()}")
        return data


def _read_root(stream: BinaryIO) -> nbtlib.File:
    try:
        raw = gzip.decompress(stream.read())
        payload = _NBTBuffer(raw)
        root = nbtlib.File.parse(payload)
        if payload.tell() != len(raw):
            raise ValueError("NBT 根标签之后存在多余字节")
        return root
    except (ValueError, OSError, EOFError, KeyError, TypeError, ZlibError, RecursionError) as exc:
        raise ValueError(f"无法解码 gzip/NBT: {exc}") from exc


def _integer(value) -> bool:
    return isinstance(value, Integral) and not isinstance(value, bool)


def _xyz(value, field: str) -> tuple[int, int, int]:
    if (not isinstance(value, (nbtlib.List, nbtlib.IntArray)) or len(value) != 3
            or not all(_integer(axis) for axis in value)):
        raise ValueError(f"{field}: 需要三个整数 [x, y, z]")
    x, y, z = value
    return int(x), int(y), int(z)


def _size(root: nbtlib.File) -> tuple[int, int, int]:
    size = _xyz(root.get("size"), "size")
    if min(size) <= 0:
        raise ValueError("size: 每个维度都必须为正整数")
    return size


def read_size(stream: BinaryIO) -> tuple[int, int, int]:
    return _size(_read_root(stream))


def _palette_states(value, field: str) -> list:
    if not isinstance(value, nbtlib.List):
        raise ValueError(f"{field}: 需要调色板列表")
    for index, tag in enumerate(value):
        if not isinstance(tag, nbtlib.Compound):
            raise ValueError(f"{field}[{index}]: 需要方块状态 Compound")
        name = tag.get("Name")
        if not isinstance(name, nbtlib.String) or not name:
            raise ValueError(f"{field}[{index}].Name: 需要非空的方块 ID 字符串")
        props = tag.get("Properties")
        if props is not None and not isinstance(props, nbtlib.Compound):
            raise ValueError(f"{field}[{index}].Properties: 需要 Compound")
    return value


def _palettes(root: nbtlib.File) -> list:
    if ("palette" in root) == ("palettes" in root):
        raise ValueError("palette/palettes: 必须且只能提供其中一个字段")
    if "palette" in root:
        return [_palette_states(root["palette"], "palette")]
    variants = root["palettes"]
    if not isinstance(variants, nbtlib.List) or not variants:
        raise ValueError("palettes: 需要非空的调色板列表")
    return [_palette_states(value, f"palettes[{i}]") for i, value in enumerate(variants)]


def _final_grid(root, size, palettes) -> dict:
    blocks = root.get("blocks")
    if not isinstance(blocks, nbtlib.List):
        raise ValueError("blocks: 需要方块列表")
    shortest = min(range(len(palettes)), key=lambda i: len(palettes[i]))
    limit = len(palettes[shortest])
    grid = {}
    for i, block in enumerate(blocks):
        if not isinstance(block, nbtlib.Compound):
            raise ValueError(f"blocks[{i}]: 需要方块 Compound")
        pos = _xyz(block.get("pos"), f"blocks[{i}].pos")
        if any(axis < 0 or axis >= bound for axis, bound in zip(pos, size)):
            raise ValueError(f"blocks[{i}].pos: 坐标 {pos} 超出尺寸 {size}")
        state = block.get("state")
        if not _integer(state) or not 0 <= state < limit:
            raise ValueError(f"blocks[{i}].state: 期望整数索引，得到 {state!r}，"
                             f"调色板 {shortest} 含 {limit} 个状态")
        grid[pos] = i
    return grid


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
    root = _read_root(stream)
    size = _size(root)
    palettes = _palettes(root)
    grid = _final_grid(root, size, palettes)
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
