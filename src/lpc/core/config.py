"""LPC's own configuration (JSON, atomic writes).

These are preferences of the application itself (language, accent color,
slideshow settings), not desktop settings. Desktop settings are managed by
the adapters and always go through backups + history.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from contextlib import suppress
from pathlib import Path
from typing import Any

from lpc.core import paths
from lpc.core.errors import LpcError
from lpc.core.logs import get_logger

log = get_logger("config")

DEFAULTS: dict[str, Any] = {
    "language": "system",
    "appearance": {
        "accent_enabled": False,
        "accent_color": "#3584e4",
    },
    "slideshow": {
        "enabled": False,
        "folder": "",
        "interval_seconds": 300,
        "style": 5,
        "autostart": False,
    },
    "backups": {
        "retention": 50,
    },
    "ui": {
        "last_page": "dashboard",
        "window_width": 1100,
        "window_height": 720,
        "show_advanced": False,
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _atomic_write(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or paths.config_file()
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        with self._lock:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                self._data = copy.deepcopy(DEFAULTS)
                return
            except (OSError, json.JSONDecodeError) as exc:
                log.warning("Ignoring unreadable config %s: %s", self.path, exc)
                self._data = copy.deepcopy(DEFAULTS)
                return
            if not isinstance(raw, dict):
                log.warning("Ignoring non-object config %s", self.path)
                self._data = copy.deepcopy(DEFAULTS)
                return
            self._data = _deep_merge(DEFAULTS, raw)

    def save(self) -> None:
        with self._lock:
            text = json.dumps(self._data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
            _atomic_write(self.path, text)

    # -- dotted access -------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in dotted.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return copy.deepcopy(node)

    def set(self, dotted: str, value: Any, save: bool = True) -> None:
        with self._lock:
            parts = dotted.split(".")
            node = self._data
            for part in parts[:-1]:
                child = node.get(part)
                if not isinstance(child, dict):
                    child = {}
                    node[part] = child
                node = child
            node[parts[-1]] = copy.deepcopy(value)
            if save:
                self.save()

    def update(self, values: dict[str, Any], save: bool = True) -> None:
        for key, value in values.items():
            self.set(key, value, save=False)
        if save:
            self.save()

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def reset(self) -> None:
        with self._lock:
            self._data = copy.deepcopy(DEFAULTS)
            self.save()


def load_config(path: Path | None = None) -> Config:
    try:
        return Config(path)
    except LpcError:
        raise
