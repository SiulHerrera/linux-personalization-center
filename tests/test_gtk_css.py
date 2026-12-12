from __future__ import annotations

import unittest

from lpc.core import paths
from lpc.core.backups import BackupManager
from lpc.core.gtk_css import (
    BEGIN,
    END,
    apply_panel_color,
    gtk_css_path,
    panel_color_from_css,
    remove_panel_color,
)
from tests.support import isolated_home

USER_CSS = "/* my custom css */\n.foo { color: red; }\n"


class GtkCssTests(unittest.TestCase):
    def setUp(self):
        self._context = isolated_home()
        self.root = self._context.__enter__()
        paths.ensure_dirs()

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def _write_user_css(self, text: str = USER_CSS) -> None:
        path = gtk_css_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_apply_appends_managed_block_and_preserves_user_css(self):
        self._write_user_css()
        apply_panel_color("#00CC00")

        content = gtk_css_path().read_text(encoding="utf-8")
        self.assertTrue(content.startswith(USER_CSS.rstrip()))
        self.assertEqual(content.count(BEGIN), 1)
        self.assertEqual(content.count(END), 1)
        self.assertIn("rgba(0, 204, 0, 1.000)", content)
        self.assertEqual(panel_color_from_css(), "#00cc00")

    def test_apply_replaces_previous_block(self):
        self._write_user_css()
        apply_panel_color("#ff0000")
        apply_panel_color("#0000ff")

        content = gtk_css_path().read_text(encoding="utf-8")
        self.assertEqual(content.count(BEGIN), 1)
        self.assertNotIn("#ff0000", content)
        self.assertIn("#0000ff", content)
        self.assertEqual(panel_color_from_css(), "#0000ff")

    def test_remove_restores_user_css(self):
        self._write_user_css()
        apply_panel_color("#ff0000")
        remove_panel_color()

        self.assertEqual(gtk_css_path().read_text(encoding="utf-8"), USER_CSS)

    def test_apply_creates_gtk_css_when_missing(self):
        apply_panel_color("#123456")

        self.assertTrue(gtk_css_path().is_file())
        self.assertEqual(panel_color_from_css(), "#123456")

    def test_panel_color_from_css_without_file(self):
        self.assertIsNone(panel_color_from_css())

    def test_invalid_color_is_rejected(self):
        with self.assertRaises(ValueError):
            apply_panel_color("red")
        self.assertFalse(gtk_css_path().exists())

    def test_backup_restore_removes_gtk_css_created_by_lpc(self):
        backups = BackupManager(None, root=paths.backups_dir(), retention=5)
        backup = backups.create("panel color", files=[gtk_css_path()])
        apply_panel_color("#abcdef")
        self.assertTrue(gtk_css_path().is_file())

        backups.restore(backup.id)
        self.assertFalse(gtk_css_path().exists())

    def test_backup_restore_returns_original_gtk_css(self):
        self._write_user_css()
        backups = BackupManager(None, root=paths.backups_dir(), retention=5)
        backup = backups.create("panel color", files=[gtk_css_path()])
        apply_panel_color("#abcdef")

        backups.restore(backup.id)
        self.assertEqual(gtk_css_path().read_text(encoding="utf-8"), USER_CSS)


if __name__ == "__main__":
    unittest.main()
