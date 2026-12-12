"""Application settings, diagnostics, logs and about."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from lpc import __app_name__, __version__  # noqa: E402
from lpc.core import i18n, paths  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.ui.widgets import (  # noqa: E402
    open_folder,
    page_header,
    section_title,
    show_text,
)


class AppSettingsPage(Gtk.Box):
    def __init__(self, service, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.service = service
        self.window = window

        header = Gtk.Box(spacing=12, margin=18, margin_bottom=8)
        header.pack_start(
            page_header(
                _("Settings and about"),
                _("Language, diagnostics, logs and version information."),
            ),
            True,
            True,
            0,
        )
        self.pack_start(header, False, False, 0)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18)
        content.set_margin_top(0)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(content)
        self.pack_start(scrolled, True, True, 0)

        # Language ------------------------------------------------------
        content.pack_start(section_title(_("Language")), False, False, 0)
        language_frame = Gtk.Frame()
        language_box = Gtk.Box(spacing=12, margin=12)
        language_box.pack_start(Gtk.Label(label=_("Interface language:")), False, False, 0)
        self.language_combo = Gtk.ComboBoxText()
        self._languages = i18n.available_languages()
        for index, (code, label) in enumerate(self._languages):
            self.language_combo.append(str(index), _(label))
            if code == self.service.config.get("language", "system"):
                self.language_combo.set_active(index)
        self.language_combo.connect("changed", lambda *_: self._language_changed())
        language_box.pack_start(self.language_combo, False, False, 0)
        language_frame.add(language_box)
        content.pack_start(language_frame, False, False, 0)

        # Diagnostics ---------------------------------------------------
        content.pack_start(section_title(_("Diagnostics")), False, False, 0)
        diag_frame = Gtk.Frame()
        diag_box = Gtk.Box(spacing=12, margin=12)
        doctor = Gtk.Button(label=_("Run diagnostics"))
        doctor.connect("clicked", lambda *_: self._doctor())
        diag_box.pack_start(doctor, False, False, 0)
        adapter = Gtk.Label(
            label=_("Adapter: {id} ({name})").format(
                id=self.service.adapter.id, name=self.service.adapter.name
            ),
            xalign=0,
        )
        diag_box.pack_start(adapter, True, True, 0)
        diag_frame.add(diag_box)
        content.pack_start(diag_frame, False, False, 0)

        # Logs ----------------------------------------------------------
        content.pack_start(section_title(_("Logs")), False, False, 0)
        logs_frame = Gtk.Frame()
        logs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=8)
        self.log_view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.set_size_request(-1, 180)
        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        log_scroll.add(self.log_view)
        logs_box.pack_start(log_scroll, True, True, 0)
        log_buttons = Gtk.Box(spacing=8)
        refresh = Gtk.Button(label=_("Refresh logs"))
        refresh.connect("clicked", lambda *_: self._refresh_logs())
        folder = Gtk.Button(label=_("Open logs folder"))
        folder.connect("clicked", lambda *_: open_folder(paths.logs_dir()))
        log_buttons.pack_start(refresh, False, False, 0)
        log_buttons.pack_start(folder, False, False, 0)
        logs_box.pack_start(log_buttons, False, False, 0)
        logs_frame.add(logs_box)
        content.pack_start(logs_frame, True, True, 0)

        # About ---------------------------------------------------------
        content.pack_start(section_title(_("About")), False, False, 0)
        about_frame = Gtk.Frame()
        about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=12)
        title = Gtk.Label(label=f"<b>{__app_name__}</b> {__version__}", xalign=0)
        title.set_use_markup(True)
        about.pack_start(title, False, False, 0)
        for text in (
            _("Linux desktop personalization with native APIs, backups and rollback."),
            _("License: MIT. No telemetry, no network access, no secrets in logs."),
            _("Backups: {path}").format(path=self.service.backups.root),
            _("History: {path}").format(path=paths.history_file()),
        ):
            label = Gtk.Label(label=text, xalign=0, wrap=True)
            label.get_style_context().add_class("lpc-muted")
            about.pack_start(label, False, False, 0)
        about_frame.add(about)
        content.pack_start(about_frame, False, False, 0)

        self.show_all()
        self._refresh_logs()

    def _language_changed(self) -> None:
        index = self.language_combo.get_active()
        if not (0 <= index < len(self._languages)):
            return
        code = self._languages[index][0]
        self.service.config.set("language", code)
        show_text(
            self.window,
            _("Language saved"),
            _("The interface language will change the next time LPC starts."),
        )

    def _doctor(self) -> None:
        lines = []
        for name, ok, detail in self.service.doctor():
            lines.append(f"[{'OK' if ok else '!!'}] {name}: {detail}")
        env = self.service.environment()
        lines.append("")
        for label, value in env.summary_lines():
            lines.append(f"{label}: {value}")
        show_text(self.window, _("Diagnostics"), "\n".join(lines))

    def _refresh_logs(self) -> None:
        self.log_view.get_buffer().set_text(self.service.logs(400))

    def focus_setting(self, setting_id: str) -> None:
        return None

    def on_close(self) -> None:
        return None
