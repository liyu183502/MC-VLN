import gzip
from pathlib import Path
import sys
import unittest
from collections import Counter
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

import nbtlib as nbt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.extractor import iter_structure_entries, read_template
from src import nbt_reader
from src.config import DEFAULT_JAR
from src.classifier import classify_path, selection, worldgen_templates
from src.entrances import infer_navigation


ENTRY = "data/example/structure/test.nbt"


def xyz(x, y, z):
    return nbt.List[nbt.Int]([x, y, z])


def palette(name):
    return nbt.List[nbt.Compound]([nbt.Compound({"Name": nbt.String(name)})])


def fixture():
    block = nbt.Compound({"pos": xyz(0, 0, 0), "state": nbt.Int(0)})
    return nbt.File({
        "size": xyz(2, 1, 1),
        "blocks": nbt.List[nbt.Compound]([block]),
        "palettes": nbt.List([palette("minecraft:air"), palette("minecraft:structure_void")]),
    })


def encode(root):
    payload = BytesIO()
    root.write(payload)
    return payload.getvalue()


def read_data(data):
    with ZipFile(BytesIO(), "w") as jar:
        jar.writestr(ENTRY, data)
        return read_template(jar, next(iter_structure_entries(jar)))[0]


class StructureTests(unittest.TestCase):
    def test_connector_height_spelling_and_upper_threshold(self):
        anchor = {"pos": [0, 2, 0], "orientation": "west_up", "pool": None,
                  "name": "minecraft:buidling_entrance", "final_state": "minecraft:stone_slab"}
        doors = [{"pos": [x, y + offset, 0], "half": half, "facing": "south",
                  "hinge": "left", "open": False, "block": "minecraft:oak_door"}
                 for x, y in [(1, 3), (2, 4), (3, 5)]
                 for offset, half in enumerate(("lower", "upper"))]
        result = infer_navigation([5, 8, 2], {}, doors, [anchor], True)
        self.assertEqual(result["ground_level_y"], 2)
        self.assertEqual(result["ground_level_evidence"], [
            {"pos": [0, 2, 0], "feet_y": 2, "basis": "street_connector"}])
        self.assertEqual([e["pos"][1] for e in result["entrances"] if e["role"] == "upper_level"], [5])
        conflict = dict(anchor, pos=[0, 1, 1])
        self.assertIsNone(infer_navigation([5, 8, 2], {}, [], [anchor, conflict], True)["ground_level_y"])

    def test_abandoned_requires_village_path_segment(self):
        for path, abandoned in [("village/plains/zombie/houses/test_house", True),
                                ("village/plains/houses/zombie_house", False),
                                ("bastion/zombie/test_house", False)]:
            classification = classify_path("minecraft:" + path)
            self.assertIs(classification["abandoned"], abandoned)
            result = selection(classification, [3, 3, 3])
            self.assertEqual("abandoned_village_variant" in result["selection_reasons"], abandoned)
            self.assertEqual(result["standalone_candidate"], classification["subcategory"] == "house" and not abandoned)

    def test_overwrite_replaces_state_and_block_entity_in_every_palette(self):
        root = fixture()
        root["palettes"][0].append(nbt.Compound({"Name": nbt.String("minecraft:jigsaw")}))
        root["palettes"][1].append(nbt.Compound({"Name": nbt.String("minecraft:stone")}))
        root["blocks"][0]["nbt"] = nbt.Compound({"name": nbt.String("stale")})
        root["blocks"].append(nbt.Compound({"pos": xyz(0, 0, 0), "state": nbt.Int(1)}))
        record = read_data(gzip.compress(encode(root)))
        self.assertEqual((record["recorded_block_count"], record["overwritten_block_count"]), (1, 1))
        self.assertEqual(record["blocks"], {"minecraft:jigsaw": 1})
        self.assertIsNone(record["jigsaws"][0]["name"])
        variant = record["palette_variants"][1]
        self.assertEqual(variant["blocks"], {"minecraft:stone": 1})
        self.assertEqual(variant["navigation_override"]["jigsaws"], [])
        self.assertEqual(variant["void_count"], 1)

    def test_binary_read_and_integer_contract(self):
        for args in ((), (None,), (-1,)):
            self.assertEqual(nbt_reader._NBTBuffer(b"abc").read(*args), b"abc")
        with self.assertRaises(ValueError):
            nbt_reader._NBTBuffer(b"a").read(2)
        self.assertFalse(nbt_reader._integer(True))

    def test_sparse_variants_and_absent_entities(self):
        record = read_data(gzip.compress(encode(fixture())))
        self.assertEqual(record["template_id"], "example:test")
        self.assertEqual(record["structure_path"], "structures/example/test.nbt")
        self.assertEqual(record["entity_count"], 0)
        self.assertEqual(record["recorded_block_count"], 1)
        self.assertEqual(record["void_count"], 1)
        self.assertEqual(record["block_count"], 0)
        self.assertEqual(record["palette_variants"], [{
            "palette_index": 0, "void_count": 1, "block_count": 0,
            "blocks": {"minecraft:air": 1}, "navigation_override": None,
        }, {
            "palette_index": 1, "void_count": 2, "block_count": 1,
            "blocks": {"minecraft:structure_void": 1}, "navigation_override": None,
        }])

    def test_field_errors_include_source_and_field(self):
        changes = [
            ("size", lambda r: r.pop("size")),
            ("size", lambda r: r.update(size=xyz(1, 0, 1))),
            ("blocks", lambda r: r.pop("blocks")),
            ("blocks[0].pos", lambda r: r["blocks"][0].update(pos=xyz(2, 0, 0))),
            ("blocks[0].pos", lambda r: r["blocks"][0].pop("pos")),
            ("blocks[0].state", lambda r: r["blocks"][0].pop("state")),
            ("blocks[0].state", lambda r: r["palettes"][1].clear()),
            ("palettes[1][0].Name", lambda r: r["palettes"][1][0].pop("Name")),
            ("entities", lambda r: r.update(entities=nbt.Int(0))),
        ]
        for field, change in changes:
            with self.subTest(field=field):
                root = fixture()
                change(root)
                with self.assertRaises(ValueError) as error:
                    read_data(gzip.compress(encode(root)))
                self.assertIn(ENTRY, str(error.exception))
                self.assertIn(field, str(error.exception))

    def test_duplicate_id_across_layouts(self):
        legacy = ENTRY.replace("/structure/", "/structures/")
        with ZipFile(BytesIO(), "w") as jar:
            for name in (legacy, ENTRY):
                jar.writestr(name, b"")
            with self.assertRaises(ValueError) as error:
                list(iter_structure_entries(jar))
            for expected in (legacy, ENTRY, "example:test"):
                self.assertIn(expected, str(error.exception))

    def test_truncation_in_gzip_or_nbt(self):
        raw = encode(fixture())
        for data in (gzip.compress(raw)[:-1], gzip.compress(raw[:-1])):
            with self.assertRaises(ValueError) as error:
                read_data(data)
            self.assertIn(ENTRY, str(error.exception))


