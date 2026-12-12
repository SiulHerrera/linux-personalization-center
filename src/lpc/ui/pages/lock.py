"""Lock screen page: timeout settings plus an explicit lock action."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.ui.pages.settings_page import SettingsPage  # noqa: E402
from lpc.ui.widgets import confirm, show_error, show_info  # noqa: E402


class LockPage(SettingsPage):
    def __init__(self, service, window):
        self.service = service
        self.window = window
        bottom = Gtk.Box(spacing=12, margin=18, margin_top=6, margin_bottom=12)
        lock_now = Gtk.Button(label=_("Lock the session now"))
        lock_now.get_style_context().add_class("destructive-action")
        lock_now.connect("clicked", lambda *_: self._lock())
        bottom.pack_start(lock_now, False, False, 0)
        note = Gtk.Label(
            label=_(
                "Light-locker controls the lock screen; its wallpaper cannot be customized."
            ),
            xalign=0,
            wrap=True,
        )
        note.set_max_width_chars(72)
        note.get_style_context().add_class("lpc-muted")
        bottom.pack_start(note, True, True, 0)
        self._bottom = bottom
        super().__init__(
            service,
            window,
            "lock",
            _("Lock screen"),
            _("Locking and screen timeouts."),
            bottom_widget=bottom,
        )

    def _lock(self) -> None:
        if not confirm(
            self.window,
            _("Lock the session?"),
            _("The screen will be locked immediately; you will need your password to return."),
            destructive=True,
        ):
            return
        try:
            self.service.lock_now()
        except LpcError as exc:
            show_error(self.window, _("Could not lock the session"), str(exc))
            return
        show_info(self.window, _("Lock requested"), _("If nothing happens, use your session menu."))
