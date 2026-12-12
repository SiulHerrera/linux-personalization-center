from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lpc-cli-")
        self.root = Path(self._tmp.name)
        self.env = os.environ.copy()
        self.env.update(
            {
                "PYTHONPATH": str(ROOT / "src"),
                "XDG_CONFIG_HOME": str(self.root / "config"),
                "XDG_STATE_HOME": str(self.root / "state"),
                "XDG_DATA_HOME": str(self.root / "data"),
                "XDG_CACHE_HOME": str(self.root / "cache"),
                "LPC_DRY_RUN": "1",
                "LPC_FORCE_DESKTOP": "generic",
                "LANG": "es_VE.UTF-8",
            }
        )
        for key in ("LPC_CONFIG_HOME", "LPC_STATE_HOME", "LPC_DATA_HOME", "LPC_CACHE_HOME"):
            self.env.pop(key, None)

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "lpc", *args],
            cwd=str(ROOT),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_help(self):
        result = self.run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Linux Personalization Center", result.stdout)

    def test_info_json(self):
        result = self.run_cli("info", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertIn("kernel", data)
        self.assertIn("distro", data)

    def test_capabilities_json_with_generic_adapter(self):
        result = self.run_cli("capabilities", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["app"], "lpc")
        self.assertIn("modules", data)
        self.assertIn("environment", data)

    def test_global_dry_run_after_subcommand(self):
        result = self.run_cli("capabilities", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unknown_setting(self):
        result = self.run_cli("get", "does.not.exist")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown setting", result.stderr)


if __name__ == "__main__":
    unittest.main()
