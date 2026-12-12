"""Panel and taskbar page."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.ui.pages.settings_page import SettingsPage  # noqa: E402
from lpc.ui.widgets import confirm, show_error, show_info  # noqa: E402


class PanelPage(SettingsPage):
    def __init__(self, service, window):
        self.service = service
        self.window = window
        bottom = Gtk.Box(spacing=12, margin=18, margin_top=6, margin_bottom=12)
        restart = Gtk.Button(label=_("Restart the panel"))
        restart.connect("clicked", lambda *_: self._restart())
        bottom.pack_start(restart, False, False, 0)
        note = Gtk.Label(
            label=_(
                "Position changes are applied after restarting the panel."
            ),
            xalign=0,
            wrap=True,
        )
        note.set_max_width_chars(76)
        note.get_style_context().add_class("lpc-muted")
        bottom.pack_start(note, True, True, 0)
        self._bottom = bottom
        super().__init__(
            service,
            window,
            "panel",
            _("Panel and taskbar"),
            _("Panel position, size and appearance."),
            bottom_widget=bottom,
        )

    def _restart(self) -> None:
        if not confirm(
            self.window,
            _("Restart the panel?"),
            _("xfce4-panel will be restarted now. Your applications stay open."),
            destructive=True,
        ):
            return
        try:
            self.service.restart_panel()
        except LpcError as exc:
            show_error(self.window, _("Could not restart the panel"), str(exc))
            return
        show_info(self.window, _("Panel restarted"), _("The panel has been restarted."))
