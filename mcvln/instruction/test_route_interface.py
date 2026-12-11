import unittest

from .events import extract_events


class RouteInterfaceTest(unittest.TestCase):
    def test_partial_road_and_secondary_street_connection(self):
        manifest = {
            "road_network": {
                "nodes": [{"id": "a", "world_pos": [-4, 5, 0]}, {"id": "b", "world_pos": [8, 5, 0]}],
                "segments": [{"id": "road", "from_node": "a", "to_node": "b"}],
            },
            "buildings": [
                {"instance_id": "prop", "subcategory": "decoration", "primary_entrance_id": "first",
                 "entrances": [{"id": "first", "approach_world_pos": [8, 5, 0]},
                               {"id": "second", "role": "street_connection", "approach_world_pos": [4, 5, 0]}]},
                {"instance_id": "pen", "subcategory": "animal_pen",
                 "footprint_xz": {"min": [1, 2], "max": [3, 3]}},
            ],
        }
        route = {
            "path_world": [[x, 5, 0] for x in range(5)],
            "goal_anchor_id": "goal", "road_segment_ids": ["road"], "edge_distances": [4],
            "anchors": [{"anchor_id": "goal", "anchor_type": "building_approach", "source_id": "prop"}],
        }
        events = extract_events(route, manifest)
        self.assertEqual([e.type for e in events], ["FOLLOW", "PASS_BUILDING", "FOLLOW", "ARRIVE"])
        self.assertEqual(events[0].source_ids["road_segment_ids"], ["road"])
        self.assertEqual(events[1].slots["building_ref"], "the animal pen")
        self.assertEqual(events[-1].source_ids["entrance_id"], "second")
        self.assertEqual(events[-1].metadata["goal_kind"], "building")
        self.assertEqual(events[-1].slots["building_ref"], "the roadside decoration")
