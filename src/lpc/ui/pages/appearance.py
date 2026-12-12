"""Appearance page: themes, icons, cursors, fonts, opacity and accent color."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from lpc.core.accent import AccentManager  # noqa: E402
from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.core.model import rgb_to_color  # noqa: E402
from lpc.ui.pages.settings_page import SettingsPage  # noqa: E402
from lpc.ui.widgets import confirm, pick_file, show_error, show_info  # noqa: E402


class AppearancePage(SettingsPage):
    def __init__(self, service, window):
        self.service = service
        self.window = window
        self.accent = AccentManager(service)

        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18, margin_top=0)

        install_box = Gtk.Box(spacing=10)
        install = Gtk.Button(label=_("Install theme from file…"))
        install.connect("clicked", lambda *_: self._install_theme())
        install_box.pack_start(install, False, False, 0)
        note = Gtk.Label(
            label=_(
                "Supported: .zip, .tar, .tar.gz, .tar.xz, .tar.bz2 containing gtk-3.0/, "
                "xfwm4/, cursors/ or an icon theme. Archives are treated as untrusted and "
                "installed only in your user directory, with a backup."
            ),
            xalign=0,
            wrap=True,
        )
        note.set_max_width_chars(78)
        note.get_style_context().add_class("lpc-muted")
        install_box.pack_start(note, True, True, 0)
        top.pack_start(install_box, False, False, 0)

        accent_frame = Gtk.Frame(label=_("Accent color (GTK 3, experimental)"))
        accent_box = Gtk.Box(spacing=10, margin=10)
        self.accent_button = Gtk.ColorButton(use_alpha=False)
        rgba = Gdk.RGBA()
        if not rgba.parse(str(service.config.get("appearance.accent_color", "#3584e4"))):
            rgba.parse("#3584e4")
        self.accent_button.set_rgba(rgba)
        accent_box.pack_start(self.accent_button, False, False, 0)
        apply_accent = Gtk.Button(label=_("Apply accent"))
        apply_accent.connect("clicked", lambda *_: self._apply_accent())
        accent_box.pack_start(apply_accent, False, False, 0)
        remove_accent = Gtk.Button(label=_("Remove accent"))
        remove_accent.connect("clicked", lambda *_: self._remove_accent())
        accent_box.pack_start(remove_accent, False, False, 0)
        self.accent_status = Gtk.Label(
            label=_("Active") if self.accent.applied() else _("Inactive"), xalign=0
        )
        self.accent_status.get_style_context().add_class("lpc-muted")
        accent_box.pack_start(self.accent_status, False, False, 0)
        accent_note = Gtk.Label(
            label=_(
                "GTK 3 only; apps must be restarted. gtk.css is backed up."
            ),
            xalign=0,
            wrap=True,
            margin_start=10,
            margin_end=10,
            margin_bottom=10,
        )
        accent_note.set_max_width_chars(90)
        accent_note.get_style_context().add_class("lpc-muted")
        # Gtk.Frame accepts one child: use a box that contains both rows.
        accent_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        accent_container.pack_start(accent_box, False, False, 0)
        accent_container.pack_start(accent_note, False, False, 0)
        accent_frame.add(accent_container)
        top.pack_start(accent_frame, False, False, 0)

        super().__init__(
            service,
            window,
            "appearance",
            _("Colors and themes"),
            _("Themes, icons, cursors and fonts. Applied live by XFCE."),
            exclude={"appearance.accent"},
            top_widget=top,
        )

    def _install_theme(self) -> None:
        selected = pick_file(
            self.window,
            _("Install theme"),
            [
                (
                    _("Theme archives"),
                    ["*.zip", "*.tar", "*.tar.gz", "*.tgz", "*.tar.xz", "*.txz", "*.tar.bz2"],
                )
            ],
        )
        if not selected:
            return
        if not confirm(
            self.window,
            _("Install this theme?"),
            _(
                "The archive will be inspected and extracted into your user themes "
                "directory. Archives can contain CSS that changes how applications look; "
                "only install files you trust. A backup is kept."
            ),
            destructive=True,
        ):
            return
        try:
            asset = self.service.assets.install_theme(selected[0])
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not install the theme"), str(exc))
            return
        self.refresh()
        show_info(
            self.window,
            _("Theme installed"),
            _("{kind} '{name}' was installed in {path}. Select it in the lists above.").format(
                kind=asset.kind, name=asset.name, path=asset.path
            ),
        )

    def _accent_color(self) -> str:
        rgba = self.accent_button.get_rgba()
        return rgb_to_color((rgba.red, rgba.green, rgba.blue, 1.0))

    def _apply_accent(self) -> None:
        color = self._accent_color()
        if not confirm(
            self.window,
            _("Apply accent color?"),
            _(
                "LPC will write {color} into a managed GTK 3 CSS file and add an @import "
                "line to gtk.css. The previous files are backed up. GTK 3 applications need "
                "to be restarted."
            ).format(color=color),
        ):
            return
        try:
            self.accent.apply(color)
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not apply the accent color"), str(exc))
            return
        self.accent_status.set_text(_("Active: {color}").format(color=color))
        show_info(
            self.window,
            _("Accent color applied"),
            _("Restart GTK 3 applications to see the change."),
        )

    def _remove_accent(self) -> None:
        try:
            self.accent.remove()
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not remove the accent color"), str(exc))
            return
        self.accent_status.set_text(_("Inactive"))
        show_info(self.window, _("Accent color removed"), _("gtk.css was restored from the backup."))
