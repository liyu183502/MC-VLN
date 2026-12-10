import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from . import RouteConfig, generate_routes


class MapIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.map_data = dict(world_id=self.directory.name, origin=[-4, 13, -8],
                             width=5, length=3, grid=[[1] * 5 for _ in range(3)])
        self.map_path = self.directory / "walkable_map.json"
        self.map_path.write_text(json.dumps(self.map_data))
        nodes = [dict(node_id=str(i), world_pos=[-4 + i * 2, 13, -7]) for i in range(3)]
        segments = []
        for i in range(2):
            a, b = nodes[i]["world_pos"], nodes[i + 1]["world_pos"]
            segments.append(dict(segment_id=str(i), from_node=str(i), to_node=str(i + 1),
                                 width=2, centerline=[a, b],
                                 bbox_xz={"min": [a[0], -7], "max": [b[0], -6]}))
        manifest = dict(world=dict(feet_y=13, bounds=dict(min=[-4, 0, -8], size=[5, 32, 3])),
                        road_network=dict(nodes=nodes, segments=segments))
        (self.directory / "manifest.json").write_text(json.dumps(manifest))
        self.config = RouteConfig.from_map_dir(self.directory, num_routes=1, min_steps=4, seed=42)

    def test_json_outputs_and_legacy_npy(self):
        result = generate_routes(self.config)
        routes = json.loads(result.routes_path.read_bytes())["routes"]
        self.assertEqual(json.loads(result.report_path.read_bytes())["generated_routes"], 1)
        self.assertEqual(routes[0]["num_steps"], 4)
        self.assertEqual(routes[0]["path_world"], [[x - 4, 13, z - 8] for x, z in routes[0]["path_grid"]])
        self.config.map_path = self.directory / "walkable_map.npy"
        np.save(self.config.map_path, self.map_data["grid"])
        self.assertEqual(generate_routes(self.config).routes, routes)

    def test_mismatched_metadata(self):
        for key, value in (("origin", [0, 13, 0]), ("world_id", "other"), ("width", 4)):
            with self.subTest(key=key):
                self.map_path.write_text(json.dumps({**self.map_data, key: value}))
                with self.assertRaises(ValueError):
                    generate_routes(self.config)

    def test_path_cannot_detour_outside_segment_bounds(self):
        self.map_data["grid"][1][1] = self.map_data["grid"][2][1] = 0
        self.map_path.write_text(json.dumps(self.map_data))
        self.assertEqual(generate_routes(self.config).routes, [])
