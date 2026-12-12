"""XFCE 4.18 adapter (verified against Debian 12 / X11).

Writes are performed through ``org.xfce.Xfconf`` and then read back. The
wallpaper path is verified against the ``XFDESKTOP_IMAGE_FILE_0`` root window
property, so "applied" means the desktop actually changed. Structural panel
changes are written but require an explicit panel restart.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from typing import Any

from gi.repository import GLib

from lpc.adapters.base import BaseAdapter, pseudo_state
from lpc.core import paths
from lpc.core.errors import AdapterError
from lpc.core.gtk_css import apply_panel_color, gtk_css_path, panel_color_from_css
from lpc.core.logs import get_logger
from lpc.core.model import (
    Choice,
    Kind,
    ModuleInfo,
    Risk,
    SettingDef,
    SettingState,
    Support,
    XfconfRef,
    color_to_rgb,
    rgb_to_color,
)
from lpc.core.xfconf import XfconfClient, XfValue, variant_from

log = get_logger("xfce")

CH_DESKTOP = "xfce4-desktop"
CH_PANEL = "xfce4-panel"
CH_XSETTINGS = "xsettings"
CH_XFWM4 = "xfwm4"
CH_XFPM = "xfce4-power-manager"

_IMAGE_STYLES = (
    Choice(5, "Fill (zoom)"),
    Choice(4, "Fit (scaled)"),
    Choice(3, "Stretch"),
    Choice(2, "Tile"),
    Choice(1, "Center"),
    Choice(0, "None"),
)

_COLOR_STYLES = (
    Choice(0, "Solid color"),
    Choice(1, "Horizontal gradient"),
    Choice(2, "Vertical gradient"),
)

_SIDES = (
    Choice("top", "Top"),
    Choice("bottom", "Bottom"),
    Choice("left", "Left"),
    Choice("right", "Right"),
)

_AUTOHIDE = (
    Choice(0, "Never"),
    Choice(1, "Intelligently"),
    Choice(2, "Always"),
)

_LOCK_MINUTES = (
    Choice(None, "System default"),
    Choice(1, "1 minute"),
    Choice(2, "2 minutes"),
    Choice(5, "5 minutes"),
    Choice(10, "10 minutes"),
    Choice(15, "15 minutes"),
    Choice(30, "30 minutes"),
    Choice(60, "60 minutes"),
)


def _run(command: list[str], timeout: float = 3.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def parse_panel_position(text: str, mode: int = 0) -> str:
    match = re.search(r"p=(\d+)", text or "")
    if not match:
        return "bottom" if mode == 0 else "left"
    position = int(match.group(1))
    if position in (1, 2, 3):
        return "top"
    if position in (7, 8, 9):
        return "bottom"
    if position == 4:
        return "left"
    if position == 6:
        return "right"
    if position == 5:
        return "left" if mode == 1 else "bottom"
    if position == 11:
        return "left"
    return "bottom"


def panel_position_string(side: str, width: int, height: int, size: int) -> tuple[str, int]:
    center_x, center_y = width // 2, height // 2
    if side == "top":
        return f"p=2;x={center_x};y=0", 0
    if side == "bottom":
        return f"p=8;x={center_x};y={max(0, height - size)}", 0
    if side == "left":
        return f"p=4;x=0;y={center_y}", 1
    if side == "right":
        return f"p=6;x={max(0, width - size)};y={center_y}", 1
    raise ValueError(f"unknown panel side: {side}")


def _hex_from_16bit(values: list[int]) -> str:
    channels = [max(0, min(65535, int(v))) / 65535.0 for v in values[:4]]
    while len(channels) < 4:
        channels.append(1.0)
    return rgb_to_color(tuple(channels))  # type: ignore[arg-type]


def _hex_from_doubles(values: list[float]) -> str:
    channels = [max(0.0, min(1.0, float(v))) for v in values[:4]]
    while len(channels) < 4:
        channels.append(1.0)
    return rgb_to_color(tuple(channels))  # type: ignore[arg-type]


class XfceAdapter(BaseAdapter):
    id = "xfce"
    name = "XFCE"
    writable = True

    def __init__(
        self,
        client: XfconfClient | None = None,
        env=None,
        dry_run: bool = False,
        reload_enabled: bool = True,
    ):
        super().__init__(env=env, dry_run=dry_run)
        self.client = client or XfconfClient()
        self.reload_enabled = reload_enabled
        self._monitor_cache: str | None = None
        self._panel_cache: int | None = None
        self._font_cache: list[str] | None = None

    # ------------------------------------------------------------------
    # Channel helpers
    # ------------------------------------------------------------------
    def _all(self, channel: str) -> dict[str, XfValue]:
        try:
            return self.client.get_all(channel)
        except AdapterError:
            return {}

    def _desktop_keys(self) -> list[str]:
        return list(self._all(CH_DESKTOP).keys())

    def _monitor_key(self) -> str:
        if self._monitor_cache:
            return self._monitor_cache
        output = None
        proc = _run(["xrandr", "--query"])
        if proc and proc.returncode == 0:
            match = re.search(r"^(\S+) connected primary", proc.stdout, re.M)
            if not match:
                match = re.search(r"^(\S+) connected", proc.stdout, re.M)
            if match:
                output = match.group(1)
        key = f"monitor{output}" if output else "monitor0"
        keys = self._desktop_keys()
        if not any(k.startswith(f"/backdrop/screen0/{key}/") for k in keys) and any(
            k.startswith("/backdrop/screen0/monitor0/") for k in keys
        ):
            key = "monitor0"
        self._monitor_cache = key
        return key

    def _workspace_indexes(self) -> list[int]:
        base = f"/backdrop/screen0/{self._monitor_key()}"
        found = {
            int(match.group(1))
            for key in self._desktop_keys()
            if (match := re.match(rf"{re.escape(base)}/workspace(\d+)/", key))
        }
        return sorted(found) or [0]

    def _panel_id(self) -> int | None:
        if self._panel_cache is not None:
            return self._panel_cache or None
        ids = []
        for key in self._all(CH_PANEL):
            match = re.match(r"^/panels/panel-(\d+)/", key)
            if match:
                ids.append(int(match.group(1)))
        self._panel_cache = min(ids) if ids else 0
        return min(ids) if ids else None

    def _panel_prop(self, name: str) -> str:
        return f"/panels/panel-{self._panel_id()}/{name}"

    def _screen_size(self) -> tuple[int, int]:
        proc = _run(["xrandr", "--query"])
        if proc and proc.returncode == 0:
            match = re.search(r"current\s+(\d+)\s*x\s*(\d+)", proc.stdout)
            if match:
                return int(match.group(1)), int(match.group(2))
        return 1920, 1080

    def _dpms_disabled(self) -> bool:
        proc = _run(["xset", "q"])
        return bool(proc and "DPMS is Disabled" in proc.stdout)

    def _xfpm_available(self) -> bool:
        return bool(shutil.which("xfce4-power-manager")) or bool(self._all(CH_XFPM))

    # ------------------------------------------------------------------
    # Reading / decoding
    # ------------------------------------------------------------------
    def _read(self, ref: XfconfRef) -> tuple[Any, bool]:
        try:
            value = self.client.get(ref.channel, ref.property)
        except AdapterError:
            return None, False
        return self._decode(ref, value), True

    def _decode(self, ref: XfconfRef, value: XfValue) -> Any:
        if ref.encoding == "color_u16":
            return _hex_from_16bit(list(value.value))
        if ref.encoding == "color_rgba":
            return _hex_from_doubles(list(value.value))
        if ref.encoding == "panel_position":
            mode = 0
            with suppress(AdapterError):
                mode = int(self.client.get(CH_PANEL, self._panel_prop("mode")).value)
            return parse_panel_position(str(value.value), mode)
        raw = value.value
        if ref.type == "b":
            return bool(raw)
        if ref.type in ("i", "u", "x", "t"):
            return int(raw)
        if ref.type == "d":
            return float(raw)
        return raw

    def _read_first(self, refs: Iterable[XfconfRef], default: Any = None) -> Any:
        for ref in refs:
            value, existed = self._read(ref)
            if existed and value is not None:
                return value
        return default

    # ------------------------------------------------------------------
    # Encoding / writing
    # ------------------------------------------------------------------
    def _encode(self, ref: XfconfRef, value: Any) -> GLib.Variant | None:
        if value is None:
            return None
        if ref.encoding == "color_u16":
            channels = color_to_rgb(str(value))
            return GLib.Variant(
                "av", [GLib.Variant("u", round(channel * 65535)) for channel in channels]
            )
        if ref.encoding == "color_rgba":
            channels = color_to_rgb(str(value))
            return GLib.Variant("av", [GLib.Variant("d", channel) for channel in channels])
        if ref.type == "u":
            return GLib.Variant("u", int(value))
        if ref.type == "i":
            return GLib.Variant("i", int(value))
        if ref.type == "d":
            return GLib.Variant("d", float(value))
        if ref.type == "b":
            return GLib.Variant("b", bool(value))
        if ref.type in ("s", "o"):
            return GLib.Variant("s", str(value))
        return variant_from(ref.type, value)

    def _write_refs(self, refs: Iterable[XfconfRef], value: Any) -> None:
        if self.dry_run:
            return
        for ref in refs:
            variant = self._encode(ref, value)
            if variant is None:
                with suppress(AdapterError):
                    self.client.reset(ref.channel, ref.property, False)
            else:
                self.client.set(ref.channel, ref.property, variant)

    def _write_explicit(self, writes: Iterable[tuple[XfconfRef, GLib.Variant | None]]) -> None:
        if self.dry_run:
            return
        for ref, variant in writes:
            if variant is None:
                with suppress(AdapterError):
                    self.client.reset(ref.channel, ref.property, False)
            else:
                self.client.set(ref.channel, ref.property, variant)

    # ------------------------------------------------------------------
    # Asset enumeration
    # ------------------------------------------------------------------
    def _theme_dirs(self) -> list[Path]:
        return [
            Path.home() / ".themes",
            paths.xdg_data_home() / "themes",
            Path("/usr/share/themes"),
        ]

    def _icon_dirs(self) -> list[Path]:
        return [
            Path.home() / ".icons",
            paths.xdg_data_home() / "icons",
            Path("/usr/share/icons"),
        ]

    def _scan_unique(self, roots: Iterable[Path], predicate) -> list[Path]:
        seen: dict[str, Path] = {}
        for root in roots:
            try:
                children = sorted(root.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for child in children:
                if not child.is_dir() or child.name.startswith("."):
                    continue
                if child.name not in seen and predicate(child):
                    seen[child.name] = child
        return [seen[name] for name in sorted(seen, key=str.lower)]

    def list_gtk_themes(self) -> list[str]:
        return [
            path.name
            for path in self._scan_unique(
                self._theme_dirs(), lambda p: (p / "gtk-3.0").is_dir() or (p / "gtk-4.0").is_dir()
            )
        ]

    def list_wm_themes(self) -> list[str]:
        return [
            path.name
            for path in self._scan_unique(self._theme_dirs(), lambda p: (p / "xfwm4").is_dir())
        ]

    def list_icon_themes(self) -> list[str]:
        def has_icon_index(path: Path) -> bool:
            index = path / "index.theme"
            try:
                return "[Icon Theme]" in index.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return False

        names = [path.name for path in self._scan_unique(self._icon_dirs(), has_icon_index)]
        return [name for name in names if name not in ("hicolor", "locolor")]

    def list_cursor_themes(self) -> list[str]:
        return [
            path.name
            for path in self._scan_unique(self._icon_dirs(), lambda p: (p / "cursors").is_dir())
        ]

    def list_font_families(self) -> list[str]:
        if self._font_cache is not None:
            return self._font_cache
        proc = _run(["fc-list", ":", "family"], timeout=6.0)
        families: set[str] = set()
        if proc and proc.returncode == 0:
            for line in proc.stdout.splitlines():
                for piece in line.split(","):
                    name = piece.strip()
                    if name:
                        families.add(name)
        self._font_cache = sorted(families, key=str.casefold)
        return self._font_cache

    def _choices_with(self, names: Iterable[str], current: str | None) -> tuple[Choice, ...]:
        values = list(dict.fromkeys(names))
        if current and current not in values:
            values.insert(0, current)
        return tuple(Choice(name, name) for name in values)

    # ------------------------------------------------------------------
    # State builders
    # ------------------------------------------------------------------
    def _state(
        self,
        definition: SettingDef,
        refs: Iterable[XfconfRef] = (),
        value: Any = None,
        support: Support = Support.SUPPORTED,
        reason: str = "",
        choices: tuple[Choice, ...] | None = None,
        files: Iterable[str] = (),
        unset: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> SettingState:
        return SettingState(
            definition=definition,
            support=support,
            reason=reason,
            value=value,
            choices=choices if choices is not None else definition.choices,
            refs=tuple(refs),
            files=tuple(str(path) for path in files),
            unset=unset,
            extra=extra or {},
        )

    def _image_refs(self) -> list[XfconfRef]:
        base = f"/backdrop/screen0/{self._monitor_key()}"
        refs = [
            XfconfRef(CH_DESKTOP, f"{base}/image-path", "s"),
            XfconfRef(CH_DESKTOP, f"{base}/last-image", "s"),
            XfconfRef(CH_DESKTOP, f"{base}/image-show", "b"),
        ]
        for index in self._workspace_indexes():
            refs.append(XfconfRef(CH_DESKTOP, f"{base}/workspace{index}/last-image", "s"))
        return refs

    def _style_refs(self) -> list[XfconfRef]:
        base = f"/backdrop/screen0/{self._monitor_key()}"
        refs = [XfconfRef(CH_DESKTOP, f"{base}/image-style", "i")]
        for index in self._workspace_indexes():
            refs.append(XfconfRef(CH_DESKTOP, f"{base}/workspace{index}/image-style", "i"))
        return refs

    def _color_style_refs(self) -> list[XfconfRef]:
        base = f"/backdrop/screen0/{self._monitor_key()}"
        refs = [XfconfRef(CH_DESKTOP, f"{base}/color-style", "i")]
        for index in self._workspace_indexes():
            refs.append(XfconfRef(CH_DESKTOP, f"{base}/workspace{index}/color-style", "i"))
        return refs

    def _color_refs(self, number: int) -> list[XfconfRef]:
        base = f"/backdrop/screen0/{self._monitor_key()}"
        return [XfconfRef(CH_DESKTOP, f"{base}/color{number}", "av", encoding="color_u16")]

    def _applied_wallpaper(self) -> str | None:
        if not os.environ.get("DISPLAY"):
            return None
        proc = _run(["xprop", "-root", "XFDESKTOP_IMAGE_FILE_0"], timeout=2.0)
        if not proc or proc.returncode != 0:
            return None
        match = re.search(r'= "(.*)"\s*$', proc.stdout.strip())
        return match.group(1) if match else None

    def applied_wallpaper(self) -> str | None:
        """Public helper for the UI preview (what is really on screen)."""
        return self._applied_wallpaper()

    def _wallpaper_image_state(self) -> SettingState:
        definition = SettingDef(
            id="wallpaper.image",
            module="wallpaper",
            kind=Kind.PATH,
            label="Wallpaper image",
            description="Image file used as the desktop background. The result is verified "
            "against the X11 desktop property.",
            risk=Risk.LOW,
            default=None,
            allow_none=True,
            scopes=("wallpaper",),
        )
        if not self._desktop_keys():
            return self._state(
                definition, support=Support.UNSUPPORTED, reason="xfce4-desktop channel not found"
            )
        refs = self._image_refs()
        value = self._applied_wallpaper() or self._read_first(refs, None)
        return self._state(definition, refs, value)

    def _wallpaper_style_state(self) -> SettingState:
        definition = SettingDef(
            id="wallpaper.style",
            module="wallpaper",
            kind=Kind.CHOICE,
            label="Fit mode",
            description="How the image is fitted to the screen (zoom, scaled, stretch, tile, "
            "center or none).",
            choices=_IMAGE_STYLES,
            default=5,
            scopes=("wallpaper",),
        )
        if not self._desktop_keys():
            return self._state(
                definition, support=Support.UNSUPPORTED, reason="xfce4-desktop channel not found"
            )
        refs = self._style_refs()
        value = self._read_first(refs, 5)
        if value not in [choice.value for choice in _IMAGE_STYLES]:
            value = 5
        return self._state(definition, refs, value)

    def _wallpaper_color_style_state(self) -> SettingState:
        definition = SettingDef(
            id="wallpaper.color_style",
            module="wallpaper",
            kind=Kind.CHOICE,
            label="Background style",
            description="Solid color or gradient used when the image is hidden/absent.",
            choices=_COLOR_STYLES,
            default=1,
            scopes=("wallpaper",),
        )
        if not self._desktop_keys():
            return self._state(
                definition, support=Support.UNSUPPORTED, reason="xfce4-desktop channel not found"
            )
        refs = self._color_style_refs()
        value = self._read_first(refs, 1)
        if value not in [choice.value for choice in _COLOR_STYLES]:
            value = 1
        return self._state(definition, refs, value)

    def _wallpaper_color_state(self, number: int) -> SettingState:
        definition = SettingDef(
            id=f"wallpaper.color{number}",
            module="wallpaper",
            kind=Kind.COLOR,
            label="Background color" if number == 1 else "Gradient end color",
            description="Color used by the desktop background (solid color or gradient).",
            risk=Risk.LOW,
            default="#1f3f6f" if number == 1 else "#34405f",
            scopes=("wallpaper",),
        )
        if not self._desktop_keys():
            return self._state(
                definition, support=Support.UNSUPPORTED, reason="xfce4-desktop channel not found"
            )
        refs = self._color_refs(number)
        value = self._read_first(refs, definition.default)
        return self._state(definition, refs, value)

    def _appearance_theme_state(
        self, setting_id: str, label: str, description: str, names: list[str], current: str | None
    ) -> SettingState:
        definition = SettingDef(
            id=setting_id,
            module="appearance",
            kind=Kind.CHOICE,
            label=label,
            description=description,
            choices=self._choices_with(names, current),
            default=current,
        )
        return self._state(definition, [XfconfRef(CH_XSETTINGS, "/Net/ThemeName", "s")], current or "")

    def _appearance_icon_state(self, current: str | None, names: list[str], kind: str) -> SettingState:
        if kind == "icon":
            definition = SettingDef(
                id="appearance.icon_theme",
                module="appearance",
                kind=Kind.CHOICE,
                label="Icon theme",
                description="Icon theme used by GTK applications and the panel.",
                choices=self._choices_with(names, current),
                default=current,
            )
            ref = XfconfRef(CH_XSETTINGS, "/Net/IconThemeName", "s")
        else:
            definition = SettingDef(
                id="appearance.cursor_theme",
                module="appearance",
                kind=Kind.CHOICE,
                label="Cursor theme",
                description="Mouse cursor theme. Only themes with a cursors/ directory are listed.",
                choices=self._choices_with(names, current),
                default=current,
            )
            ref = XfconfRef(CH_XSETTINGS, "/Gtk/CursorThemeName", "s")
        return self._state(definition, [ref], current or "")

    def _appearance_font_state(self, setting_id: str, label: str, description: str, ref: XfconfRef) -> SettingState:
        definition = SettingDef(
            id=setting_id,
            module="appearance",
            kind=Kind.FONT,
            label=label,
            description=description,
            default="",
        )
        value = self._read_first([ref], "")
        return self._state(definition, [ref], value, choices=())

    def _plain_state(
        self,
        definition: SettingDef,
        refs: list[XfconfRef],
        support: Support = Support.SUPPORTED,
        reason: str = "",
        unset: bool = False,
    ) -> SettingState:
        value = self._read_first(refs, definition.default)
        if definition.kind is Kind.CHOICE and definition.choices:
            allowed = [choice.value for choice in definition.choices]
            if value not in allowed and not (value is None and definition.allow_none):
                value = definition.default
        return self._state(definition, refs, value, support=support, reason=reason, unset=unset)

    def _lock_state(
        self,
        setting_id: str,
        label: str,
        description: str,
        properties: tuple[str, str],
        support: Support,
        reason: str,
    ) -> SettingState:
        refs = [
            XfconfRef(CH_XFPM, f"/xfce4-power-manager/{properties[0]}", "u"),
            XfconfRef(CH_XFPM, f"/xfce4-power-manager/{properties[1]}", "u"),
        ]
        definition = SettingDef(
            id=setting_id,
            module="lock",
            kind=Kind.CHOICE,
            label=label,
            description=description,
            choices=_LOCK_MINUTES,
            default=None,
            allow_none=True,
            risk=Risk.MEDIUM,
            confirm=True,
        )
        value = self._read_first(refs, None)
        unset = value is None
        return self._state(definition, refs, value, support=support, reason=reason, unset=unset)

    # ------------------------------------------------------------------
    # Public: settings
    # ------------------------------------------------------------------
    def settings(self, module: str | None = None) -> list[SettingState]:
        states: list[SettingState] = []

        # Wallpaper -----------------------------------------------------
        states.append(self._wallpaper_image_state())
        states.append(self._wallpaper_style_state())
        states.append(self._wallpaper_color_style_state())
        states.append(self._wallpaper_color_state(1))
        states.append(self._wallpaper_color_state(2))
        states.append(
            pseudo_state(
                SettingDef(
                    id="wallpaper.span",
                    module="wallpaper",
                    kind=Kind.ACTION,
                    label="Span across monitors",
                    description="Stretch one image across all outputs.",
                ),
                Support.UNSUPPORTED,
                "XFCE 4.18 has no spanning mode for a single wallpaper; only per-monitor "
                "backgrounds are available.",
            )
        )
        states.append(
            pseudo_state(
                SettingDef(
                    id="wallpaper.slideshow",
                    module="wallpaper",
                    kind=Kind.ACTION,
                    label="Slideshow",
                    description="Rotate wallpapers on a timer.",
                ),
                Support.PARTIAL,
                "xfdesktop has no native slideshow. LPC runs its own timer; it only advances "
                "while LPC (or its autostart entry) is running.",
            )
        )

        # Appearance ----------------------------------------------------
        gtk_current, _ = self._read(XfconfRef(CH_XSETTINGS, "/Net/ThemeName", "s"))
        wm_current, _ = self._read(XfconfRef(CH_XFWM4, "/general/theme", "s"))
        icon_current, _ = self._read(XfconfRef(CH_XSETTINGS, "/Net/IconThemeName", "s"))
        cursor_current, _ = self._read(XfconfRef(CH_XSETTINGS, "/Gtk/CursorThemeName", "s"))

        gtk_state = self._appearance_theme_state(
            "appearance.gtk_theme",
            "GTK theme",
            "Theme used by GTK 3 applications. Applied live by xfsettingsd.",
            self.list_gtk_themes(),
            gtk_current,
        )
        states.append(gtk_state)

        wm_definition = SettingDef(
            id="appearance.wm_theme",
            module="appearance",
            kind=Kind.CHOICE,
            label="Window manager theme",
            description="Xfwm4 window decorations (title bars and borders).",
            choices=self._choices_with(self.list_wm_themes(), wm_current),
            default=wm_current,
        )
        states.append(
            self._state(
                wm_definition,
                [XfconfRef(CH_XFWM4, "/general/theme", "s")],
                wm_current or "",
            )
        )
        states.append(self._appearance_icon_state(icon_current, self.list_icon_themes(), "icon"))
        states.append(self._appearance_icon_state(cursor_current, self.list_cursor_themes(), "cursor"))

        cursor_size = SettingDef(
            id="appearance.cursor_size",
            module="appearance",
            kind=Kind.INT,
            label="Cursor size",
            description="Cursor size in pixels (0 keeps the theme default).",
            minimum=0,
            maximum=96,
            step=2,
            default=0,
            unit="px",
        )
        states.append(
            self._plain_state(cursor_size, [XfconfRef(CH_XSETTINGS, "/Gtk/CursorThemeSize", "i")])
        )

        states.append(
            self._appearance_font_state(
                "appearance.ui_font",
                "Interface font",
                "Font used by GTK applications, e.g. 'Sans 10'.",
                XfconfRef(CH_XSETTINGS, "/Gtk/FontName", "s"),
            )
        )
        states.append(
            self._appearance_font_state(
                "appearance.mono_font",
                "Monospace font",
                "Font used by terminals and code editors, e.g. 'Monospace 10'.",
                XfconfRef(CH_XSETTINGS, "/Gtk/MonospaceFontName", "s"),
            )
        )
        states.append(
            self._appearance_font_state(
                "appearance.title_font",
                "Window title font",
                "Font used for Xfwm4 window titles.",
                XfconfRef(CH_XFWM4, "/general/title_font", "s"),
            )
        )

        scaling = SettingDef(
            id="appearance.scaling",
            module="appearance",
            kind=Kind.CHOICE,
            label="Window scaling",
            description="XFCE 4.18 supports 1x or 2x window scaling. Applications must be "
            "restarted to pick it up.",
            choices=(Choice(1, "1x (default)"), Choice(2, "2x (HiDPI)")),
            default=1,
            requires_restart=True,
            risk=Risk.MEDIUM,
        )
        states.append(
            self._plain_state(
                scaling,
                [XfconfRef(CH_XSETTINGS, "/Gdk/WindowScalingFactor", "i")],
                support=Support.PARTIAL,
                reason="Only 1x/2x is supported by XFCE 4.18; fractional scaling is not available.",
            )
        )

        for setting_id, label, prop, default in (
            ("appearance.frame_opacity", "Active window opacity", "/general/frame_opacity", 100),
            (
                "appearance.inactive_opacity",
                "Inactive window opacity",
                "/general/inactive_opacity",
                100,
            ),
        ):
            definition = SettingDef(
                id=setting_id,
                module="appearance",
                kind=Kind.INT,
                label=label,
                description="Window decoration opacity (requires compositing, currently enabled).",
                minimum=20,
                maximum=100,
                default=default,
                unit="%",
                risk=Risk.LOW,
            )
            states.append(
                self._plain_state(
                    definition,
                    [XfconfRef(CH_XFWM4, prop, "i")],
                    support=Support.PARTIAL,
                    reason="Applies to Xfwm4 decorations only, not to application contents.",
                )
            )

        states.append(
            pseudo_state(
                SettingDef(
                    id="appearance.sound_theme",
                    module="appearance",
                    kind=Kind.ACTION,
                    label="Sound theme",
                    description="Event sounds used by the desktop.",
                ),
                Support.UNSUPPORTED,
                "XFCE 4.18 has no sound-theme selector and does not consume the GNOME "
                "sound-theme setting.",
            )
        )
        states.append(
            pseudo_state(
                SettingDef(
                    id="appearance.color_scheme",
                    module="appearance",
                    kind=Kind.ACTION,
                    label="Global light/dark preference",
                    description="System-wide light/dark color preference.",
                ),
                Support.UNSUPPORTED,
                "XFCE 4.18 has no global color-scheme switch. LPC offers paired theme presets "
                "instead; the freedesktop color-scheme portal value is read-only for apps.",
            )
        )
        states.append(
            pseudo_state(
                SettingDef(
                    id="appearance.accent",
                    module="appearance",
                    kind=Kind.ACTION,
                    label="Accent color (GTK 3, experimental)",
                    description="Selected color for GTK 3 widgets.",
                ),
                Support.PARTIAL,
                "No native accent API. LPC writes a managed GTK 3 CSS file and adds an "
                "@import block to gtk.css (with backup). GTK 3 only; Xfwm4/Qt are unaffected.",
            )
        )

        # Panel ---------------------------------------------------------
        panel_id = self._panel_id()
        panel_reason = "" if panel_id else "xfce4-panel channel not found"
        panel_support = Support.SUPPORTED if panel_id else Support.UNSUPPORTED

        position_def = SettingDef(
            id="panel.position",
            module="panel",
            kind=Kind.CHOICE,
            label="Panel position",
            description="Move the panel to a screen edge. A panel restart is required.",
            choices=_SIDES,
            default="bottom",
            requires_restart=True,
            risk=Risk.MEDIUM,
            confirm=True,
        )
        if panel_id:
            position_refs = [
                XfconfRef(CH_PANEL, self._panel_prop("position"), "s", encoding="panel_position"),
                XfconfRef(CH_PANEL, self._panel_prop("mode"), "u"),
            ]
            current = self._read_first(position_refs[:1], "bottom")
            states.append(self._state(position_def, position_refs, current))
        else:
            states.append(self._state(position_def, support=Support.UNSUPPORTED, reason=panel_reason))

        for setting_id, label, prop, kind, minimum, maximum, step, default, unit in (
            ("panel.size", "Panel size", "size", Kind.INT, 16, 64, 1, 30, "px"),
            ("panel.icon_size", "Panel icon size", "icon-size", Kind.INT, 12, 48, 1, 16, "px"),
            ("panel.length", "Panel length", "length", Kind.INT, 10, 100, 1, 100, "%"),
        ):
            definition = SettingDef(
                id=setting_id,
                module="panel",
                kind=kind,
                label=label,
                description="Panel geometry. Some changes apply immediately; others may need "
                "a panel restart.",
                minimum=minimum,
                maximum=maximum,
                step=step,
                default=default,
                unit=unit,
                risk=Risk.LOW,
            )
            ref_type = "d" if prop == "length" else "u"
            ref = XfconfRef(CH_PANEL, self._panel_prop(prop), ref_type)
            states.append(
                self._plain_state(definition, [ref], support=panel_support, reason=panel_reason)
            )

        autohide_def = SettingDef(
            id="panel.autohide",
            module="panel",
            kind=Kind.CHOICE,
            label="Panel visibility",
            description="Hide the panel automatically.",
            choices=_AUTOHIDE,
            default=0,
        )
        states.append(
            self._plain_state(
                autohide_def,
                [XfconfRef(CH_PANEL, self._panel_prop("autohide-behavior"), "u")],
                support=panel_support,
                reason=panel_reason,
            )
        )

        locked_def = SettingDef(
            id="panel.locked",
            module="panel",
            kind=Kind.BOOL,
            label="Lock panel position",
            description="Prevent dragging the panel with the mouse.",
            default=True,
        )
        states.append(
            self._plain_state(
                locked_def,
                [XfconfRef(CH_PANEL, self._panel_prop("position-locked"), "b")],
                support=panel_support,
                reason=panel_reason,
            )
        )

        color_refs = [
            XfconfRef(CH_PANEL, self._panel_prop("background-style"), "u"),
            XfconfRef(CH_PANEL, self._panel_prop("background-rgba"), "av", encoding="color_rgba"),
        ]
        color_def = SettingDef(
            id="panel.background_color",
            module="panel",
            kind=Kind.COLOR,
            label="Panel background color",
            description="Solid panel background (alpha supported). Also writes a managed "
            "block to gtk.css when a custom theme forces the panel color; the panel is "
            "restarted to reload CSS.",
            default="#32343d",
            requires_restart=True,
        )
        if panel_id:
            value = self._read_first(color_refs[1:], "#32343d")
            states.append(
                self._state(color_def, color_refs, value, files=[str(gtk_css_path())])
            )
        else:
            states.append(self._state(color_def, support=Support.UNSUPPORTED, reason=panel_reason))

        opacity_def = SettingDef(
            id="panel.opacity",
            module="panel",
            kind=Kind.INT,
            label="Panel opacity",
            description="Panel transparency when the pointer is not over it (requires "
            "compositing).",
            minimum=0,
            maximum=100,
            default=100,
            unit="%",
        )
        opacity_refs = [
            XfconfRef(CH_PANEL, self._panel_prop("leave-opacity"), "u"),
            XfconfRef(CH_PANEL, self._panel_prop("enter-opacity"), "u"),
        ]
        states.append(
            self._plain_state(opacity_def, opacity_refs, support=panel_support, reason=panel_reason)
        )

        states.append(
            pseudo_state(
                SettingDef(
                    id="panel.all_monitors",
                    module="panel",
                    kind=Kind.ACTION,
                    label="Show panel on all monitors",
                    description="Span the panel across every display.",
                ),
                Support.UNSUPPORTED,
                "XFCE 4.18 only pins a panel to one output (output-name). Spanning all "
                "monitors requires XFCE 4.20+.",
            )
        )

        whisker = self._whisker_plugin_id()
        states.append(
            pseudo_state(
                SettingDef(
                    id="panel.start_menu",
                    module="panel",
                    kind=Kind.ACTION,
                    label="Start menu options (recent apps, view mode)",
                    description="Whisker Menu behavior such as recent applications.",
                ),
                Support.PARTIAL if whisker else Support.UNSUPPORTED,
                (
                    f"Whisker Menu is installed (plugin {whisker}). Its rc file is intentionally "
                    "not edited by this build to avoid corrupting the plugin; use the plugin's "
                    "own preferences or the verified xfconf settings."
                    if whisker
                    else "No Whisker Menu plugin detected; XFCE's application menu offers no "
                    "recent-apps settings."
                ),
            )
        )

        # Lock screen ---------------------------------------------------
        xfpm = self._xfpm_available()
        lock_reason = (
            "Timeout changes are stored in xfce4-power-manager. "
            + (
                "DPMS is currently disabled (xset), so screen blanking will not happen until "
                "it is re-enabled; LPC does not change that autostart."
                if self._dpms_disabled()
                else "Light-locker handles locking."
            )
        )
        lock_support = Support.PARTIAL if xfpm else Support.UNSUPPORTED
        states.append(
            self._lock_state(
                "lock.screen_off",
                "Turn off screen after",
                "DPMS screen-off timeout for AC and battery.",
                ("dpms-on-ac-off", "dpms-on-battery-off"),
                lock_support,
                lock_reason if xfpm else "xfce4-power-manager not available",
            )
        )
        states.append(
            self._lock_state(
                "lock.blank",
                "Blank screen after",
                "Screen-blank timeout for AC and battery.",
                ("blank-on-ac", "blank-on-battery"),
                lock_support,
                lock_reason if xfpm else "xfce4-power-manager not available",
            )
        )
        suspend_def = SettingDef(
            id="lock.on_suspend",
            module="lock",
            kind=Kind.BOOL,
            label="Lock when suspending",
            description="Ask Light-locker to lock the session before suspend.",
            default=True,
            risk=Risk.MEDIUM,
        )
        suspend_ref = XfconfRef(CH_XFPM, "/xfce4-power-manager/lock-screen-suspend-hibernate", "b")
        states.append(
            self._plain_state(
                suspend_def,
                [suspend_ref],
                support=lock_support,
                reason=lock_reason if xfpm else "xfce4-power-manager not available",
            )
        )
        states.append(
            pseudo_state(
                SettingDef(
                    id="lock.wallpaper",
                    module="lock",
                    kind=Kind.ACTION,
                    label="Lock screen wallpaper",
                    description="Background image for the lock screen.",
                ),
                Support.UNSUPPORTED,
                "Light-locker 1.8 draws its own lock window and exposes no wallpaper setting. "
                "LightDM greeter customization requires editing /etc/lightdm with root and "
                "there is no AccountsService on this system; LPC will not do that silently.",
            )
        )
        states.append(
            pseudo_state(
                SettingDef(
                    id="lock.notifications",
                    module="lock",
                    kind=Kind.ACTION,
                    label="Notifications on lock screen",
                    description="Show notification details while the session is locked.",
                ),
                Support.UNSUPPORTED,
                "Light-locker does not display notification contents on its lock screen.",
            )
        )

        if module:
            states = [state for state in states if state.definition.module == module]
        return states

    def _whisker_plugin_id(self) -> int | None:
        for key, value in self._all(CH_PANEL).items():
            if (
                key.startswith("/plugins/plugin-")
                and key.count("/") == 2
                and value.value == "whiskermenu"
            ):
                try:
                    return int(key.rsplit("-", 1)[1])
                except ValueError:
                    return None
        return None

    # ------------------------------------------------------------------
    # Public: modules
    # ------------------------------------------------------------------
    def modules(self) -> list[ModuleInfo]:
        return [
            ModuleInfo(
                id="dashboard",
                label="Dashboard",
                icon="view-dashboard-symbolic",
                support=Support.SUPPORTED,
                summary="Hardware/software summary and live capability matrix",
            ),
            ModuleInfo(
                id="wallpaper",
                label="Wallpaper",
                icon="preferences-desktop-wallpaper-symbolic",
                support=Support.PARTIAL,
                summary="Image, color and fit modes are native; slideshow is LPC-managed; "
                "span is unavailable",
            ),
            ModuleInfo(
                id="appearance",
                label="Colors and themes",
                icon="preferences-desktop-theme-symbolic",
                support=Support.PARTIAL,
                summary="Themes, icons, cursors, fonts and opacity work; no native global "
                "dark mode, accent color or sound theme",
            ),
            ModuleInfo(
                id="lock",
                label="Lock screen",
                icon="system-lock-screen-symbolic",
                support=Support.PARTIAL,
                summary="Lock now and timeouts; Light-locker's lock screen cannot be "
                "customized",
            ),
            ModuleInfo(
                id="fonts",
                label="Fonts",
                icon="preferences-desktop-font-symbolic",
                support=Support.SUPPORTED,
                summary="List, preview, install and remove user fonts with fontconfig",
            ),
            ModuleInfo(
                id="panel",
                label="Panel and taskbar",
                icon="preferences-desktop-panel-symbolic",
                support=Support.PARTIAL,
                summary="Geometry, color and autohide work; no all-monitors span; Whisker "
                "menu options are plugin-managed",
            ),
            ModuleInfo(
                id="profiles",
                label="Profiles and history",
                icon="document-save-symbolic",
                support=Support.SUPPORTED,
                summary="Versioned JSON profiles, backups and per-change history",
            ),
        ]

    # ------------------------------------------------------------------
    # Public: write + verify
    # ------------------------------------------------------------------
    def write(self, state: SettingState, value: Any) -> None:
        if self.dry_run:
            return
        setting_id = state.id
        if setting_id == "wallpaper.image":
            self._write_wallpaper_image(value, state)
            return
        if setting_id == "wallpaper.style":
            self._write_refs(state.refs, int(value))
            return
        if setting_id == "wallpaper.color_style":
            self._write_refs(state.refs, int(value))
            return
        if setting_id in ("wallpaper.color1", "wallpaper.color2"):
            self._write_refs(state.refs, value)
            return
        if setting_id == "appearance.gtk_theme":
            self._write_refs(state.refs, value)
            return
        if setting_id == "appearance.wm_theme":
            self._write_refs(state.refs, value)
            return
        if setting_id in (
            "appearance.icon_theme",
            "appearance.cursor_theme",
            "appearance.cursor_size",
            "appearance.ui_font",
            "appearance.mono_font",
            "appearance.title_font",
            "appearance.scaling",
            "appearance.frame_opacity",
            "appearance.inactive_opacity",
        ):
            self._write_refs(state.refs, value)
            return
        if setting_id == "panel.position":
            self._write_panel_position(state, str(value))
            return
        if setting_id == "panel.background_color":
            self._write_refs(state.refs[:1], 1)
            self._write_refs(state.refs[1:], value)
            apply_panel_color(str(value))
            return
        if setting_id in (
            "panel.size",
            "panel.icon_size",
            "panel.length",
            "panel.autohide",
            "panel.locked",
            "panel.opacity",
        ):
            self._write_refs(state.refs, value)
            return
        if setting_id in ("lock.screen_off", "lock.blank"):
            self._write_refs(state.refs, value)
            return
        if setting_id == "lock.on_suspend":
            self._write_refs(state.refs, bool(value))
            return
        raise AdapterError(f"no writer implemented for {setting_id}")

    def _write_wallpaper_image(self, value: Any, state: SettingState) -> None:
        path = str(value)
        if not Path(path).expanduser().is_file():
            raise AdapterError(f"wallpaper file does not exist: {path}")
        for ref in state.refs:
            if ref.property.endswith("/image-show"):
                self.client.set(ref.channel, ref.property, GLib.Variant("b", True))
            else:
                self.client.set(ref.channel, ref.property, GLib.Variant("s", path))

    def _write_panel_position(self, state: SettingState, side: str) -> None:
        width, height = self._screen_size()
        size_ref = XfconfRef(CH_PANEL, self._panel_prop("size"), "u")
        size = self._read_first([size_ref], 30) or 30
        position, mode = panel_position_string(side, width, height, int(size))
        self._write_explicit(
            [
                (state.refs[0], GLib.Variant("s", position)),
                (state.refs[1], GLib.Variant("u", mode)),
            ]
        )

    def verify(self, state: SettingState, value: Any) -> bool:
        if self.dry_run:
            return True
        setting_id = state.id
        if setting_id == "wallpaper.image":
            target = str(Path(str(value)).expanduser())
            if not os.environ.get("DISPLAY"):
                current = self._read_first(self._image_refs(), None)
                return str(current) == target
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                if self._applied_wallpaper() == target:
                    return True
                time.sleep(0.15)
            return False

        if setting_id == "panel.position":
            current = self._read(state.refs[0])[0]
            return current == value

        if setting_id == "panel.background_color":
            # refs are [background-style, background-rgba]; compare the color,
            # not the style flag (which is always 1 = solid). The managed CSS
            # block must match too, otherwise a custom gtk.css would hide it.
            current = self._read(state.refs[1])[0] if len(state.refs) > 1 else None
            css_color = panel_color_from_css()
            return (
                isinstance(current, str)
                and current.lower() == str(value).lower()
                and css_color == str(value).lower()
            )

        if setting_id in ("lock.screen_off", "lock.blank") and value is None:
            for ref in state.refs:
                try:
                    if self.client.exists(ref.channel, ref.property):
                        return False
                except AdapterError:
                    pass
            return True

        current = self._read_first(state.refs, None)
        if isinstance(value, bool) or isinstance(current, bool):
            return bool(current) == bool(value)
        if isinstance(value, (int, float)) and isinstance(current, (int, float)):
            return abs(float(current) - float(value)) < 1e-6
        if isinstance(value, str) and isinstance(current, str):
            return current.lower() == value.lower()
        return current == value

    # ------------------------------------------------------------------
    # Reload / restart
    # ------------------------------------------------------------------
    def reload(self, scopes: Iterable[str]) -> None:
        scopes = set(scopes)
        if self.dry_run or not self.reload_enabled:
            return
        if "wallpaper" in scopes:
            proc = _run(["xfdesktop", "--reload"], timeout=5.0)
            if proc is None or proc.returncode != 0:
                log.warning("xfdesktop --reload failed; xfconf watcher may still apply the change")

    def restart_panel(self) -> None:
        if self.dry_run:
            return
        proc = _run(["xfce4-panel", "-r"], timeout=8.0)
        if proc is None or proc.returncode != 0:
            raise AdapterError("could not restart the XFCE panel")
        time.sleep(0.6)
        log.info("XFCE panel restarted")

    def close(self) -> None:
        self._font_cache = None
