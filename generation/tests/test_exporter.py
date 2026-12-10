import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import PROJECT_ROOT
from src.exporter import build, filter_library, verify
from test_structures import encode, fixture


class ExportTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.jar = root / "input.jar"
        self.out = root / "out"
        self.payload = gzip.compress(encode(fixture()), mtime=0)
        self.make_jar(["b", "a"])

    def make_jar(self, names, version=None, data=None):
        with ZipFile(self.jar, "w") as jar:
            for name in names:
                jar.writestr(f"data/example/structures/{name}.nbt",
                             self.payload if data is None else data)
            if version is not None:
                jar.writestr("version.json", json.dumps(version))

    def cli(self, *arguments):
        return subprocess.run([sys.executable, str(PROJECT_ROOT / "main.py"), *arguments],
                              capture_output=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def snapshot(self):
        return {p.relative_to(self.out): p.read_bytes() for p in self.out.rglob("*") if p.is_file()}

    def test_cli_build_is_idempotent_and_verify_runs_without_jar(self):
        self.assertEqual(self.cli("--jar", self.jar).returncode, 0)
        result = self.cli("build", "--jar", self.jar, "--output", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        before = self.snapshot()
        metadata = build(self.jar, self.out)
        self.assertEqual(before, self.snapshot())
        self.assertIsNone(metadata["minecraft_version"])
        self.assertEqual(metadata["jar_sha256"], hashlib.sha256(self.jar.read_bytes()).hexdigest())
        self.assertEqual(metadata["category_counts"], {"unknown": 2})
        records = json.loads((self.out / "templates.json").read_bytes())
        self.assertEqual([r["template_id"] for r in records], ["example:a", "example:b"])
        self.jar.unlink()
        self.assertEqual(verify(self.out), metadata)
        nbt = self.out / records[0]["structure_path"]
        self.assertEqual(nbt.read_bytes(), self.payload)
        # 合法 gzip、同尺寸和同内容，仅改变头中的时间字节。
        nbt.write_bytes(self.payload[:4] + bytes([1]) + self.payload[5:])
        result = self.cli("verify", "--output", self.out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("example:a", result.stderr)
        nbt.unlink()
        with self.assertRaisesRegex(ValueError, "example:a"):
            verify(self.out)

    def test_index_and_statistics_must_match_disk(self):
        build(self.jar, self.out)
        index = self.out / "templates.json"
        original = index.read_bytes()
        rows = json.loads(original)
        for modified, message in [(rows[::-1], "example:a"), ([rows[0], rows[0]], "example:a"),
                                  ([dict(rows[0], size=[1, 1, 1]), rows[1]], "example:a.*size"),
                                  ([dict(rows[0], structure_path="../x"), rows[1]], "structure_path")]:
            index.write_text(json.dumps(modified))
            with self.assertRaisesRegex(ValueError, message):
                verify(self.out)
        index.write_bytes(original)
        extra = self.out / "structures/stale.nbt"
        extra.write_bytes(self.payload)
        with self.assertRaisesRegex(ValueError, "stale.nbt"):
            verify(self.out)
        extra.unlink()
        meta = self.out / "metadata.json"
        original = json.loads(meta.read_bytes())
        for field in ["template_count", "standalone_candidate_count", "category_counts", "subcategory_counts",
                      "worldgen_template_count", "worldgen_tier_counts", "structure_kind_counts"]:
            meta.write_text(json.dumps(dict(original, **{field: 3})))
            with self.assertRaisesRegex(ValueError, field):
                verify(self.out)

    def test_verify_parses_nbt_even_when_digest_matches(self):
        metadata = build(self.jar, self.out)
        damaged = self.payload[:-1]
        (self.out / "structures/example/a.nbt").write_bytes(damaged)
        metadata["structure_sha256"]["example:a"] = hashlib.sha256(damaged).hexdigest()
        (self.out / "metadata.json").write_text(json.dumps(metadata))
        with self.assertRaisesRegex(ValueError, "example/structures/a.nbt"):
            verify(self.out)

    def test_filter_rebuilds_legacy_library_without_jar_and_rejects_bad_originals(self):
        with ZipFile(self.jar, "a") as jar:
            jar.writestr("data/minecraft/structures/igloo/top.nbt", self.payload)
        metadata = build(self.jar, self.out)
        before = self.snapshot()
        build(self.jar, self.out)
        self.assertEqual(before, self.snapshot())
        self.jar.unlink()
        index = self.out / "worldgen_templates.json"
        row, = json.loads(index.read_bytes())
        self.assertEqual(metadata["worldgen_template_count"], 1)
        for modified in (dict(row, placement_verified=0), dict(row, placement_ground_y=True),
                         dict(row, extra=0), dict(row, keywords=[])):
            index.write_text(json.dumps([modified]))
            with self.assertRaisesRegex(ValueError, "worldgen_templates.json"):
                verify(self.out)
        index.unlink()
        legacy = {k: v for k, v in metadata.items() if k not in
                  {"worldgen_template_count", "worldgen_tier_counts", "structure_kind_counts"}}
        (self.out / "metadata.json").write_text(json.dumps(legacy))
        result = self.cli("filter", "--output", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(verify(self.out), metadata)
        (self.out / row["structure_path"]).write_bytes(b"corrupt")
        damaged = self.snapshot()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            filter_library(self.out)
        self.assertEqual(damaged, self.snapshot())

    def test_invalid_input_and_publish_failure_preserve_previous_library(self):
        with ZipFile(self.jar, "a") as jar:
            jar.writestr("data/minecraft/structures/igloo/top.nbt", self.payload)
        build(self.jar, self.out)
        before = self.snapshot()
        self.make_jar(["broken"], data=b"bad")
        with self.assertRaisesRegex(ValueError, "broken.nbt"):
            build(self.jar, self.out)
        self.assertEqual(before, self.snapshot())
        self.make_jar(["a", "c"], {"name": "synthetic"}, gzip.compress(encode(fixture()), mtime=1))
        replace = os.replace

        def fail_last_replace(source, target):
            if target == self.out / "metadata.json":
                raise PermissionError("locked metadata")
            replace(source, target)

        with patch("src.exporter.os.replace", side_effect=fail_last_replace):
            with self.assertRaisesRegex(PermissionError, "locked metadata"):
                build(self.jar, self.out)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.out / ".mc-template-build").exists())
        self.assertEqual(verify(self.out)["worldgen_template_count"], 1)
        marker = self.out / "structures/keep.txt"
        marker.write_bytes(b"keep")
        self.assertEqual(build(self.jar, self.out)["minecraft_version"], "synthetic")
        self.assertFalse((self.out / "structures/example/b.nbt").exists())
        self.assertEqual(marker.read_bytes(), b"keep")
        self.assertEqual(verify(self.out)["template_count"], 2)
