from __future__ import annotations

import tarfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from lpc.core import paths
from lpc.core.assets import AssetManager
from lpc.core.backups import BackupManager
from lpc.core.errors import AssetError
from lpc.core.history import History
from tests.support import FakeAdapter, FakeXfconf, isolated_home


class AssetTests(unittest.TestCase):
    def setUp(self):
        self._context = isolated_home()
        self.root = self._context.__enter__()
        paths.ensure_dirs()
        self.client = FakeXfconf()
        self.adapter = FakeAdapter(self.client)
        self.service = SimpleNamespace(
            adapter=self.adapter,
            backups=BackupManager(self.client, root=paths.backups_dir(), retention=10),
            history=History(),
        )
        self.manager = AssetManager(self.service)
        self.manager._refresh_font_cache = lambda: None  # do not touch the real font cache

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def test_font_install_and_remove_are_reversible(self):
        source_dir = self.root / "sources"
        source_dir.mkdir()
        source = source_dir / "TestFont.ttf"
        source.write_bytes(b"fake-font-data")
        installed = self.manager.install_fonts([source])
        self.assertEqual(len(installed), 1)
        target = Path.home() / ".local" / "share" / "fonts" / "lpc" / "TestFont.ttf"
        self.assertEqual(installed[0], target)
        self.assertTrue(target.exists())

        self.manager.remove_font(target)
        self.assertFalse(target.exists())

        removal_backup = self.service.backups.list()[0]
        self.service.backups.restore(removal_backup.id)
        self.assertTrue(target.exists())
        self.assertEqual(target.read_bytes(), b"fake-font-data")

    def test_font_rejects_unsupported_extension(self):
        source = self.root / "font.exe"
        source.write_bytes(b"x")
        with self.assertRaises(AssetError):
            self.manager.install_fonts([source])

    def test_refuses_removing_non_user_font(self):
        source = self.root / "font.ttf"
        source.write_bytes(b"x")
        with self.assertRaises(AssetError):
            self.manager.remove_font(source)

    def test_theme_install_and_remove(self):
        archive = self.root / "ThemeX.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("ThemeX/index.theme", "[Desktop Entry]\nName=ThemeX\n")
            bundle.writestr("ThemeX/gtk-3.0/gtk.css", "/* test */")
        asset = self.manager.install_theme(archive)
        self.assertEqual(asset.kind, "theme")
        self.assertEqual(asset.name, "ThemeX")
        destination = paths.xdg_data_home() / "themes" / "ThemeX"
        self.assertTrue((destination / "gtk-3.0" / "gtk.css").is_file())

        manifest = self.manager.installed()
        self.assertTrue(any(item["name"] == "ThemeX" for item in manifest))

        self.manager.remove_theme("theme", destination)
        self.assertFalse(destination.exists())
        self.service.backups.restore(self.service.backups.list()[0].id)
        self.assertTrue(destination.exists())

    def test_zip_slip_is_rejected(self):
        archive = self.root / "evil.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("../escape.txt", "nope")
        with self.assertRaises(AssetError):
            self.manager.install_theme(archive)

    def test_tar_symlink_is_rejected(self):
        archive = self.root / "evil.tar"
        with tarfile.open(archive, "w") as bundle:
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            bundle.addfile(info)
        with self.assertRaises(AssetError):
            self.manager.install_theme(archive)

    def test_invalid_archive_kind(self):
        archive = self.root / "plain.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("readme.txt", "nothing useful")
        with self.assertRaises(AssetError):
            self.manager.install_theme(archive)

    def test_cursor_theme_detection(self):
        archive = self.root / "Cursors.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("Cursors/index.theme", "[Icon Theme]\nName=Cursors\n")
            bundle.writestr("Cursors/cursors/left_ptr", "binary")
        asset = self.manager.install_theme(archive)
        self.assertEqual(asset.kind, "cursor")
        self.assertTrue((paths.xdg_data_home() / "icons" / "Cursors" / "cursors").is_dir())


if __name__ == "__main__":
    unittest.main()
