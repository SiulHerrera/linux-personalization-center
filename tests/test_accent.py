from __future__ import annotations

import unittest
from types import SimpleNamespace

from lpc.core import paths
from lpc.core.accent import (
    IMPORT_LINE,
    AccentManager,
    accent_css,
    foreground_for,
)
from lpc.core.backups import BackupManager
from lpc.core.config import Config
from lpc.core.errors import AssetError
from lpc.core.history import History
from tests.support import FakeAdapter, FakeXfconf, isolated_home


class AccentTests(unittest.TestCase):
    def setUp(self):
        self._context = isolated_home()
        self.root = self._context.__enter__()
        paths.ensure_dirs()
        client = FakeXfconf()
        adapter = FakeAdapter(client)
        config = Config()
        self.service = SimpleNamespace(
            adapter=adapter,
            config=config,
            backups=BackupManager(client, root=paths.backups_dir(), retention=5),
            history=History(),
        )
        self.manager = AccentManager(self.service)
        self.gtk_css = paths.xdg_config_home() / "gtk-3.0" / "gtk.css"
        self.gtk_css.parent.mkdir(parents=True, exist_ok=True)
        self.gtk_css.write_text("/* my custom css */\n.foo { color: red; }\n", encoding="utf-8")

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def test_apply_and_remove_restore_user_css(self):
        self.manager.apply("#ff0000")
        self.assertTrue(self.manager.applied())
        content = self.gtk_css.read_text(encoding="utf-8")
        self.assertTrue(content.startswith(IMPORT_LINE))
        self.assertIn("/* my custom css */", content)
        accent = paths.xdg_config_home() / "gtk-3.0" / "lpc-accent.css"
        self.assertIn("#ff0000", accent.read_text(encoding="utf-8"))
        self.assertTrue(self.service.config.get("appearance.accent_enabled"))

        self.manager.remove()
        self.assertFalse(self.manager.applied())
        self.assertFalse(accent.exists())
        restored = self.gtk_css.read_text(encoding="utf-8")
        self.assertEqual(restored, "/* my custom css */\n.foo { color: red; }\n")

    def test_invalid_color_is_rejected(self):
        with self.assertRaises(AssetError):
            self.manager.apply("red")

    def test_foreground_contrast(self):
        self.assertEqual(foreground_for("#ffffff"), "#000000")
        self.assertEqual(foreground_for("#000000"), "#ffffff")
        self.assertIn("@define-color accent_color #3584e4;", accent_css("#3584e4"))

    def test_remove_without_accent_is_noop(self):
        self.assertIsNone(self.manager.remove())


if __name__ == "__main__":
    unittest.main()
