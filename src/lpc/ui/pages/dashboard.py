"""Dashboard: detected environment, capability matrix and maintenance actions."""

from __future__ import annotations

import json

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from lpc.core.i18n import _  # noqa: E402
from lpc.core.service import LpcService  # noqa: E402
from lpc.ui.widgets import (  # noqa: E402
    badge,
    page_header,
    pick_save_path,
    section_title,
    show_error,
    show_info,
)


class DashboardPage(Gtk.Box):
    def __init__(self, service: LpcService, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.service = service
        self.window = window

        header = Gtk.Box(spacing=12, margin=18, margin_bottom=8)
        header.pack_start(
            page_header(
                _("Dashboard"),
                _("System summary and capability matrix."),
            ),
            True,
            True,
            0,
        )
        refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        refresh.set_tooltip_text(_("Detect again"))
        refresh.connect("clicked", lambda *_: self.refresh())
        header.pack_end(refresh, False, False, 0)
        self.pack_start(header, False, False, 0)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.content.set_margin_start(18)
        self.content.set_margin_end(18)
        self.content.set_margin_bottom(18)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(self.content)
        self.pack_start(scrolled, True, True, 0)
        self.show_all()
        self.refresh()

    def refresh(self) -> None:
        for child in self.content.get_children():
            self.content.remove(child)
        self._build_system_card()
        self._build_modules_card()
        self.content.show_all()

    def _build_system_card(self) -> None:
        self.content.pack_start(section_title(_("System")), False, False, 0)
        env = self.service.environment()
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("lpc-card")

        grid = Gtk.Grid(row_spacing=6, column_spacing=24)
        for row, (label, value) in enumerate(env.summary_lines()):
            key = Gtk.Label(label=_(label), xalign=0)
            key.get_style_context().add_class("lpc-muted")
            val = Gtk.Label(label=_(value) if value else "—", xalign=0, selectable=True)
            grid.attach(key, 0, row, 1, 1)
            grid.attach(val, 1, row, 1, 1)
        card.pack_start(grid, False, False, 0)

        status = Gtk.Box(spacing=12)
        adapter = Gtk.Label(
            label=_("Adapter: {name} ({id})").format(name=self.service.adapter.name, id=self.service.adapter.id),
            xalign=0,
        )
        dry = Gtk.Label(
            label=_("Dry run: {state}").format(state=_("yes") if self.service.dry_run else _("no")),
            xalign=0,
        )
        status.pack_start(adapter, False, False, 0)
        status.pack_start(dry, False, False, 0)
        card.pack_start(status, False, False, 0)

        if env.software_rendering:
            label = Gtk.Label(label=_("Software rendering: previews use the CPU."))
            label.get_style_context().add_class("lpc-muted")
            card.pack_start(label, False, False, 0)
        self.content.pack_start(card, False, False, 0)

    def _build_modules_card(self) -> None:
        self.content.pack_start(section_title(_("Modules and capabilities")), False, False, 0)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.get_style_context().add_class("lpc-card")
        for index, module in enumerate(self.service.modules()):
            row = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title = Gtk.Label(label=_(module.label), xalign=0)
            title.set_markup(f"<b>{GLib.markup_escape_text(_(module.label))}</b>")
            text.pack_start(title, False, False, 0)
            summary = Gtk.Label(label=_(module.summary), xalign=0, wrap=True)
            summary.set_max_width_chars(80)
            summary.get_style_context().add_class("lpc-muted")
            text.pack_start(summary, False, False, 0)
            if module.reason:
                reason = Gtk.Label(label=_(module.reason), xalign=0, wrap=True)
                reason.set_max_width_chars(80)
                reason.get_style_context().add_class("lpc-muted")
                text.pack_start(reason, False, False, 0)
            row.pack_start(text, True, True, 0)
            row.pack_end(badge(module.support), False, False, 0)
            card.pack_start(row, False, False, 0)
            if index < len(self.service.modules()) - 1:
                card.pack_start(Gtk.Separator(), False, False, 0)
        self.content.pack_start(card, False, False, 0)

    def export_capabilities(self) -> None:
        target = pick_save_path(self.window, _("Export capabilities"), "lpc-capabilities.json")
        if target is None:
            return
        try:
            target.write_text(
                json.dumps(self.service.capabilities(), indent=2, ensure_ascii=False, default=str)
                + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            show_error(self.window, _("Could not export"), str(exc))
            return
        show_info(self.window, _("Capabilities exported"), str(target))

    def focus_setting(self, setting_id: str) -> None:
        return None
