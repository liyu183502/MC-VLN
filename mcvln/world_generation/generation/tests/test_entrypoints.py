import subprocess
import sys
import unittest
from pathlib import Path


class EntrypointTests(unittest.TestCase):
    def test_commands_work_with_other_package_unavailable(self):
        repo = Path(__file__).resolve().parents[2]
        cases = [
            ("mc_template", "generation", "{build,verify,filter}"),
            ("generation", "mc_template", "{generate,verify-map}"),
        ]
        for package, other, commands in cases:
            with self.subTest(package=package):
                script = (
                    f"import runpy, sys\nsys.modules[{other!r}] = None\n"
                    f"runpy.run_module({package!r}, run_name='__main__', alter_sys=True)"
                )
                result = subprocess.run([sys.executable, "-c", script, "--help"], cwd=repo,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(commands, result.stdout)
