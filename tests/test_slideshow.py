from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from lpc.core import paths
from lpc.core.slideshow import (
    SlideshowRunner,
    autostart_text,
    collect_images,
    set_autostart,
)
from tests.support import isolated_home


class SlideshowTests(unittest.TestCase):
    def setUp(self):
        self._context = isolated_home()
        self.root = self._context.__enter__()
        paths.ensure_dirs()
        self.folder = self.root / "wallpapers"
        self.folder.mkdir()
        for name in ("b.png", "a.jpg", "notes.txt"):
            (self.folder / name).write_bytes(b"x")

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def test_collect_images_filters_and_sorts(self):
        images = collect_images(self.folder)
        self.assertEqual([image.name for image in images], ["a.jpg", "b.png"])

    def test_autostart_roundtrip(self):
        target = set_autostart(True, self.folder, 120)
        self.assertIsNotNone(target)
        self.assertTrue(target.is_file())
        text = target.read_text(encoding="utf-8")
        self.assertIn("slideshow run", text)
        self.assertIn("--interval 120", text)
        set_autostart(False)
        self.assertFalse(target.exists())

    def test_autostart_text_quotes_folder(self):
        text = autostart_text(Path("/tmp/with space"), 60)
        self.assertIn("'/tmp/with space'", text)

    def test_runner_advances(self):
        calls = []
        service = SimpleNamespace(
            set_one=lambda setting_id, value, origin="gui": calls.append((setting_id, value))
        )
        runner = SlideshowRunner(service, self.folder, interval=30)
        runner.advance()
        runner.advance()
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(call[0] == "wallpaper.image" for call in calls))
        self.assertNotEqual(calls[0][1], calls[1][1])

    def test_missing_folder_raises(self):
        from lpc.core.errors import LpcError

        with self.assertRaises(LpcError):
            collect_images(self.root / "missing")


if __name__ == "__main__":
    unittest.main()
