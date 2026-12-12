"""Wallpaper page: preview, native settings and LPC-managed slideshow."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gtk, Pango  # noqa: E402

from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.core.slideshow import SlideshowRunner, collect_images, set_autostart  # noqa: E402
from lpc.ui.pages.settings_page import SettingsPage  # noqa: E402
from lpc.ui.widgets import pick_file, show_error, show_info  # noqa: E402


class WallpaperPage(SettingsPage):
    def __init__(self, service, window):
        self.service = service
        self.window = window
        self.runner: SlideshowRunner | None = None
        self._pending_image: str | None = None

        self.preview = Gtk.Image()
        self.preview.set_size_request(400, 225)
        self.preview_path = Gtk.Label(label="", xalign=0, wrap=True)
        self.preview_path.set_max_width_chars(52)
        self.preview_path.get_style_context().add_class("lpc-muted")

        preview_frame = Gtk.Frame()
        preview_frame.get_style_context().add_class("lpc-card")
        preview_frame.add(self.preview)

        top = Gtk.Box(spacing=18, margin=18, margin_top=0, margin_bottom=8)
        top.pack_start(preview_frame, False, False, 0)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        info.pack_start(self.preview_path, False, False, 0)
        hint = Gtk.Label(
            label=_("The applied wallpaper is verified against the X11 property."),
            xalign=0,
            wrap=True,
        )
        hint.set_max_width_chars(48)
        hint.get_style_context().add_class("lpc-muted")
        info.pack_start(hint, False, False, 0)
        top.pack_start(info, True, True, 0)

        self.slideshow = self._build_slideshow()
        super().__init__(
            service,
            window,
            "wallpaper",
            _("Wallpaper"),
            _("Background, fit mode and slideshow."),
            exclude={"wallpaper.slideshow"},
            top_widget=top,
            bottom_widget=self.slideshow,
            on_pending=self._on_pending,
        )

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        super().refresh()
        if hasattr(self, "preview"):
            self._update_preview(self._pending_image or self._current_image())

    def _current_image(self) -> str | None:
        state = self.service.state("wallpaper.image")
        return str(state.value) if state and state.value else None

    def _on_pending(self, pending: dict) -> None:
        if "wallpaper.image" in pending:
            self._pending_image = pending["wallpaper.image"]
            self._update_preview(self._pending_image)

    def _update_preview(self, path: str | None) -> None:
        self.preview_path.set_text(path or _("No wallpaper image selected"))
        if not path:
            self.preview.set_from_icon_name("image-missing", Gtk.IconSize.DIALOG)
            return
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 400, 225, True)
            self.preview.set_from_pixbuf(pixbuf)
        except Exception:
            self.preview.set_from_icon_name("image-missing", Gtk.IconSize.DIALOG)
            self.preview_path.set_text(
                _("Cannot preview this file: {path}").format(path=path)
            )

    # ------------------------------------------------------------------
    def _build_slideshow(self) -> Gtk.Widget:
        expander = Gtk.Expander(label=_("Slideshow (managed by LPC)"))
        expander.set_expanded(False)
        expander.set_margin_start(18)
        expander.set_margin_end(18)
        expander.set_margin_bottom(12)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)

        row = Gtk.Box(spacing=8)
        self.folder_label = Gtk.Label(label=self._folder() or _("(no folder selected)"), xalign=0)
        self.folder_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.folder_label.set_max_width_chars(60)
        choose = Gtk.Button(label=_("Choose folder…"))
        choose.connect("clicked", lambda *_: self._choose_folder())
        row.pack_start(self.folder_label, True, True, 0)
        row.pack_end(choose, False, False, 0)
        box.pack_start(row, False, False, 0)

        controls = Gtk.Box(spacing=8)
        controls.pack_start(Gtk.Label(label=_("Interval (seconds):")), False, False, 0)
        self.interval = Gtk.SpinButton.new_with_range(10, 86400, 10)
        self.interval.set_value(int(self.service.config.get("slideshow.interval_seconds", 300)))
        controls.pack_start(self.interval, False, False, 0)
        self.start_button = Gtk.Button(label=_("Start"))
        self.start_button.connect("clicked", lambda *_: self._start())
        self.stop_button = Gtk.Button(label=_("Stop"))
        self.stop_button.set_sensitive(False)
        self.stop_button.connect("clicked", lambda *_: self._stop())
        controls.pack_start(self.start_button, False, False, 0)
        controls.pack_start(self.stop_button, False, False, 0)
        self.status = Gtk.Label(label=_("Stopped"), xalign=0)
        self.status.get_style_context().add_class("lpc-muted")
        controls.pack_end(self.status, False, False, 0)
        box.pack_start(controls, False, False, 0)

        autostart = Gtk.Box(spacing=8)
        self.autostart_switch = Gtk.Switch(active=bool(self.service.config.get("slideshow.autostart", False)))
        self.autostart_switch.connect("notify::active", lambda w, _p: self._toggle_autostart(w.get_active()))
        autostart.pack_start(self.autostart_switch, False, False, 0)
        autostart.pack_start(
            Gtk.Label(label=_("Start automatically when I log in"), xalign=0), False, False, 0
        )
        box.pack_start(autostart, False, False, 0)

        note = Gtk.Label(
            label=_(
                "LPC manages the timer; it runs while LPC or its autostart entry is active. "
                "Every change is backed up and recorded."
            ),
            xalign=0,
            wrap=True,
        )
        note.get_style_context().add_class("lpc-muted")
        note.set_max_width_chars(90)
        box.pack_start(note, False, False, 0)

        expander.add(box)
        return expander

    def _folder(self) -> str:
        return str(self.service.config.get("slideshow.folder", "") or "")

    def _choose_folder(self) -> None:
        selected = pick_file(self.window, _("Choose slideshow folder"), folder=True)
        if not selected:
            return
        folder = selected[0]
        self.service.config.set("slideshow.folder", str(folder))
        self.folder_label.set_text(str(folder))

    def _start(self) -> None:
        folder = Path(self._folder())
        if not self._folder():
            show_info(self.window, _("Choose a folder"), _("Select a folder with images first."))
            return
        interval = int(self.interval.get_value())
        self.service.config.set("slideshow.interval_seconds", interval)
        try:
            self.runner = SlideshowRunner(self.service, folder, interval=interval)
        except LpcError as exc:
            show_error(self.window, _("Could not start the slideshow"), str(exc))
            return
        self.runner.start()
        self.start_button.set_sensitive(False)
        self.stop_button.set_sensitive(True)
        self.status.set_text(
            _("Running: {count} image(s) every {seconds}s").format(
                count=len(self.runner.images), seconds=self.runner.interval
            )
        )

    def _stop(self) -> None:
        if self.runner is not None:
            self.runner.stop()
            self.runner = None
        self.start_button.set_sensitive(True)
        self.stop_button.set_sensitive(False)
        self.status.set_text(_("Stopped"))

    def _toggle_autostart(self, enabled: bool) -> None:
        folder = self._folder()
        if enabled and not folder:
            show_info(self.window, _("Choose a folder"), _("Select a folder with images first."))
            self.autostart_switch.set_active(False)
            return
        try:
            set_autostart(enabled, Path(folder) if folder else None, int(self.interval.get_value()))
        except LpcError as exc:
            show_error(self.window, _("Could not update autostart"), str(exc))
            self.autostart_switch.set_active(False)
            return
        self.service.config.update(
            {
                "slideshow.autostart": enabled,
                "slideshow.enabled": enabled,
                "slideshow.folder": folder,
                "slideshow.interval_seconds": int(self.interval.get_value()),
            }
        )

    def collected_images(self) -> list[Path]:
        try:
            return collect_images(Path(self._folder())) if self._folder() else []
        except LpcError:
            return []

    def on_close(self) -> None:
        self._stop()
