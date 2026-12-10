"""在模板局部坐标中关联门扇、街道连接点和侧边界。"""

from collections import deque

AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}
VOID = "minecraft:structure_void"
_DIR = {"east": (1, 0), "south": (0, 1), "west": (-1, 0), "north": (0, -1)}
_OPPOSITE = {"east": "west", "south": "north", "west": "east", "north": "south"}


def _side_space(pos, size, cells):
    """在固定脚部高度检查两格高的空气是否四连通至侧边界。"""
    x, y, z = pos
    sx, sy, sz = size

    def space(x, z):
        if not (0 <= x < sx and 0 <= z < sz):
            return "outside"
        column = [cells.get((x, h, z)) for h in (y, y + 1) if h < sy]
        if any(name is not None and name != VOID and name not in AIR for name in column):
            return "blocked"
        return "air" if all(name in AIR for name in column) else "unknown"

    initial = space(x, z)
    if initial != "air":
        return initial
    queue = deque([(x, z)])
    seen = {(x, z)}
    uncertain = False
    while queue:
        x, z = queue.popleft()
        for dx, dz in _DIR.values():
            neighbor = x + dx, z + dz
            if neighbor in seen:
                continue
            seen.add(neighbor)
            state = space(*neighbor)
            if state == "outside":
                return state
            if state == "air":
                queue.append(neighbor)
            if state == "unknown":
                uncertain = True
    return "unknown" if uncertain else "enclosed"


def _door_groups(doors):
    by_pos = {tuple(d["pos"]): d for d in doors}
    lower = {pos: d for pos, d in by_pos.items() if d["half"] == "lower"}
    intact = set()
    for (x, y, z), door in lower.items():
        upper = by_pos.get((x, y + 1, z))
        if (upper and upper["half"] == "upper" and door["facing"] in _DIR
                and door["hinge"] in ("left", "right") and door["open"] is not None
                and all(upper[k] == door[k] for k in ("block", "facing", "hinge", "open"))):
            intact.add((x, y, z))
    used = set()
    for pos, door in lower.items():
        if pos in used:
            continue
        group = [pos]
        if pos in intact:
            x, y, z = pos
            dx, dz = _DIR[door["facing"]]
            sign = 1 if door["hinge"] == "left" else -1
            neighbor = x - sign * dz, y, z + sign * dx
            if neighbor in intact:
                other = lower[neighbor]
                if (other["block"] == door["block"] and other["facing"] == door["facing"]
                        and other["hinge"] != door["hinge"]):
                    group.append(neighbor)
                    used.add(neighbor)
        yield sorted(group), door["facing"], pos in intact


def _door_entry(group, facing, intact, size, cells):
    sides = {}
    if facing in _DIR:
        for direction in (facing, _OPPOSITE[facing]):
            dx, dz = _DIR[direction]
            sides[direction] = [_side_space((x + dx, y, z + dz), size, cells)
                                for x, y, z in group]
    role, outward = "unknown", None
    if not intact:
        role = "damaged"
    elif sides and all(set(values) == {"enclosed"} for values in sides.values()):
        role = "interior"
    else:
        for direction, values in sides.items():
            if "outside" in values and set(sides[_OPPOSITE[direction]]) == {"enclosed"}:
                role, outward = "exterior_candidate", direction
    return {"pos": list(group[0]), "door_positions": [list(p) for p in group],
            "role": role, "door_facing": facing, "outdoor_facing": outward,
            "side_connectivity": sides, "connector_positions": []}


