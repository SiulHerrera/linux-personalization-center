"""Fonts page: system families with preview and user font management."""

from __future__ import annotations

import subprocess
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango  # noqa: E402

from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.ui.widgets import confirm, page_header, pick_file, show_error, show_info  # noqa: E402

SAMPLE = "Aa Bb Cc 0123 — El veloz murciélago hindú"


class FontsPage(Gtk.Box):
    def __init__(self, service, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.service = service
        self.window = window
        self.families: list[str] = []
        self._filter_text = ""

        header = Gtk.Box(spacing=12, margin=18, margin_bottom=8)
        header.pack_start(
            page_header(
                _("Fonts"),
                _(
                    "Preview installed font families and install or remove your own fonts. "
                    "Only fonts in your user directories can be removed."
                ),
            ),
            True,
            True,
            0,
        )
        refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        refresh.set_tooltip_text(_("Refresh fonts"))
        refresh.connect("clicked", lambda *_: self.refresh())
        header.pack_end(refresh, False, False, 0)
        self.pack_start(header, False, False, 0)

        self.search = Gtk.SearchEntry(placeholder_text=_("Filter families…"))
        self.search.set_margin_start(18)
        self.search.set_margin_end(18)
        self.search.connect("search-changed", lambda *_: self._apply_filter())
        self.pack_start(self.search, False, False, 6)

        paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        paned.set_margin_start(18)
        paned.set_margin_end(18)
        paned.set_margin_bottom(18)

        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        family_frame = Gtk.Frame(label=_("Installed font families"))
        self.family_store = Gtk.ListStore(str)
        self.family_filter = self.family_store.filter_new()
        self.family_filter.set_visible_func(self._visible)
        self.family_view = Gtk.TreeView(model=self.family_filter, headers_visible=False)
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn(_("Family"), renderer, text=0)
        self.family_view.append_column(column)
        selection = self.family_view.get_selection()
        selection.connect("changed", lambda *_: self._family_selected())
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(self.family_view)
        family_frame.add(scrolled)
        top.pack_start(family_frame, True, True, 0)

        preview_frame = Gtk.Frame(label=_("Preview"))
        preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=10)
        self.family_name = Gtk.Label(label=_("Select a family"), xalign=0)
        self.family_name.get_style_context().add_class("lpc-title")
        preview_box.pack_start(self.family_name, False, False, 0)
        self.samples: list[Gtk.Label] = []
        for _size in (22, 14, 10):
            label = Gtk.Label(label=SAMPLE, xalign=0)
            label.set_line_wrap(True)
            self.samples.append(label)
            preview_box.pack_start(label, False, False, 0)
        preview_frame.add(preview_box)
        top.pack_start(preview_frame, False, False, 0)
        paned.pack1(top, True, False)

        user_frame = Gtk.Frame(label=_("Your fonts"))
        user_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=8)
        self.user_store = Gtk.ListStore(str, str, str, str)
        self.user_view = Gtk.TreeView(model=self.user_store)
        for title, index in ((_("Family"), 0), (_("Style"), 1), (_("File"), 2)):
            column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=index)
            column.set_resizable(True)
            self.user_view.append_column(column)
        user_scroll = Gtk.ScrolledWindow()
        user_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        user_scroll.add(self.user_view)
        user_box.pack_start(user_scroll, True, True, 0)

        buttons = Gtk.Box(spacing=8)
        install = Gtk.Button(label=_("Install font files…"))
        install.connect("clicked", lambda *_: self._install())
        remove = Gtk.Button(label=_("Remove selected"))
        remove.connect("clicked", lambda *_: self._remove())
        self.manager_button = Gtk.Button(label=_("Open font manager"))
        self.manager_button.connect("clicked", lambda *_: self._open_manager())
        command = self.service.assets.font_manager_command()
        if not command:
            self.manager_button.set_sensitive(False)
            self.manager_button.set_tooltip_text(
                _("No font manager is installed on this system.")
            )
        buttons.pack_start(install, False, False, 0)
        buttons.pack_start(remove, False, False, 0)
        buttons.pack_end(self.manager_button, False, False, 0)
        user_box.pack_start(buttons, False, False, 0)
        user_frame.add(user_box)
        paned.pack2(user_frame, True, False)
        self.pack_start(paned, True, True, 0)

        self.show_all()
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.families = list(getattr(self.service.adapter, "list_font_families", lambda: [])())
        self.family_store.clear()
        for family in self.families:
            self.family_store.append([family])
        if not self.families:
            self.family_name.set_text(_("No fonts detected (fontconfig unavailable?)"))
        self.user_store.clear()
        try:
            for entry in self.service.assets.list_user_fonts():
                self.user_store.append([entry.family, entry.style, str(entry.path), str(entry.path)])
        except LpcError as exc:
            show_error(self.window, _("Could not list your fonts"), str(exc))
        if len(self.family_filter) and self.family_view.get_selection().get_selected()[1] is None:
            first = self.family_filter.get_iter_first()
            if first is not None:
                self.family_view.get_selection().select_iter(first)

    def _visible(self, model, tree_iter, _data=None) -> bool:
        if not self._filter_text:
            return True
        value = model[tree_iter][0] or ""
        return self._filter_text in value.casefold()

    def _apply_filter(self) -> None:
        self._filter_text = self.search.get_text().strip().casefold()
        self.family_filter.refilter()

    def _family_selected(self) -> None:
        model, tree_iter = self.family_view.get_selection().get_selected()
        if tree_iter is None:
            return
        family = model[tree_iter][0]
        self.family_name.set_text(family)
        for size, label in zip((22, 14, 10), self.samples, strict=True):
            description = Pango.FontDescription()
            description.set_family(family)
            description.set_size(size * Pango.SCALE)
            label.override_font(description)

    def _install(self) -> None:
        selected = pick_file(
            self.window,
            _("Install fonts"),
            [(_("Font files"), ["*.ttf", "*.otf", "*.ttc", "*.otc"])],
            multiple=True,
        )
        if not selected:
            return
        if not confirm(
            self.window,
            _("Install {count} font file(s)?").format(count=len(selected)),
            _("They will be copied to ~/.local/share/fonts/lpc and the font cache refreshed."),
        ):
            return
        try:
            self.service.assets.install_fonts(selected)
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not install the fonts"), str(exc))
            return
        self.refresh()
        show_info(self.window, _("Fonts installed"), _("The new families are now available."))

    def _remove(self) -> None:
        model, tree_iter = self.user_view.get_selection().get_selected()
        if tree_iter is None:
            show_info(self.window, _("Select a font"), _("Select one of your fonts first."))
            return
        path = Path(model[tree_iter][2])
        if not confirm(
            self.window,
            _("Remove {name}?").format(name=path.name),
            _("Only user fonts are removed. A backup is kept so the change can be reverted."),
            destructive=True,
        ):
            return
        try:
            self.service.assets.remove_font(path)
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not remove the font"), str(exc))
            return
        self.refresh()

    def _open_manager(self) -> None:
        command = self.service.assets.font_manager_command()
        if not command:
            return
        try:
            subprocess.Popen([command])
        except OSError as exc:
            show_error(self.window, _("Could not open the font manager"), str(exc))

    def focus_setting(self, setting_id: str) -> None:
        self.search.grab_focus()

    def on_close(self) -> None:
        return None