@unittest.skipUnless(DEFAULT_JAR.is_file(), "需要项目使用的 Minecraft 1.16.5 引擎 JAR")
class VanillaStructureTests(unittest.TestCase):
    def test_complete_library_and_navigation(self):
        by_id = {}
        with ZipFile(DEFAULT_JAR) as jar, patch.object(
                nbt_reader, "_read_root", wraps=nbt_reader._read_root) as parse:
            for entry in iter_structure_entries(jar):
                record, _ = read_template(jar, entry)
                by_id[record["template_id"]] = record
            self.assertEqual(parse.call_count, 866)
        self.assertEqual(len(by_id), 866)
        self.assertEqual(sum(r["category"] == "village" for r in by_id.values()), 482)
        self.assertEqual(len({frozenset(r) for r in by_id.values()}), 1)
        for r in by_id.values():
            variants = r["palette_variants"]
            self.assertEqual(r["palette_count"], len(variants))
            for key in ("blocks", "block_count", "void_count"):
                self.assertEqual(r[key], variants[0][key])
            for i, v in enumerate(variants):
                self.assertEqual(i, v["palette_index"])
                self.assertEqual(sum(v["blocks"].values()), r["recorded_block_count"])
                missing = r["volume"] - r["recorded_block_count"]
                self.assertGreaterEqual(missing, 0)
                self.assertEqual(v["void_count"], missing + v["blocks"].get("minecraft:structure_void", 0))
        prefix = "minecraft:village/plains/"
        town = by_id[prefix + "zombie/town_centers/plains_meeting_point_2"]
        self.assertEqual((town["recorded_block_count"], town["overwritten_block_count"], town["void_count"]),
                         (600, 2, 0))
        self.assertEqual(sum(r["overwritten_block_count"] for r in by_id.values()), 2)
        self.assertTrue({(2, 0, 5), (2, 0, 9)} <= {tuple(j["pos"]) for j in town["jigsaws"]})
        houses = prefix + "houses/"
        house = by_id[houses + "plains_small_house_7"]
        self.assertEqual(house["size"], [7, 7, 8])
        self.assertTrue(house["standalone_candidate"])
        self.assertEqual(house["ground_level_y"], 0)
        door, = house["entrances"]
        self.assertEqual(door["door_positions"], [[1, 1, 3], [1, 1, 4]])
        self.assertEqual((door["role"], door["door_facing"], door["outdoor_facing"]),
                         ("street_entrance", "east", "west"))
        self.assertEqual(door["connector_positions"], [[0, 0, 4]])
        house1 = by_id[houses + "plains_small_house_1"]
        self.assertEqual(house1["ground_level_y"], 0)
        self.assertEqual(by_id[houses + "plains_small_house_8"]["ground_level_y"], 2)
        village_sites = [r for r in by_id.values() if r["category"] == "village"
                         and r["template_id"].split("/")[-2] in {"houses", "town_centers"}]
        self.assertEqual(len(village_sites), 253)
        for site in village_sites:
            evidence = site["ground_level_evidence"]
            self.assertEqual(site["ground_level_source"], "street_connector", site["template_id"])
            self.assertEqual({e["pos"][1] for e in evidence}, {site["ground_level_y"]})
            self.assertEqual({(e["basis"], e["feet_y"]) for e in evidence},
                             {("street_connector", site["ground_level_y"])})
        for r in by_id.values():
            self.assertIs(r["abandoned"], "/zombie/" in r["template_id"] and r["category"] == "village")
            if r["abandoned"]:
                self.assertFalse(r["standalone_candidate"])
                self.assertIn("abandoned_village_variant", r["selection_reasons"])
        village_houses = [r for r in by_id.values() if r["subcategory"] == "house"]
        self.assertEqual(len(village_houses), 102)
        self.assertEqual(sum(r["standalone_candidate"] for r in village_houses), 51)
        self.assertNotIn("upper_level", [e["role"] for e in by_id[houses + "plains_fisher_cottage_1"]["entrances"]])
        jigsaws = {tuple(j["pos"]): j for j in house1["jigsaws"]}
        self.assertTrue(jigsaws[(0, 0, 3)]["final_state"].startswith("minecraft:oak_stairs["))
        self.assertEqual(jigsaws[(3, 0, 3)]["final_state"], "minecraft:oak_planks")
        farm = by_id[houses + "plains_large_farm_1"]
        self.assertEqual(farm["subcategory"], "farm")
        self.assertEqual(farm["doors"], [])
        self.assertEqual(farm["entrances"][0]["role"], "street_connection")
        self.assertFalse(by_id["minecraft:bastion/blocks/air"]["standalone_candidate"])
        self.assertFalse(by_id[prefix + "streets/straight_01"]["standalone_candidate"])
        ship = by_id["minecraft:shipwreck/rightsideup_full"]
        self.assertEqual(ship["palette_count"], 8)
        self.assertEqual(ship["entrances"][0]["role"], "damaged")
        self.assertIsNone(ship["ground_level_y"])
        library = by_id[houses + "plains_library_1"]
        self.assertEqual([d["role"] for d in library["entrances"]],
                         ["street_entrance", "upper_level", "upper_level"])
        shop = by_id["minecraft:village/desert/houses/desert_butcher_shop_1"]
        self.assertIn("interior", [d["role"] for d in shop["entrances"]])
        savanna = by_id["minecraft:village/savanna/houses/savanna_medium_house_2"]
        self.assertTrue(any(d["open"] for d in savanna["doors"]))

        candidates = worldgen_templates(by_id.values())
        self.assertEqual(len(candidates), 296)
        self.assertEqual(Counter(r["worldgen_tier"] for r in candidates),
                         {"core_building": 167, "abandoned_building": 85, "special_landmark": 30, "prop": 14})
        self.assertEqual(Counter(r["structure_kind"] for r in candidates),
                         {"complete_building": 255, "camp_component": 6, "standalone_landmark": 21, "prop": 14})
        indexed = {r["template_id"]: r for r in candidates}
        for path, source in [("village/taiga/taiga_decoration_1", "bottom_jigsaw"),
                             ("pillager_outpost/watchtower", "entrance_jigsaw"),
                             ("igloo/top", "floor_layer_heuristic"),
                             ("ruined_portal/giant_portal_1", "base_layer_heuristic")]:
            row = indexed["minecraft:" + path]
            self.assertEqual((row["placement_ground_y"], row["placement_ground_source"]), (1, source))
        self.assertEqual(sum(r["has_structure_block"] for r in candidates), 8)
        self.assertEqual(sum(r["subcategory"] == "whole_ship" for r in candidates), 8)
        lamp = indexed["minecraft:village/savanna/savanna_lamp_post_01"]
        self.assertEqual(lamp["malformed_final_state_count"], 1)
        for r in candidates:
            self.assertIs(r["placement_verified"], False)
            self.assertEqual(r["keywords"], sorted(set(r["keywords"])))
            if r["subcategory"] == "whole_ship":
                self.assertIs(r["has_structure_block"], True)
            if r["subcategory"] == "facility":
                self.assertNotIn("house", r["keywords"])
