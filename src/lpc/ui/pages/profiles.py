"""Profiles, backups and change history."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from lpc.core.errors import LpcError  # noqa: E402
from lpc.core.i18n import _  # noqa: E402
from lpc.ui.widgets import (  # noqa: E402
    confirm,
    open_folder,
    page_header,
    pick_file,
    pick_save_path,
    section_title,
    show_error,
    show_info,
)


class ProfilesPage(Gtk.Box):
    def __init__(self, service, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.service = service
        self.window = window

        header = Gtk.Box(spacing=12, margin=18, margin_bottom=8)
        header.pack_start(
            page_header(
                _("Profiles and history"),
                _(
                    "Export/import versioned JSON profiles and restore any backup. Every "
                    "change made by LPC is listed here with its previous and new value."
                ),
            ),
            True,
            True,
            0,
        )
        export = Gtk.Button(label=_("Export profile…"))
        export.connect("clicked", lambda *_: self._export())
        import_button = Gtk.Button(label=_("Import profile…"))
        import_button.connect("clicked", lambda *_: self._import())
        revert = Gtk.Button(label=_("Revert last change"))
        revert.connect("clicked", lambda *_: self._revert_last())
        refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        refresh.connect("clicked", lambda *_: self.refresh())
        header.pack_end(export, False, False, 0)
        header.pack_end(import_button, False, False, 0)
        header.pack_end(revert, False, False, 0)
        header.pack_end(refresh, False, False, 0)
        self.pack_start(header, False, False, 0)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        content.set_margin_top(0)
        self.pack_start(content, True, True, 0)

        folder_row = Gtk.Box(spacing=8)
        folder_row.pack_start(
            Gtk.Label(
                label=_("Backups: {path}").format(path=self.service.backups.root), xalign=0
            ),
            True,
            True,
            0,
        )
        open_button = Gtk.Button(label=_("Open folder"))
        open_button.connect("clicked", lambda *_: open_folder(self.service.backups.root))
        folder_row.pack_end(open_button, False, False, 0)
        content.pack_start(folder_row, False, False, 0)

        content.pack_start(section_title(_("Backups")), False, False, 0)
        self.backup_store = Gtk.ListStore(str, str, str)
        self.backup_view = Gtk.TreeView(model=self.backup_store)
        for title, index, expand in ((_("Created"), 1, False), (_("Reason"), 2, True)):
            column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=index)
            column.set_resizable(True)
            column.set_expand(expand)
            self.backup_view.append_column(column)
        self.backup_view.set_tooltip_text(_("Double-click to restore a backup"))
        self.backup_view.connect("row-activated", lambda *_: self._restore_selected())
        backup_scroll = Gtk.ScrolledWindow()
        backup_scroll.set_min_content_height(150)
        backup_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        backup_scroll.add(self.backup_view)
        content.pack_start(backup_scroll, True, True, 0)

        backup_buttons = Gtk.Box(spacing=8)
        restore = Gtk.Button(label=_("Restore selected"))
        restore.connect("clicked", lambda *_: self._restore_selected())
        delete = Gtk.Button(label=_("Delete selected"))
        delete.connect("clicked", lambda *_: self._delete_selected())
        backup_buttons.pack_start(restore, False, False, 0)
        backup_buttons.pack_start(delete, False, False, 0)
        content.pack_start(backup_buttons, False, False, 0)

        content.pack_start(section_title(_("History")), False, False, 0)
        self.history_store = Gtk.ListStore(str, str, str, str, str)
        self.history_view = Gtk.TreeView(model=self.history_store)
        for title, index, expand in (
            (_("When"), 0, False),
            (_("Kind"), 1, False),
            (_("Setting"), 2, False),
            (_("Previous"), 3, True),
            (_("New"), 4, True),
        ):
            column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=index)
            column.set_resizable(True)
            column.set_expand(expand)
            self.history_view.append_column(column)
        history_scroll = Gtk.ScrolledWindow()
        history_scroll.set_min_content_height(180)
        history_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        history_scroll.add(self.history_view)
        content.pack_start(history_scroll, True, True, 0)

        self.show_all()
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.backup_store.clear()
        for backup in self.service.backups.list():
            self.backup_store.append(
                [backup.id, backup.created.isoformat(timespec="minutes"), backup.reason]
            )
        self.history_store.clear()
        for entry in self.service.history.entries(100):
            self.history_store.append(
                [
                    entry.timestamp.replace("T", " ")[:19],
                    entry.kind,
                    entry.setting_id,
                    "—" if entry.old is None else str(entry.old),
                    "—" if entry.new is None else str(entry.new),
                ]
            )

    def _selected_backup(self) -> str | None:
        _model, tree_iter = self.backup_view.get_selection().get_selected()
        if tree_iter is None:
            return None
        return self.backup_store[tree_iter][0]

    # ------------------------------------------------------------------
    def _export(self) -> None:
        target = pick_save_path(self.window, _("Export profile"), "lpc-profile.json")
        if target is None:
            return
        try:
            path = self.service.export_profile(target)
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not export the profile"), str(exc))
            return
        show_info(self.window, _("Profile exported"), str(path))

    def _import(self) -> None:
        selected = pick_file(
            self.window,
            _("Import profile"),
            [(_("LPC profile"), ["*.json"])],
        )
        if not selected:
            return
        path = Path(selected[0])
        try:
            outcome = self.service.import_profile(path, apply=False)
        except (LpcError, OSError) as exc:
            show_error(self.window, _("Could not read the profile"), str(exc))
            return
        lines = []
        if outcome.plan.issues:
            lines.append(_("Warnings:"))
            lines.extend(f"  • {issue}" for issue in outcome.plan.issues)
        if outcome.plan.values:
            lines.append(_("Changes:"))
            for setting_id, value in list(outcome.plan.values.items())[:30]:
                lines.append(f"  • {setting_id} = {value!r}")
        if not outcome.plan.has_changes:
            show_info(
                self.window,
                _("Nothing to apply"),
                "\n".join(lines) or _("The profile matches the current settings."),
            )
            return
        if not confirm(
            self.window,
            _("Apply this profile?"),
            "\n".join(lines),
        ):
            return
        try:
            applied = self.service.import_profile(path, apply=True)
        except LpcError as exc:
            show_error(self.window, _("Could not apply the profile"), str(exc))
            return
        self.refresh()
        if applied.result and applied.result.ok:
            show_info(
                self.window,
                _("Profile applied"),
                _("{count} setting(s) applied. Backup: {backup}").format(
                    count=len(applied.result.applied), backup=applied.result.backup_id
                ),
            )
        else:
            show_error(
                self.window,
                _("The profile was rolled back"),
                (applied.result.error if applied.result else "") or _("Unknown error"),
            )

    def _restore_selected(self) -> None:
        backup_id = self._selected_backup()
        if not backup_id:
            show_info(self.window, _("Select a backup"), _("Select a backup first."))
            return
        if not confirm(
            self.window,
            _("Restore this backup?"),
            _(
                "The values and files stored in this backup will be restored. The current "
                "values are saved in a new history entry when possible."
            ),
            destructive=True,
        ):
            return
        try:
            backup = self.service.backups.get(backup_id)
            result = self.service.restore_backup(backup_id)
        except LpcError as exc:
            show_error(self.window, _("Could not restore the backup"), str(exc))
            return
        self.refresh()
        if (
            backup
            and "panel" in backup.scopes
            and confirm(
                self.window,
                _("Restart the panel?"),
                _("This backup includes panel settings. Restart xfce4-panel now?"),
            )
        ):
            try:
                self.service.restart_panel()
            except LpcError as exc:
                show_error(self.window, _("Could not restart the panel"), str(exc))
        show_info(
            self.window,
            _("Backup restored"),
            _("{count} setting(s) restored.").format(count=len(result.applied)),
        )

    def _delete_selected(self) -> None:
        backup_id = self._selected_backup()
        if not backup_id:
            return
        if not confirm(
            self.window,
            _("Delete this backup?"),
            _("The backup is removed permanently; this cannot be undone."),
            destructive=True,
        ):
            return
        self.service.backups.delete(backup_id)
        self.refresh()

    def _revert_last(self) -> None:
        if not confirm(
            self.window,
            _("Revert the last change?"),
            _("The values from the last applied backup will be restored."),
        ):
            return
        try:
            result = self.service.revert_last()
        except LpcError as exc:
            show_error(self.window, _("Could not revert"), str(exc))
            return
        self.refresh()
        show_info(
            self.window,
            _("Change reverted"),
            _("{count} setting(s) restored.").format(count=len(result.applied)),
        )

    def focus_setting(self, setting_id: str) -> None:
        return None

    def on_close(self) -> None:
        return None
