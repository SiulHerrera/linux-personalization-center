from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from gi.repository import GLib

from lpc.core import paths
from lpc.core.backups import BackupManager
from lpc.core.errors import BackupError
from lpc.core.model import XfconfRef
from tests.support import FakeXfconf, isolated_home


class BackupTests(unittest.TestCase):
    def setUp(self):
        self._context = isolated_home()
        self.home = self._context.__enter__()
        paths.ensure_dirs()
        self.client = FakeXfconf()
        self.client.set("test", "/a", GLib.Variant("i", 1))
        self.manager = BackupManager(self.client, root=paths.backups_dir(), retention=2)
        self.notes = self.home / "notes.txt"
        self.notes.write_text("old", encoding="utf-8")
        self.new_file = paths.data_dir() / "generated.txt"

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def test_create_and_restore_xfconf_and_files(self):
        backup = self.manager.create(
            "unit test",
            refs=[XfconfRef("test", "/a", "i"), XfconfRef("test", "/b", "i")],
            files=[self.notes],
            created_paths=[self.new_file],
            setting_ids=["demo.a"],
        )
        self.assertTrue((backup.path / "manifest.json").is_file())
        manifest = json.loads((backup.path / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["xfconf"][0]["text"], "1")
        self.assertFalse(manifest["xfconf"][1]["existed"])

        self.client.set("test", "/a", GLib.Variant("i", 99))
        self.client.set("test", "/b", GLib.Variant("i", 7))
        self.notes.write_text("changed", encoding="utf-8")
        self.new_file.write_text("created", encoding="utf-8")

        self.manager.restore(backup.id)

        self.assertEqual(self.client.get("test", "/a").value, 1)
        self.assertFalse(self.client.exists("test", "/b"))
        self.assertEqual(self.notes.read_text(encoding="utf-8"), "old")
        self.assertFalse(self.new_file.exists())

    def test_restore_only_selected_keys(self):
        self.client.set("test", "/c", GLib.Variant("s", "keep"))
        backup = self.manager.create(
            "partial",
            refs=[
                XfconfRef("test", "/a", "i"),
                XfconfRef("test", "/c", "s"),
            ],
        )
        self.client.set("test", "/a", GLib.Variant("i", 42))
        self.client.set("test", "/c", GLib.Variant("s", "changed"))
        self.manager.restore(backup.id, only_keys={("test", "/a")})
        self.assertEqual(self.client.get("test", "/a").value, 1)
        self.assertEqual(self.client.get("test", "/c").value, "changed")

    def test_renamed_directory_is_restored(self):
        destination = paths.data_dir() / "themes" / "OldTheme"
        destination.mkdir(parents=True)
        (destination / "marker").write_text("old", encoding="utf-8")
        stored = paths.config_dir() / "removed" / "OldTheme"
        backup = self.manager.create("replace", renamed=[(destination, stored)])
        stored.parent.mkdir(parents=True, exist_ok=True)
        destination.rename(stored)
        destination.mkdir(parents=True)
        (destination / "marker").write_text("new", encoding="utf-8")

        self.manager.restore(backup.id)

        self.assertEqual((destination / "marker").read_text(encoding="utf-8"), "old")

    def test_prune_keeps_retention(self):
        for index in range(4):
            self.manager.create(f"backup {index}")
        self.assertGreaterEqual(len(self.manager.list()), 3)
        removed = self.manager.prune()
        self.assertTrue(removed)
        self.assertEqual(len(self.manager.list()), 2)

    def test_refuses_files_outside_home(self):
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            outside = Path(handle.name)
            handle.write(b"data")
        try:
            with self.assertRaises(BackupError):
                self.manager.create("outside", files=[outside])
        finally:
            outside.unlink(missing_ok=True)

    def test_missing_backup_raises(self):
        with self.assertRaises(BackupError):
            self.manager.restore("does-not-exist")


if __name__ == "__main__":
    unittest.main()
