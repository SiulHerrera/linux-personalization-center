"""Main window: sidebar navigation, global search and module pages."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from lpc import __app_name__, __version__  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.ui.pages.app_settings import AppSettingsPage  # noqa: E402
from lpc.ui.pages.appearance import AppearancePage  # noqa: E402
from lpc.ui.pages.dashboard import DashboardPage  # noqa: E402
from lpc.ui.pages.fonts import FontsPage  # noqa: E402
from lpc.ui.pages.lock import LockPage  # noqa: E402
from lpc.ui.pages.panel import PanelPage  # noqa: E402
from lpc.ui.pages.profiles import ProfilesPage  # noqa: E402
from lpc.ui.pages.wallpaper import WallpaperPage  # noqa: E402
from lpc.ui.widgets import show_text, status_dot  # noqa: E402

PAGE_CLASSES = {
    "dashboard": DashboardPage,
    "wallpaper": WallpaperPage,
    "appearance": AppearancePage,
    "lock": LockPage,
    "fonts": FontsPage,
    "panel": PanelPage,
    "profiles": ProfilesPage,
}

SIDEBAR_EXTRA = [("settings", _("Settings"), "preferences-system-symbolic")]


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application, service, initial_page: str | None = None):
        super().__init__(application=application, title=__app_name__)
        self.service = service
        self.pages: dict[str, Gtk.Widget] = {}
        self.rows: dict[str, Gtk.ListBoxRow] = {}
        self.search_rows: dict[Gtk.ListBoxRow, tuple[str, str]] = {}
        self.current_page = "dashboard"
        self._searching = False

        width = int(service.config.get("ui.window_width", 1100) or 1100)
        height = int(service.config.get("ui.window_height", 720) or 720)
        self.set_default_size(width, height)
        self.set_icon_name("preferences-desktop")

        header = Gtk.HeaderBar(show_close_button=True)
        header.set_title(__app_name__)
        env = service.environment()
        header.set_subtitle(
            f"{env.desktop or 'Linux'} {env.desktop_version} · {env.session_type.upper()}"
            + (f" · {env.resolution}" if env.resolution else "")
        )
        self.search = Gtk.SearchEntry(placeholder_text=_("Search settings…"))
        self.search.set_width_chars(24)
        self.search.connect("search-changed", lambda *_: self._on_search())
        header.pack_start(self.search)

        menu_button = Gtk.MenuButton()
        menu_button.set_image(
            Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON)
        )
        menu_button.set_tooltip_text(_("Menu"))
        popover = Gtk.Popover()
        menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin=6)
        for label, callback in (
            (_("Refresh current page"), lambda *_: self.refresh_current()),
            (_("Export capabilities"), lambda *_: self._export_capabilities()),
            (_("Show logs"), lambda *_: self._show_logs()),
            (_("About LPC"), lambda *_: self._about()),
        ):
            button = Gtk.ModelButton(text=label)
            button.connect("clicked", callback)
            menu_box.pack_start(button, False, False, 0)
        popover.add(menu_box)
        menu_box.show_all()
        menu_button.set_popover(popover)
        header.pack_end(menu_button)
        self.set_titlebar(header)

        layout = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.sidebar = Gtk.ListBox()
        self.sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.sidebar.set_size_request(218, -1)
        self.sidebar.get_style_context().add_class("lpc-sidebar")
        self.sidebar.connect("row-selected", self._row_selected)
        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar_scroll.add(self.sidebar)
        layout.pack_start(sidebar_scroll, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        layout.pack_start(self.stack, True, True, 0)
        self.add(layout)

        self._build_pages()
        self._build_sidebar()
        self._build_search_page()

        last = initial_page or str(service.config.get("ui.last_page", "dashboard") or "dashboard")
        self.select_page(last if last in self.rows else "dashboard")
        self.connect("destroy", self._on_destroy)

        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)
        accel.connect(Gdk.keyval_from_name("f"), Gdk.ModifierType.CONTROL_MASK, 0, self._focus_search)
        accel.connect(Gdk.keyval_from_name("q"), Gdk.ModifierType.CONTROL_MASK, 0, self._quit)
        accel.connect(Gdk.keyval_from_name("F5"), 0, 0, self._refresh_accel)

        self.show_all()

    # ------------------------------------------------------------------
    def _build_pages(self) -> None:
        # Pages are created lazily: the fonts page enumerates thousands of
        # families and the 2010-era CPU in the reference machine notices it.
        self._ensure_page("dashboard")

    def _ensure_page(self, module_id: str):
        if module_id in self.pages:
            return self.pages[module_id]
        page: Gtk.Widget
        if module_id == "settings":
            page = AppSettingsPage(self.service, self)
        else:
            page_class = PAGE_CLASSES.get(module_id)
            if page_class is None:
                return None
            page = page_class(self.service, self)
        self.pages[module_id] = page
        self.stack.add_named(page, module_id)
        return page

    def _build_sidebar(self) -> None:
        for module in self.service.modules():
            if module.id not in PAGE_CLASSES:
                continue
            self._add_sidebar_row(module.id, _(module.label), module.icon)
        for module_id, label, icon in SIDEBAR_EXTRA:
            self._add_sidebar_row(module_id, label, icon)

    def _add_sidebar_row(self, module_id, label_text, icon_name) -> None:
        row = Gtk.ListBoxRow()
        box = Gtk.Box(spacing=10, margin=9, margin_start=12, margin_end=12)
        icon = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        text = Gtk.Label(label=label_text, xalign=0)
        box.pack_start(icon, False, False, 0)
        box.pack_start(text, True, True, 0)
        row.add(box)
        row.set_tooltip_text(label_text)
        self.sidebar.add(row)
        self.rows[module_id] = row

    def _build_search_page(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=18)
        self.search_title = Gtk.Label(xalign=0)
        self.search_title.get_style_context().add_class("lpc-title")
        box.pack_start(self.search_title, False, False, 0)
        self.search_list = Gtk.ListBox()
        self.search_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.search_list.connect("row-activated", self._search_activated)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.add(self.search_list)
        box.pack_start(scrolled, True, True, 0)
        self.stack.add_named(box, "search")

    def _on_search(self) -> None:
        text = self.search.get_text().strip().casefold()
        if not text:
            if self._searching:
                self._searching = False
                self.select_page(self.current_page)
            return
        states = self.service.settings()
        modules = {module.id: module for module in self.service.modules()}
        matches = []
        for state in states:
            definition = state.definition
            haystack = " ".join(
                (
                    definition.id,
                    definition.label,
                    definition.description,
                    modules[definition.module].label if definition.module in modules else "",
                )
            ).casefold()
            if text in haystack:
                matches.append(state)
        for child in self.search_list.get_children():
            self.search_list.remove(child)
        self.search_title.set_text(
            _("Search results ({count})").format(count=len(matches))
            if matches
            else _("No settings match “{text}”").format(text=self.search.get_text())
        )
        for state in matches[:80]:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(spacing=10, margin=8)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            title = Gtk.Label(xalign=0)
            title.set_markup(
                f"<b>{GLib.markup_escape_text(_(state.definition.label))}</b>"
            )
            module_label = (
                modules[state.definition.module].label
                if state.definition.module in modules
                else state.definition.module
            )
            subtitle = Gtk.Label(
                label=f"{_(module_label)} · {state.definition.id}",
                xalign=0,
            )
            subtitle.get_style_context().add_class("lpc-muted")
            text_box.pack_start(title, False, False, 0)
            text_box.pack_start(subtitle, False, False, 0)
            box.pack_start(text_box, True, True, 0)
            box.pack_end(status_dot(state.support), False, False, 0)
            row.add(box)
            self.search_rows[row] = (state.definition.module, state.id)
            self.search_list.add(row)
        self.search_list.show_all()
        self._searching = True
        self.stack.set_visible_child_name("search")

    def _search_activated(self, _listbox, row) -> None:
        module, setting_id = self.search_rows.get(row, ("", ""))
        self.search.set_text("")
        self._searching = False
        if module in self.rows:
            self.select_page(module)
            page = self.pages.get(module)
            if page is not None and hasattr(page, "focus_setting"):
                page.focus_setting(setting_id)

    # ------------------------------------------------------------------
    def _row_selected(self, _listbox, row) -> None:
        if row is None:
            return
        for module_id, candidate in self.rows.items():
            if candidate is row:
                self.select_page(module_id)
                return

    def select_page(self, module_id: str) -> None:
        if module_id not in self.rows:
            return
        if self._ensure_page(module_id) is None:
            return
        self.current_page = module_id
        self.stack.set_visible_child_name(module_id)
        row = self.rows.get(module_id)
        if row is not None and self.sidebar.get_selected_row() is not row:
            self.sidebar.select_row(row)
        self.service.config.set("ui.last_page", module_id)

    def refresh_current(self) -> None:
        page = self.pages.get(self.current_page)
        if page is not None and hasattr(page, "refresh"):
            page.refresh()

    def on_settings_applied(self) -> None:
        dashboard = self.pages.get("dashboard")
        if dashboard is not None:
            dashboard.refresh()

    # ------------------------------------------------------------------
    def _show_logs(self) -> None:
        show_text(self, _("Logs"), self.service.logs(400))

    def _export_capabilities(self) -> None:
        page = self._ensure_page("dashboard")
        if page is not None and hasattr(page, "export_capabilities"):
            page.export_capabilities()

    def _about(self) -> None:
        dialog = Gtk.AboutDialog(transient_for=self, modal=True)
        dialog.set_program_name(__app_name__)
        dialog.set_version(__version__)
        dialog.set_comments(
            _("Native, modular and reversible Linux desktop personalization.")
        )
        dialog.set_license_type(Gtk.License.MIT_X11)
        dialog.set_authors(["LPC contributors"])
        dialog.set_logo_icon_name("preferences-desktop")
        dialog.run()
        dialog.destroy()

    def _focus_search(self, *_args) -> bool:
        self.search.grab_focus()
        return True

    def _refresh_accel(self, *_args) -> bool:
        self.refresh_current()
        return True

    def _quit(self, *_args) -> bool:
        self.close()
        return True

    def _on_destroy(self, *_args) -> None:
        width, height = self.get_size()
        self.service.config.update(
            {"ui.window_width": width, "ui.window_height": height}, save=True
        )
        for page in self.pages.values():
            hook = getattr(page, "on_close", None)
            if callable(hook):
                hook()
        self.service.close()
