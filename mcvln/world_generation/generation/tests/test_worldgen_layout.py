import json
import random
import unittest
from itertools import combinations

from utils.config import DEFAULT_OUTPUT
from generation.geometry import overlaps
from generation.layout import layout
from generation.sampler import sample
from generation.spec import TOPOLOGIES, WorldSpec


@unittest.skipUnless((DEFAULT_OUTPUT / "worldgen_templates.json").exists(), "requires a template index")
class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = json.loads((DEFAULT_OUTPUT / "worldgen_templates.json").read_text(encoding="utf-8"))

    def draw(self, **opts):
        spec = WorldSpec(output_dir="unused", **opts)
        rng = random.Random(spec.seed)
        topology, _, picks = sample(spec, self.records, rng)
        return layout(spec, topology, picks, rng)

    def test_quota(self):
        quota = {"house": 5, "library": 1, "smith": 1, "watchtower": 1, "portal": 1}
        buildings, _, _ = self.draw(seed=12, building_count=1, quota=quota, theme="single_style")
        for key, count in quota.items():
            matched = [b for b in buildings if key in b["keywords"]]
            self.assertEqual(len(matched), count)
            if key == "house":
                self.assertTrue(all(b["subcategory"] == "house" for b in matched))
        buildings, _, _ = self.draw(seed=34, building_count=3, quota={"igloo": 3}, topology="crossroads")
        self.assertEqual(len({b["rotation"] for b in buildings if "igloo" in b["keywords"]}), 3)
        with self.assertRaisesRegex(ValueError, "missing-keyword"):
            self.draw(seed=1, quota={"missing-keyword": 1})

    def test_topologies(self):
        for seed in (17, 20261210):
            for topology in TOPOLOGIES:
                for count in (1, 8, 20, 35):
                    with self.subTest(seed=seed, topology=topology, count=count):
                        buildings, roads, _ = self.draw(seed=seed, topology=topology, building_count=count)
                        segments = {s["segment_id"]: s for s in roads["segments"]}
                        for a, b in combinations(buildings, 2):
                            gap = 2 if "prop" in (a["worldgen_tier"], b["worldgen_tier"]) else 4
                            self.assertFalse(overlaps(a["footprint_xz"], b["footprint_xz"], gap))
                        for b in buildings:
                            self.assertFalse(any(overlaps(b["footprint_xz"], s["bbox_xz"]) for s in segments.values()))
                            e = next(e for e in b["entrances"] if e["is_primary"])
                            junction, end = segments[e["connected_road_segment_id"]]["centerline"]
                            self.assertEqual(e["approach_world_pos"], end)
                            dx, dz = junction[0]-end[0], junction[2]-end[2]
                            facing = "east" if dx > 0 else "west" if dx < 0 else "south" if dz > 0 else "north"
                            self.assertEqual(facing, e["outdoor_facing"])

    def test_plaza_grid_perimeter_and_connectivity(self):
        for count in (1, 10, 11, 25, 26, 45, 46, 60):
            with self.subTest(count=count):
                buildings, roads, spawn = self.draw(seed=42, topology="plaza_grid", building_count=count)
                self.assertEqual(sum(b["worldgen_tier"] != "prop" for b in buildings), count)
                self.assertEqual(buildings[0]["subcategory"], "town_center")
                network = {tuple(n["world_pos"]): set() for n in roads["nodes"]}
                for s in roads["segments"]:
                    a, b = map(tuple, s["centerline"])
                    self.assertNotEqual(a, b)
                    self.assertNotIn(b, network[a])
                    network[a].add(b)
                    network[b].add(a)
                todo, seen = [tuple(spawn)], set()
                while todo:
                    pos = todo.pop()
                    if pos not in seen:
                        seen.add(pos)
                        todo.extend(network[pos] - seen)
                self.assertEqual(seen, set(network))
                r = max(x for x, _, _ in network)
                for b in buildings:
                    box = b["footprint_xz"]
                    self.assertTrue(min(box["min"]) > -r and max(box["max"]) < r)
                for axis in (0, 2):
                    for side in (-r, r):
                        on_side = sorted(p for p in network if p[axis] == side)
                        self.assertEqual(on_side[0][2-axis], -r)
                        self.assertEqual(on_side[-1][2-axis], r)
                        for a, b in zip(on_side, on_side[1:]):
                            self.assertIn(b, network[a])

    def test_plaza_grid_reproducible(self):
        self.assertEqual(self.draw(seed=42, building_count=60),
                         self.draw(seed=42, building_count=60, topology="plaza_grid"))
