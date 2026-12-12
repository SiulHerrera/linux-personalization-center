from __future__ import annotations

import os
import unittest

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from lpc.core import paths
from lpc.core.backups import BackupManager
from lpc.core.config import Config
from lpc.core.history import History
from lpc.core.service import LpcService
from tests.support import FakeAdapter, FakeXfconf, fake_environment, isolated_home


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs an X11 display for GTK smoke tests")
class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.initialized = Gtk.init_check([])[0]

    def setUp(self):
        if not self.initialized:
            self.skipTest("GTK could not initialize")
        self._context = isolated_home()
        self.root = self._context.__enter__()
        paths.ensure_dirs()
        client = FakeXfconf()
        self.adapter = FakeAdapter(client)
        self.service = LpcService(
            adapter=self.adapter,
            env=fake_environment(),
            dry_run=True,
            config=Config(),
            backups=BackupManager(client, root=paths.backups_dir(), retention=5),
            history=History(),
        )

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def test_control_signals_enable_apply(self):
        from lpc.ui.pages.settings_page import SettingsPage

        def walk(widget):
            yield widget
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    yield from walk(child)

        def pump():
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)

        window = Gtk.OffscreenWindow()
        page = SettingsPage(self.service, window, "demo", "Demo")
        window.add(page)
        window.show_all()
        self.assertFalse(page.apply_button.get_sensitive())

        spins = [widget for widget in walk(page) if isinstance(widget, Gtk.SpinButton)]
        self.assertTrue(spins)
        spins[0].set_value(spins[0].get_value() + 1)
        pump()
        self.assertIn("demo.int", page.pending)
        self.assertTrue(page.apply_button.get_sensitive())

        fonts = [widget for widget in walk(page) if isinstance(widget, Gtk.FontButton)]
        self.assertTrue(fonts)
        fonts[0].set_font_name("DejaVu Sans 11")
        pump()
        self.assertIn("demo.font", page.pending)
        self.assertIn("demo.font", page.pending)
        window.destroy()

    def test_all_pages_render_offscreen(self):
        from lpc.ui.pages.app_settings import AppSettingsPage
        from lpc.ui.pages.appearance import AppearancePage
        from lpc.ui.pages.dashboard import DashboardPage
        from lpc.ui.pages.fonts import FontsPage
        from lpc.ui.pages.lock import LockPage
        from lpc.ui.pages.panel import PanelPage
        from lpc.ui.pages.profiles import ProfilesPage
        from lpc.ui.pages.wallpaper import WallpaperPage

        classes = [
            DashboardPage,
            WallpaperPage,
            AppearancePage,
            LockPage,
            FontsPage,
            PanelPage,
            ProfilesPage,
            AppSettingsPage,
        ]
        for page_class in classes:
            window = Gtk.OffscreenWindow()
            page = page_class(self.service, window)
            window.add(page)
            window.show_all()
            pixbuf = window.get_pixbuf()
            self.assertIsNotNone(pixbuf, page_class.__name__)
            self.assertGreater(pixbuf.get_width(), 0)
            window.destroy()


if __name__ == "__main__":
    unittest.main()
