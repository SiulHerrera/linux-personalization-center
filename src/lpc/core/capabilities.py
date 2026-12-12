"""Environment detection used by the dashboard and the capability matrix.

Detection is intentionally multi-signal: environment variables in a sandboxed
or remote shell may be empty even though the graphical session is XFCE. We
cross-check variables, the session bus, X11 and installed tools, and we always
report what could not be detected instead of guessing.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from lpc.core.logs import get_logger

log = get_logger("capabilities")

TOOL_CANDIDATES = (
    "xfconf-query",
    "xfdesktop",
    "xfce4-panel",
    "xfce4-power-manager",
    "xfce4-session",
    "xfsettingsd",
    "xfce4-screenshooter",
    "light-locker-command",
    "gsettings",
    "dconf",
    "busctl",
    "kwriteconfig5",
    "kwriteconfig6",
    "plasma-apply-wallpaperimage",
    "fc-list",
    "fc-cache",
    "notify-send",
    "xdg-open",
    "pkexec",
)


@dataclass
class DesktopDetection:
    kind: str = "unknown"
    name: str = "Unknown"
    version: str = ""
    reasons: list[str] = field(default_factory=list)


@dataclass
class EnvironmentInfo:
    hostname: str = ""
    user: str = ""
    distro: str = ""
    distro_id: str = ""
    distro_version: str = ""
    kernel: str = ""
    architecture: str = ""
    desktop: str = ""
    desktop_kind: str = "unknown"
    desktop_version: str = ""
    session_type: str = "unknown"
    display_manager: str = ""
    gpu: str = ""
    gpu_driver: str = ""
    software_rendering: bool | None = None
    resolution: str = ""
    ram_total: str = ""
    disk_home_free: str = ""
    package_manager: str = ""
    python_version: str = ""
    gtk_version: str = ""
    dbus_session: bool = False
    xfconf_available: bool = False
    tools: dict[str, bool] = field(default_factory=dict)
    detection_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def summary_lines(self) -> list[tuple[str, str]]:
        distribution = self.distro
        if self.distro_version and self.distro_version not in distribution:
            distribution = f"{distribution} {self.distro_version}".strip()
        return [
            ("Distribution", distribution),
            ("Kernel", self.kernel),
            ("Desktop", f"{self.desktop} {self.desktop_version}".strip()),
            (
                "Session",
                self.session_type.upper()
                if self.session_type in ("x11", "wayland")
                else self.session_type,
            ),
            ("Display manager", self.display_manager or "unknown"),
            ("GPU", self.gpu + (f" ({self.gpu_driver})" if self.gpu_driver else "")),
            ("Resolution", self.resolution or "unknown"),
            ("Memory", self.ram_total),
            ("Free space in HOME", self.disk_home_free),
            ("Packages", self.package_manager or "unknown"),
            ("Python / GTK", f"{self.python_version} / {self.gtk_version or 'unknown'}"),
            ("D-Bus session", "available" if self.dbus_session else "unavailable"),
        ]


def _run(command: list[str], timeout: float = 2.5) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _read_os_release() -> dict[str, str]:
    data: dict[str, str] = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                data[key.strip()] = value.strip().strip('"')
    except OSError:
        pass
    return data


def _dbus_name_has_owner(name: str) -> bool:
    import time

    for attempt in range(2):
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib

            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            result = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                GLib.Variant("(s)", (name,)),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
            )
            return bool(result.unpack()[0])
        except Exception:
            if attempt == 0:
                time.sleep(0.05)
    return False


def _x11_has_xfce() -> bool:
    """Fallback signal: xfdesktop publishes XFCE_DESKTOP_WINDOW on the root."""
    if not os.environ.get("DISPLAY"):
        return False
    proc = _run(["xprop", "-root", "XFCE_DESKTOP_WINDOW"], timeout=2.0)
    return bool(proc and proc.returncode == 0 and "XFCE_DESKTOP_WINDOW" in proc.stdout)


def _xfconf_cli_works() -> bool:
    """Fallback signal: xfconf-query lists the channels LPC relies on."""
    proc = _run(["xfconf-query", "-l"], timeout=2.5)
    if not proc or proc.returncode != 0:
        return False
    channels = {line.strip() for line in proc.stdout.splitlines()}
    return {"xfce4-desktop", "xsettings"}.issubset(channels)


def detect_session_type() -> str:
    value = (os.environ.get("XDG_SESSION_TYPE") or "").lower()
    if value in ("x11", "wayland", "tty"):
        return value
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    session_id = os.environ.get("XDG_SESSION_ID")
    if session_id:
        proc = _run(["loginctl", "show-session", session_id, "-p", "Type", "--value"])
        if proc and proc.stdout.strip():
            return proc.stdout.strip()
    return "unknown"


def detect_desktop() -> DesktopDetection:
    env = " ".join(
        filter(
            None,
            (
                os.environ.get("XDG_CURRENT_DESKTOP"),
                os.environ.get("DESKTOP_SESSION"),
                os.environ.get("XDG_SESSION_DESKTOP"),
                os.environ.get("GDMSESSION"),
            ),
        )
    ).lower()
    reasons: list[str] = []
    version = _package_version("xfce4-session") or _xfce_version_from_binary()

    # Explicit session variables win: they describe the session the user chose.
    if "xfce" in env:
        return DesktopDetection("xfce", "XFCE", version, [f"session variables: {env}"])
    if "gnome" in env:
        return DesktopDetection(
            "gnome", "GNOME", _package_version("gnome-shell"), [f"session variables: {env}"]
        )
    if "kde" in env:
        return DesktopDetection(
            "kde", "KDE Plasma", _package_version("plasma-desktop"), [f"session variables: {env}"]
        )

    # No explicit hint: combine D-Bus, X11 and CLI signals (a sandboxed shell or
    # a remote login may not inherit XDG_CURRENT_DESKTOP).
    xfconf_dbus = _dbus_name_has_owner("org.xfce.Xfconf")
    xfce_x11 = _x11_has_xfce()
    xfce_cli = _xfconf_cli_works()
    if xfconf_dbus or xfce_x11 or xfce_cli:
        if xfconf_dbus:
            reasons.append("org.xfce.Xfconf present")
        if xfce_x11:
            reasons.append("XFCE_DESKTOP_WINDOW present")
        if xfce_cli:
            reasons.append("xfconf-query channels available")
        return DesktopDetection("xfce", "XFCE", version, reasons)

    if _dbus_name_has_owner("org.gnome.Shell"):
        return DesktopDetection(
            "gnome", "GNOME", _package_version("gnome-shell"), ["org.gnome.Shell present"]
        )
    if _dbus_name_has_owner("org.kde.plasmashell") or _dbus_name_has_owner("org.kde.KWin"):
        return DesktopDetection(
            "kde", "KDE Plasma", _package_version("plasma-desktop"), ["KDE D-Bus services present"]
        )

    if env:
        return DesktopDetection("generic", env.title(), "", [f"session variables: {env}"])
    return DesktopDetection("unknown", "Unknown", "", ["no desktop signals detected"])


def _package_version(package: str) -> str:
    proc = _run(["dpkg-query", "-W", "-f=${Version}", package], timeout=1.5)
    if proc and proc.returncode == 0:
        return proc.stdout.strip()
    return ""


def _xfce_version_from_binary() -> str:
    proc = _run(["xfce4-session", "--version"], timeout=1.5)
    if proc and proc.stdout:
        match = re.search(r"(\d+\.\d+(?:\.\d+)?)", proc.stdout)
        if match:
            return match.group(1)
    return ""


def _package_manager() -> str:
    for manager in ("apt", "dnf", "pacman", "zypper"):
        if shutil.which(manager):
            return manager
    return ""


def _display_manager() -> str:
    for name in ("lightdm", "gdm3", "gdm", "sddm", "lxdm", "xdm"):
        if shutil.which(name) or Path("/usr/sbin", name).exists():
            return name
    proc = _run(["systemctl", "show", "display-manager", "-p", "Id", "--value"], timeout=1.5)
    if proc and proc.stdout.strip():
        return proc.stdout.strip().replace(".service", "")
    return ""


def _gpu_info() -> tuple[str, str]:
    proc = _run(["lspci", "-nnk"], timeout=2.0)
    if not proc or not proc.stdout:
        return "", ""
    blocks = re.split(r"\n(?=\S)", proc.stdout)
    for block in blocks:
        first = block.splitlines()[0] if block.splitlines() else ""
        if not re.search(r"(VGA compatible|3D controller|Display controller)", first, re.I):
            continue
        name = first.split(": ", 1)[-1]
        name = re.sub(r"\s*\[[0-9a-fA-F]{4}:[0-9a-fA-F]{4}\]", "", name)
        name = re.sub(r"\s*\(rev [^)]+\)", "", name).strip()
        driver = ""
        match = re.search(r"Kernel driver in use:\s*(\S+)", block)
        if match:
            driver = match.group(1)
        return name, driver
    return "", ""


def _software_rendering() -> bool | None:
    if not os.environ.get("DISPLAY"):
        return None
    proc = _run(["glxinfo", "-B"], timeout=3.0)
    if not proc or proc.returncode != 0:
        return None
    lowered = proc.stdout.lower()
    if "accelerated: no" in lowered or "llvmpipe" in lowered:
        return True
    if "accelerated: yes" in lowered:
        return False
    return None


def _resolution() -> str:
    proc = _run(["xrandr", "--query"], timeout=2.0)
    if not proc or not proc.stdout:
        return ""
    match = re.search(r"current\s+(\d+)\s*x\s*(\d+)", proc.stdout)
    return f"{match.group(1)}x{match.group(2)}" if match else ""


def _ram_total() -> str:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                kib = int(line.split()[1])
                return f"{kib / 1024 / 1024:.1f} GiB"
    except (OSError, ValueError, IndexError):
        pass
    return "unknown"


def _disk_home_free() -> str:
    try:
        usage = shutil.disk_usage(Path.home())
        return f"{usage.free / 1024**3:.1f} GiB"
    except OSError:
        return "unknown"


def _gtk_version() -> str:
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        return f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}"
    except Exception:
        return ""


def detect_environment(probe: bool = True) -> EnvironmentInfo:
    osr = _read_os_release()
    desktop = detect_desktop()
    gpu, driver = _gpu_info() if probe else ("", "")
    tools = {tool: bool(shutil.which(tool)) for tool in TOOL_CANDIDATES} if probe else {}
    info = EnvironmentInfo(
        hostname=os.uname().nodename,
        user=os.environ.get("USER") or os.environ.get("LOGNAME") or "",
        distro=osr.get("PRETTY_NAME") or osr.get("NAME", ""),
        distro_id=osr.get("ID", ""),
        distro_version=osr.get("VERSION_ID", ""),
        kernel=os.uname().release,
        architecture=os.uname().machine,
        desktop=desktop.name,
        desktop_kind=desktop.kind,
        desktop_version=desktop.version,
        session_type=detect_session_type(),
        display_manager=_display_manager() if probe else "",
        gpu=gpu,
        gpu_driver=driver,
        software_rendering=_software_rendering() if probe else None,
        resolution=_resolution() if probe else "",
        ram_total=_ram_total() if probe else "",
        disk_home_free=_disk_home_free() if probe else "",
        package_manager=_package_manager() if probe else "",
        python_version=sys.version.split()[0],
        gtk_version=_gtk_version(),
        dbus_session=bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS"))
        or _dbus_name_has_owner("org.freedesktop.DBus"),
        xfconf_available=_dbus_name_has_owner("org.xfce.Xfconf"),
        tools=tools,
        detection_notes=desktop.reasons,
    )
    if info.software_rendering:
        info.detection_notes.append("OpenGL is software-rendered (no hardware acceleration)")
    log.debug("Environment detected: %s", info.desktop_kind)
    return info
