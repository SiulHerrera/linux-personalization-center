from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lpc.core.config import DEFAULTS, Config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "config.json"
        self.config = Config(self.path)

    def tearDown(self):
        self._tmp.cleanup()

    def test_defaults(self):
        self.assertEqual(self.config.get("language"), "system")
        self.assertEqual(self.config.get("slideshow.interval_seconds"), 300)
        self.assertEqual(self.config.get("missing.key", "fallback"), "fallback")

    def test_set_get_and_reload(self):
        self.config.set("appearance.accent_color", "#ff0000")
        self.config.set("slideshow.interval_seconds", 60)
        reloaded = Config(self.path)
        self.assertEqual(reloaded.get("appearance.accent_color"), "#ff0000")
        self.assertEqual(reloaded.get("slideshow.interval_seconds"), 60)

    def test_update_nested(self):
        self.config.update({"ui.last_page": "wallpaper", "ui.show_advanced": True})
        self.assertEqual(self.config.get("ui.last_page"), "wallpaper")
        self.assertTrue(self.config.get("ui.show_advanced"))

    def test_corrupt_file_falls_back_to_defaults(self):
        self.path.write_text("{not json", encoding="utf-8")
        broken = Config(self.path)
        self.assertEqual(broken.get("language"), DEFAULTS["language"])

    def test_unknown_keys_are_kept(self):
        self.path.write_text(json.dumps({"language": "en", "extra": {"x": 1}}), encoding="utf-8")
        loaded = Config(self.path)
        self.assertEqual(loaded.get("language"), "en")
        self.assertEqual(loaded.get("extra.x"), 1)

    def test_reset(self):
        self.config.set("language", "en")
        self.config.reset()
        self.assertEqual(self.config.get("language"), "system")


if __name__ == "__main__":
    unittest.main()
