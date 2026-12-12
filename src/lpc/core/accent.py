"""Experimental GTK 3 accent color via a managed CSS override.

XFCE 4.18 has no accent-color API. LPC writes ``~/.config/gtk-3.0/lpc-accent.css``
and inserts a single ``@import`` line at the top of the user's ``gtk.css``.
Both files are backed up; removing the accent restores the original CSS.
This only affects GTK 3 applications (not Xfwm4/Qt) and needs app restarts.
"""

from __future__ import annotations

import os
import re
import tempfile
from contextlib import suppress
from pathlib import Path

from lpc.core import paths
from lpc.core.errors import AssetError
from lpc.core.logs import get_logger

log = get_logger("accent")

IMPORT_LINE = '@import url("lpc-accent.css");'
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp_name)
        raise


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def foreground_for(color: str) -> str:
    return "#000000" if _luminance(color) > 0.45 else "#ffffff"


def accent_css(color: str) -> str:
    fg = foreground_for(color)
    return (
        "/* Managed by Linux Personalization Center — do not edit. */\n"
        f"@define-color accent_color {color};\n"
        f"@define-color accent_bg_color {color};\n"
        f"@define-color theme_selected_bg_color {color};\n"
        f"@define-color theme_selected_fg_color {fg};\n"
    )


class AccentManager:
    def __init__(self, service):
        self.service = service

    @property
    def gtk_dir(self) -> Path:
        return paths.xdg_config_home() / "gtk-3.0"

    @property
    def gtk_css(self) -> Path:
        return self.gtk_dir / "gtk.css"

    @property
    def accent_css_path(self) -> Path:
        return self.gtk_dir / "lpc-accent.css"

    def applied(self) -> bool:
        try:
            content = self.gtk_css.read_text(encoding="utf-8")
        except OSError:
            return False
        return IMPORT_LINE in content and self.accent_css_path.is_file()

    def apply(self, color: str) -> str:
        color = color.strip().lower()
        if not _COLOR_RE.match(color):
            raise AssetError("accent color must look like #rrggbb")
        gtk_css = self.gtk_css
        accent = self.accent_css_path
        old_color = self.service.config.get("appearance.accent_color", "")
        existing = [path for path in (gtk_css, accent) if path.exists()]
        new_paths = [path for path in (gtk_css, accent) if not path.exists()]
        backup = self.service.backups.create(
            "Apply GTK 3 accent color",
            files=existing,
            created_paths=new_paths,
            setting_ids=["appearance.accent"],
            scopes=["themes"],
        )
        try:
            _atomic_write(accent, accent_css(color))
            content = gtk_css.read_text(encoding="utf-8") if gtk_css.exists() else ""
            if IMPORT_LINE not in content:
                _atomic_write(gtk_css, IMPORT_LINE + "\n" + content)
        except Exception:
            self.service.backups.restore(backup.id)
            raise
        self.service.config.update(
            {"appearance.accent_enabled": True, "appearance.accent_color": color}
        )
        self.service.history.append(
            "apply",
            "appearance.accent",
            old_color,
            color,
            module="appearance",
            backup_id=backup.id,
            origin="gui",
        )
        log.info("Accent color applied: %s", color)
        return backup.id

    def remove(self) -> str | None:
        gtk_css = self.gtk_css
        accent = self.accent_css_path
        has_import = False
        if gtk_css.exists():
            try:
                has_import = IMPORT_LINE in gtk_css.read_text(encoding="utf-8")
            except OSError:
                has_import = False
        if not has_import and not accent.exists():
            return None
        existing = [path for path in (gtk_css, accent) if path.exists()]
        backup = self.service.backups.create(
            "Remove GTK 3 accent color",
            files=existing,
            setting_ids=["appearance.accent"],
            scopes=["themes"],
        )
        try:
            if gtk_css.exists():
                lines = gtk_css.read_text(encoding="utf-8").splitlines()
                filtered = [line for line in lines if line.strip() != IMPORT_LINE]
                _atomic_write(gtk_css, "\n".join(filtered) + ("\n" if filtered else ""))
            if accent.exists():
                accent.unlink()
        except Exception:
            self.service.backups.restore(backup.id)
            raise
        self.service.config.update({"appearance.accent_enabled": False})
        self.service.history.append(
            "remove",
            "appearance.accent",
            self.service.config.get("appearance.accent_color", ""),
            None,
            module="appearance",
            backup_id=backup.id,
            origin="gui",
        )
        return backup.id