def _connector_score(entry, anchor, direction, cells):
    """沿门的法向匹配附近街道连接点，中间必须有明确净空。"""
    if entry["role"] == "damaged" or entry["door_facing"] not in (direction, _OPPOSITE[direction]):
        return None
    ax, ay, az = anchor
    dx, dz = _DIR[direction]
    scores = []
    for x, y, z in entry["door_positions"]:
        forward = (ax - x) * dx + (az - z) * dz
        lateral = abs((ax - x) * dz - (az - z) * dx)
        # 某些沙漠村屋将拼图块嵌在门框旁，两者外侧均朝向同一面。
        if forward == 0 and lateral == 1 and ay == y and "outside" in entry["side_connectivity"][direction]:
            scores.append((1, 1, 0))
            continue
        if not (1 <= forward <= 3 and lateral <= 1 and abs(ay - y) <= 1):
            continue
        # 同列或末端横移一格；实际连接点本身可为台阶、栅栏门或留空。
        approach = [(x + i * dx, z + i * dz) for i in range(1, forward + 1)]
        if all(cells.get((px, h, pz)) in AIR for px, pz in approach
               if (px, pz) != (ax, az) for h in (y, y + 1)):
            scores.append((forward + lateral, lateral, abs(ay - y)))
    return min(scores, default=None)


def _anchors(jigsaws, use_street_links):
    for j in jigsaws:
        direction = (j["orientation"] or "").split("_")[0]
        if (use_street_links and direction in _DIR
                and (j["name"] in {"minecraft:building_entrance", "minecraft:buidling_entrance"}
                     or "streets" in (j["pool"] or "").split(":", 1)[-1].split("/"))):
            yield j, direction


def _ground_surface(name):
    if not name:
        return False
    return (name in {"minecraft:cobblestone", "minecraft:stone", "minecraft:dirt",
                     "minecraft:grass_block", "minecraft:grass_path", "minecraft:dirt_path",
                     "minecraft:sandstone", "minecraft:smooth_sandstone", "minecraft:sand",
                     "minecraft:snow_block", "minecraft:packed_ice", "minecraft:blue_ice"}
            or name.endswith(("_stairs", "_log", "_planks", "_slab", "_wood")))


def infer_navigation(size, cells, doors, jigsaws, use_street_links):
    entries = [_door_entry(group, facing, intact, size, cells)
               for group, facing, intact in _door_groups(doors)]
    door_entries = entries.copy()
    evidence = []
    directions = {}
    for anchor, direction in _anchors(jigsaws, use_street_links):
        pos = anchor["pos"]
        scored = []
        for i, entry in enumerate(door_entries):
            score = _connector_score(entry, pos, direction, cells)
            if score is not None:
                scored.append((score, i))
        scored.sort()
        if scored and (len(scored) == 1 or scored[0][0] != scored[1][0]):
            i = scored[0][1]
            match = door_entries[i]
            directions.setdefault(i, set()).add(direction)
            match["role"] = "street_entrance"
            match["connector_positions"].append(pos)
        else:
            entries.append({"pos": pos, "door_positions": [], "role": "street_connection",
                            "door_facing": None, "outdoor_facing": direction,
                            "side_connectivity": {}, "connector_positions": [pos]})
        evidence.append({"pos": pos, "feet_y": pos[1], "basis": "street_connector"})
    for i, choices in directions.items():
        entries[i]["outdoor_facing"] = next(iter(choices)) if len(choices) == 1 else None

    ground, source = None, None
    if evidence:
        levels = {item["feet_y"] for item in evidence}
        if len(levels) == 1:
            ground, source = levels.pop(), "street_connector"
    else:
        candidates = [e for e in entries if e["role"] == "exterior_candidate"]
        heights = {e["pos"][1] for e in candidates}
        if len(heights) == 1 and min(heights) <= 1:
            for e in candidates:
                x, y, z = e["pos"]
                if y == 0 or _ground_surface(cells.get((x, y - 1, z))):
                    ground, source = y, "low_exterior_door"
                    evidence.append({"pos": e["pos"], "feet_y": y, "basis": "door_threshold"})
    if ground is not None:
        for e in door_entries:
            if e["pos"][1] >= ground + 3 and e["role"] in ("unknown", "exterior_candidate", "interior"):
                e["role"] = "upper_level"
    status = "unknown"
    if any(e["connector_positions"] for e in entries):
        status = "street_connected"
    elif any(e["role"] == "exterior_candidate" for e in entries):
        status = "exterior_candidate"
    return {"doors": doors, "jigsaws": jigsaws, "entrances": entries, "entrance_status": status,
            "ground_level_y": ground, "ground_level_source": source,
            "ground_level_evidence": evidence}
