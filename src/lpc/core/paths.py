"""XDG path resolution for LPC.

All user-visible state lives under standard XDG locations so that the app can
be exercised by tests with an isolated HOME/XDG environment:

    ~/.config/lpc                 configuration, profiles, backups
    ~/.local/state/lpc            logs, change history
    ~/.local/share/lpc            install manifests, cached previews
    ~/.cache/lpc                  thumbnails and transient caches
"""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "lpc"


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    if value:
        return Path(value).expanduser()
    return None


def xdg_config_home() -> Path:
    return _env_path("XDG_CONFIG_HOME") or (Path.home() / ".config")


def xdg_state_home() -> Path:
    return _env_path("XDG_STATE_HOME") or (Path.home() / ".local" / "state")


def xdg_data_home() -> Path:
    return _env_path("XDG_DATA_HOME") or (Path.home() / ".local" / "share")


def xdg_cache_home() -> Path:
    return _env_path("XDG_CACHE_HOME") or (Path.home() / ".cache")


def config_dir() -> Path:
    override = _env_path("LPC_CONFIG_HOME")
    return override if override is not None else xdg_config_home() / APP_DIR_NAME


def state_dir() -> Path:
    override = _env_path("LPC_STATE_HOME")
    return override if override is not None else xdg_state_home() / APP_DIR_NAME


def data_dir() -> Path:
    override = _env_path("LPC_DATA_HOME")
    return override if override is not None else xdg_data_home() / APP_DIR_NAME


def cache_dir() -> Path:
    override = _env_path("LPC_CACHE_HOME")
    return override if override is not None else xdg_cache_home() / APP_DIR_NAME


def config_file() -> Path:
    return config_dir() / "config.json"


def backups_dir() -> Path:
    return config_dir() / "backups"


def profiles_dir() -> Path:
    return config_dir() / "profiles"


def logs_dir() -> Path:
    return state_dir() / "logs"


def history_file() -> Path:
    return state_dir() / "history.jsonl"


def install_manifest_file() -> Path:
    return data_dir() / "installed.json"


def autostart_file() -> Path:
    return xdg_config_home() / "autostart" / "lpc-slideshow.desktop"


def desktop_dir() -> Path:
    """Best-effort localized Desktop directory (XDG user dir)."""
    configured = Path.home() / ".config" / "user-dirs.dirs"
    try:
        for line in configured.read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_DESKTOP_DIR="):
                raw = line.split("=", 1)[1].strip().strip('"')
                return Path(raw.replace("$HOME", str(Path.home()))).expanduser()
    except OSError:
        pass
    return Path.home() / "Desktop"


def default_export_path() -> Path:
    return Path.home() / "lpc-profile.json"


def ensure_dirs() -> None:
    for directory in (config_dir(), profiles_dir(), backups_dir(), state_dir(), logs_dir(), data_dir(), cache_dir()):
        directory.mkdir(parents=True, exist_ok=True)


def is_under_home(path: Path | str) -> bool:
    """True when *path* resolves inside the user's home (safety guard)."""
    try:
        resolved = Path(path).expanduser().resolve()
        home = Path.home().resolve()
    except OSError:
        return False
    return resolved == home or home in resolved.parents
