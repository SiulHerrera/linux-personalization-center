"""Generic settings page driven by declarative setting metadata."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.core.model import Kind, Risk, SettingState, Support, rgb_to_color  # noqa: E402
from lpc.ui.widgets import (  # noqa: E402
    confirm,
    page_header,
    pick_file,
    show_error,
    show_info,
    status_dot,
)


def _escape(text: str) -> str:
    return GLib.markup_escape_text(text or "")


class SettingsPage(Gtk.Box):
    """A scrollable list of settings with an explicit Apply step."""

    def __init__(
        self,
        service,
        window,
        module: str,
        title: str,
        subtitle: str = "",
        exclude: set[str] | None = None,
        on_applied: Callable[[], None] | None = None,
        top_widget: Gtk.Widget | None = None,
        bottom_widget: Gtk.Widget | None = None,
        on_pending: Callable[[dict[str, Any]], None] | None = None,
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.service = service
        self.window = window
        self.module = module
        self.exclude = exclude or set()
        self.on_applied = on_applied
        self.on_pending = on_pending
        self.top_widget = top_widget
        self.bottom_widget = bottom_widget
        self.pending: dict[str, Any] = {}
        self.path_labels: dict[str, Gtk.Label] = {}
        self.rows: dict[str, Gtk.ListBoxRow] = {}
        self._loading = False

        header = Gtk.Box(spacing=12, margin=18, margin_bottom=8)
        header.pack_start(page_header(title, subtitle), True, True, 0)
        self.apply_button = Gtk.Button(label=_("Apply changes"))
        self.apply_button.get_style_context().add_class("suggested-action")
        self.apply_button.set_sensitive(False)
        self.apply_button.connect("clicked", lambda *_: self.apply_pending())
        self.refresh_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        self.refresh_button.set_tooltip_text(_("Reload values from the desktop"))
        self.refresh_button.connect("clicked", lambda *_: self.refresh())
        header.pack_end(self.apply_button, False, False, 0)
        header.pack_end(self.refresh_button, False, False, 0)
        self.pack_start(header, False, False, 0)

        if top_widget is not None:
            self.pack_start(top_widget, False, False, 0)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.set_header_func(self._header_func)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(self.listbox)
        self.pack_start(scrolled, True, True, 0)
        if bottom_widget is not None:
            self.pack_start(bottom_widget, False, False, 0)

        self.show_all()
        self.refresh()

    # ------------------------------------------------------------------
    @staticmethod
    def _header_func(row, before, _data=None):
        if before is not None and row.get_header() is None:
            separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            separator.set_margin_start(18)
            separator.set_margin_end(18)
            row.set_header(separator)

    def refresh(self) -> None:
        self._loading = True
        for child in self.listbox.get_children():
            self.listbox.remove(child)
        self.rows.clear()
        self.pending.clear()
        self._update_apply()
        try:
            states = [state for state in self.service.settings(self.module) if state.id not in self.exclude]
        except Exception as exc:  # pragma: no cover - backend dependent
            self._add_message(_("Could not read settings: {error}").format(error=exc))
            self._loading = False
            return
        if not states:
            module = self.service.module(self.module)
            reason = module.reason if module else ""
            self._add_message(reason or _("No settings are available for this module."))
        for state in states:
            self.listbox.add(self._build_row(state))
        self.listbox.show_all()
        self._loading = False

    def _add_message(self, text: str) -> None:
        row = Gtk.ListBoxRow()
        label = Gtk.Label(label=text, xalign=0, wrap=True, margin=18)
        label.get_style_context().add_class("lpc-muted")
        row.add(label)
        self.listbox.add(row)

    # ------------------------------------------------------------------
    def _build_row(self, state: SettingState) -> Gtk.ListBoxRow:
        definition = state.definition
        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        self.rows[state.id] = row

        box = Gtk.Box(spacing=14, margin=14, margin_top=8, margin_bottom=8)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_size_request(360, -1)

        title = Gtk.Label(xalign=0)
        title.set_markup(f"<b>{_escape(_(definition.label))}</b>")
        text_box.pack_start(title, False, False, 0)

        # Keep the row compact: descriptions are shown only when they add real
        # information (unsupported/partial/advanced settings). For the rest the
        # full text is available as a tooltip.
        secondary = ""
        if state.support is Support.UNSUPPORTED:
            secondary = state.reason or definition.description
        elif state.support is Support.PARTIAL and state.reason:
            secondary = state.reason
        elif definition.advanced and definition.description:
            secondary = definition.description
        if secondary:
            label = Gtk.Label(label=_(secondary), xalign=0)
            label.set_line_wrap(True)
            label.set_max_width_chars(72)
            label.get_style_context().add_class("lpc-muted")
            text_box.pack_start(label, False, False, 0)

        meta = Gtk.Box(spacing=8)
        if state.support is not Support.SUPPORTED:
            meta.pack_start(status_dot(state.support), False, False, 0)
        if definition.risk in (Risk.MEDIUM, Risk.HIGH):
            risk = Gtk.Label(label=_("Risk: {risk}").format(risk=_(definition.risk.label)))
            risk.get_style_context().add_class("lpc-muted")
            meta.pack_start(risk, False, False, 0)
        if definition.requires_restart:
            restart = Gtk.Label(label=_("Needs restart"))
            restart.get_style_context().add_class("lpc-muted")
            meta.pack_start(restart, False, False, 0)
        if state.locked:
            meta.pack_start(Gtk.Label(label=_("Locked by the desktop")), False, False, 0)
        if meta.get_children():
            text_box.pack_start(meta, False, False, 0)

        row.set_tooltip_text(_(state.reason or definition.description))

        box.pack_start(text_box, True, True, 0)
        control = self._build_control(state)
        if control is not None:
            box.pack_end(control, False, False, 0)
        row.add(box)
        return row

    def _build_control(self, state: SettingState) -> Gtk.Widget | None:
        definition = state.definition
        editable = state.editable and state.support is not Support.UNSUPPORTED
        kind = definition.kind

        if kind is Kind.ACTION:
            return None

        if kind is Kind.BOOL:
            widget = Gtk.Switch(active=bool(state.value), valign=Gtk.Align.CENTER)
            widget.set_sensitive(editable)
            widget.connect("notify::active", lambda w, *_: self._change(state.id, w.get_active()))
            return widget

        if kind in (Kind.INT, Kind.FLOAT):
            minimum = definition.minimum if definition.minimum is not None else 0
            maximum = definition.maximum if definition.maximum is not None else 100
            step = definition.step or 1
            value = state.value if state.value is not None else minimum
            adjustment = Gtk.Adjustment(
                value=float(value),
                lower=float(minimum),
                upper=float(maximum),
                step_increment=float(step),
                page_increment=float(step) * 5,
            )
            digits = 0 if kind is Kind.INT else 1
            widget = Gtk.SpinButton.new(adjustment, 1.0, digits)
            widget.set_numeric(True)
            widget.set_sensitive(editable)
            if kind is Kind.INT:
                widget.connect(
                    "value-changed", lambda w, *_: self._change(state.id, int(w.get_value_as_int()))
                )
            else:
                widget.connect("value-changed", lambda w, *_: self._change(state.id, float(w.get_value())))
            return widget

        if kind is Kind.CHOICE:
            widget = Gtk.ComboBoxText()
            for index, choice in enumerate(state.choices):
                widget.append(str(index), _(choice.label) if isinstance(choice.label, str) else str(choice.label))
                if choice.value == state.value:
                    widget.set_active(index)
            widget.set_sensitive(editable and bool(state.choices))
            widget.connect("changed", lambda w, *_: self._choice_changed(state, w))
            return widget

        if kind is Kind.COLOR:
            widget = Gtk.ColorButton(use_alpha=True)
            rgba = Gdk.RGBA()
            if not rgba.parse(str(state.value or "#000000")):
                rgba.parse("#000000")
            widget.set_rgba(rgba)
            widget.set_sensitive(editable)
            widget.connect("color-set", lambda w, *_: self._color_changed(state.id, w))
            return widget

        if kind is Kind.FONT:
            widget = Gtk.FontButton(font=str(state.value or "Sans 10"))
            widget.set_sensitive(editable)
            widget.set_tooltip_text(_("Click to choose a font"))
            widget.connect("notify::font", lambda w, *_: self._change(state.id, w.get_font_name()))
            return widget

        if kind is Kind.PATH:
            container = Gtk.Box(spacing=6)
            label = Gtk.Label(label=str(state.value or _("(none)")), xalign=0)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(36)
            self.path_labels[state.id] = label
            choose = Gtk.Button(label=_("Choose…"))
            choose.set_sensitive(editable)
            choose.connect("clicked", lambda *_: self._choose_path(state))
            container.pack_start(label, True, True, 0)
            container.pack_end(choose, False, False, 0)
            container.set_size_request(300, -1)
            return container

        # Strings
        widget = Gtk.Entry(text=str(state.value or ""))
        widget.set_sensitive(editable)
        widget.set_width_chars(28)
        widget.connect("changed", lambda w, *_: self._change(state.id, w.get_text()))
        return widget

    # ------------------------------------------------------------------
    def _change(self, setting_id: str, value: Any) -> None:
        if self._loading:
            return
        self.pending[setting_id] = value
        self._update_apply()
        if self.on_pending is not None:
            self.on_pending(self.pending)

    def _choice_changed(self, state: SettingState, widget: Gtk.ComboBoxText) -> None:
        if self._loading:
            return
        index = widget.get_active()
        if 0 <= index < len(state.choices):
            self._change(state.id, state.choices[index].value)

    def _color_changed(self, setting_id: str, widget: Gtk.ColorButton) -> None:
        if self._loading:
            return
        rgba = widget.get_rgba()
        self._change(setting_id, rgb_to_color((rgba.red, rgba.green, rgba.blue, rgba.alpha)))

    def _choose_path(self, state: SettingState) -> None:
        paths = pick_file(
            self.window,
            _("Choose wallpaper image"),
            [("Images", ["*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.tif", "*.tiff"])],
        )
        if not paths:
            return
        label = self.path_labels.get(state.id)
        if label is not None:
            label.set_text(str(paths[0]))
        self._change(state.id, str(paths[0]))

    def _update_apply(self) -> None:
        count = len(self.pending)
        self.apply_button.set_sensitive(count > 0)
        self.apply_button.set_label(
            _("Apply changes ({count})").format(count=count) if count else _("Apply changes")
        )

    # ------------------------------------------------------------------
    def apply_pending(self) -> None:
        if not self.pending:
            return
        changes = dict(self.pending)
        states = {state.id: state for state in self.service.settings(self.module)}
        lines = []
        risky = False
        panel_restart = False
        app_restart = False
        for setting_id, value in changes.items():
            state = states.get(setting_id)
            if state is None:
                continue
            if state.definition.risk in (Risk.MEDIUM, Risk.HIGH):
                risky = True
            if state.definition.requires_restart:
                if state.definition.module == "panel":
                    panel_restart = True
                else:
                    app_restart = True
            lines.append(f"• {_(state.definition.label)}: {state.value!r} → {value!r}")
        body = "\n".join(lines)
        if panel_restart:
            body += "\n\n" + _("The panel will be restarted automatically after applying.")
        elif app_restart:
            body += "\n\n" + _("Restart applications to see this change.")
        if risky:
            body += "\n\n" + _(
                "Some changes are marked as medium/high risk. A backup is created first."
            )
        if not confirm(self.window, _("Apply these changes?"), body, destructive=risky):
            return
        try:
            result = self.service.apply(changes, origin="gui")
        except LpcError as exc:
            show_error(self.window, _("Could not apply the changes"), str(exc))
            return
        except Exception as exc:  # pragma: no cover - unexpected backend errors
            show_error(self.window, _("Unexpected error"), str(exc))
            return
        if not result.ok:
            show_error(
                self.window,
                _("The changes were rolled back"),
                result.error or _("Verification failed."),
            )
            self.refresh()
            return
        self.pending.clear()
        self.refresh()
        if self.on_applied:
            self.on_applied()
        if panel_restart:
            try:
                self.service.restart_panel()
            except LpcError as exc:
                show_error(self.window, _("Could not restart the panel"), str(exc))
        elif app_restart:
            show_info(
                self.window,
                _("Restart applications"),
                _("The change is stored; open applications may need to be restarted to use it."),
            )

    def focus_setting(self, setting_id: str) -> None:
        row = self.rows.get(setting_id)
        if row is None:
            return
        row.grab_focus()
        child = row.get_child()
        if child is not None:
            child.grab_focus()
