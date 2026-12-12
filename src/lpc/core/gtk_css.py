"""Managed GTK 3 CSS block for the XFCE panel background.

The user's ``gtk.css`` may force ``.xfce4-panel.panel { background-color: ... }``
which overrides Xfconf's ``background-rgba``. LPC therefore appends one clearly
marked block at the end of gtk.css (later rules win) and records it in the
backup. Removing/reverting restores the original file byte-for-byte.
"""

from __future__ import annotations

import os
import re
import tempfile
from contextlib import suppress
from pathlib import Path

from lpc.core import paths
from lpc.core.model import color_to_rgb

BEGIN = "/* LPC panel color begin */"
END = "/* LPC panel color end */"
_BLOCK_RE = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\s*", re.DOTALL)
_COLOR_RE = re.compile(
    re.escape(BEGIN) + r".*?color:\s*(#[0-9a-fA-F]{6,8}).*?" + re.escape(END),
    re.DOTALL,
)
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")


def gtk_css_path() -> Path:
    return paths.xdg_config_home() / "gtk-3.0" / "gtk.css"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = 0o644
    with suppress(OSError):
        mode = path.stat().st_mode & 0o777
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp_name)
        raise


def _css_color(color: str) -> str:
    r, g, b, a = color_to_rgb(color)
    return f"rgba({round(r * 255)}, {round(g * 255)}, {round(b * 255)}, {a:.3f})"


def _block(color: str) -> str:
    css_color = _css_color(color)
    return (
        f"{BEGIN}\n"
        f"/* color: {color} */\n"
        ".xfce4-panel.panel,\n"
        ".xfce4-panel.panel button.flat,\n"
        ".xfce4-panel.panel button.sidebar-button {\n"
        f"    background-color: {css_color};\n"
        "    background-image: none;\n"
        "}\n"
        f"{END}\n"
    )


def panel_color_from_css() -> str | None:
    try:
        content = gtk_css_path().read_text(encoding="utf-8")
    except OSError:
        return None
    match = _COLOR_RE.search(content)
    return match.group(1).lower() if match else None


def apply_panel_color(color: str) -> None:
    color = color.strip().lower()
    if not _HEX_RE.match(color):
        raise ValueError(f"panel color must look like #rrggbb, got {color!r}")
    path = gtk_css_path()
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        content = ""
    content = _BLOCK_RE.sub("", content).rstrip()
    if content:
        content += "\n\n"
    _atomic_write(path, content + _block(color))


def remove_panel_color() -> None:
    path = gtk_css_path()
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return
    updated = _BLOCK_RE.sub("", content).rstrip()
    if updated != content.rstrip():
        _atomic_write(path, updated + ("\n" if updated else ""))
