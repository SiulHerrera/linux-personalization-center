"""Reusable GTK 3 widgets and dialogs."""

from __future__ import annotations

from contextlib import suppress
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402

from lpc.core.i18n import _  # noqa: E402
from lpc.core.model import SettingState, Support  # noqa: E402

_CSS = b"""
.lpc-title { font-weight: bold; font-size: 120%; }
.lpc-subtitle { opacity: 0.72; }
.lpc-muted { opacity: 0.68; font-size: 90%; }
.lpc-section-title { font-weight: bold; font-size: 105%; margin-top: 6px; }
.lpc-badge-supported { color: #2e9e5b; font-weight: bold; font-size: 85%; }
.lpc-badge-partial { color: #c47f00; font-weight: bold; font-size: 85%; }
.lpc-badge-unsupported { color: #c01c28; font-weight: bold; font-size: 85%; }
.lpc-dot-supported { color: #2e9e5b; font-size: 75%; }
.lpc-dot-partial { color: #c47f00; font-size: 75%; }
.lpc-dot-unsupported { color: #c01c28; font-size: 75%; }
.lpc-sidebar { background-color: alpha(@theme_fg_color, 0.05); }
.lpc-card { border: 1px solid alpha(@theme_fg_color, 0.15); border-radius: 8px; padding: 12px; }
.lpc-danger { color: #c01c28; }
"""


def install_css() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(_CSS)
    screen = Gdk.Screen.get_default()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )


def badge(support: Support) -> Gtk.Label:
    label = Gtk.Label(label=_(support.label))
    css = {
        Support.SUPPORTED: "lpc-badge-supported",
        Support.PARTIAL: "lpc-badge-partial",
        Support.UNSUPPORTED: "lpc-badge-unsupported",
    }[support]
    label.get_style_context().add_class(css)
    return label


def status_dot(support: Support) -> Gtk.Label:
    """A compact status indicator; the full label lives in the tooltip."""
    label = Gtk.Label(label="●", valign=Gtk.Align.CENTER)
    label.get_style_context().add_class(f"lpc-dot-{support.value}")
    label.set_tooltip_text(_(support.label))
    return label


def state_tooltip(state: SettingState) -> str:
    if state.reason:
        return state.reason
    return state.definition.description


def _dialog(parent, message_type, title, body, buttons) -> int:
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        destroy_with_parent=True,
        message_type=message_type,
        buttons=buttons,
        text=title,
    )
    dialog.format_secondary_text(body)
    response = dialog.run()
    dialog.destroy()
    return response


def confirm(parent, title: str, body: str, destructive: bool = False) -> bool:
    message_type = Gtk.MessageType.WARNING if destructive else Gtk.MessageType.QUESTION
    return _dialog(parent, message_type, title, body, Gtk.ButtonsType.OK_CANCEL) == Gtk.ResponseType.OK


def show_error(parent, title: str, body: str = "") -> None:
    _dialog(parent, Gtk.MessageType.ERROR, title, body, Gtk.ButtonsType.CLOSE)


def show_info(parent, title: str, body: str = "") -> None:
    _dialog(parent, Gtk.MessageType.INFO, title, body, Gtk.ButtonsType.CLOSE)


def show_text(parent, title: str, content: str) -> None:
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_default_size(760, 520)
    dialog.add_button(_("Close"), Gtk.ResponseType.CLOSE)
    view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    view.get_buffer().set_text(content)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.add(view)
    dialog.get_content_area().add(scroll)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def _file_filter(name: str, patterns: list[str]) -> Gtk.FileFilter:
    filt = Gtk.FileFilter()
    filt.set_name(name)
    for pattern in patterns:
        filt.add_pattern(pattern)
    return filt


def pick_file(
    parent,
    title: str,
    patterns: list[tuple[str, list[str]]] | None = None,
    multiple: bool = False,
    folder: bool = False,
) -> list[Path]:
    action = Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN
    chooser = Gtk.FileChooserNative(
        title=title,
        transient_for=parent,
        action=action,
        accept_label=_("Open"),
        cancel_label=_("Cancel"),
    )
    if multiple and not folder:
        chooser.set_select_multiple(True)
    for name, globs in patterns or []:
        chooser.add_filter(_file_filter(name, globs))
    response = chooser.run()
    result: list[Path] = []
    if response == Gtk.ResponseType.ACCEPT:
        if multiple and not folder:
            result = [Path(item) for item in chooser.get_filenames()]
        else:
            filename = chooser.get_filename()
            if filename:
                result = [Path(filename)]
    chooser.destroy()
    return result


def pick_save_path(parent, title: str, default_name: str = "lpc-profile.json") -> Path | None:
    chooser = Gtk.FileChooserNative(
        title=title,
        transient_for=parent,
        action=Gtk.FileChooserAction.SAVE,
        accept_label=_("Save"),
        cancel_label=_("Cancel"),
    )
    chooser.set_current_name(default_name)
    chooser.set_do_overwrite_confirmation(True)
    response = chooser.run()
    filename = chooser.get_filename() if response == Gtk.ResponseType.ACCEPT else None
    chooser.destroy()
    return Path(filename) if filename else None


def section_title(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0)
    label.get_style_context().add_class("lpc-section-title")
    return label


def page_header(title: str, subtitle: str = "") -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    title_label = Gtk.Label(label=title, xalign=0)
    title_label.get_style_context().add_class("lpc-title")
    box.add(title_label)
    if subtitle:
        subtitle_label = Gtk.Label(label=subtitle, xalign=0)
        subtitle_label.set_line_wrap(True)
        subtitle_label.get_style_context().add_class("lpc-subtitle")
        box.add(subtitle_label)
    return box


def open_folder(path: Path) -> None:
    with suppress(Exception):
        Gio.AppInfo.launch_default_for_uri(path.expanduser().resolve().as_uri(), None)
