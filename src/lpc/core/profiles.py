"""Versioned JSON profiles: export, validation and diffing.

Profiles are portable descriptions of canonical setting values (never raw
xfconf keys), so they can be applied on another machine where a setting is
unsupported: unsupported entries are reported and skipped, never faked.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lpc import __version__
from lpc.core.errors import ProfileError
from lpc.core.model import SettingState, Support, normalize_value

PROFILE_FORMAT = "lpc-profile"
PROFILE_VERSION = 1
SUPPORTED_PROFILE_VERSIONS = {1}


@dataclass
class ProfilePlan:
    values: dict[str, Any] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)
    ignored: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    source: Path | None = None

    @property
    def has_changes(self) -> bool:
        return bool(self.values)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp_name)
        raise


def build_profile(
    settings: Iterable[SettingState],
    environment: dict[str, Any] | None = None,
    description: str = "",
) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for state in settings:
        definition = state.definition
        if definition.kind.value == "action":
            continue
        if state.support is Support.UNSUPPORTED or state.locked:
            continue
        if state.value is None:
            continue
        values[definition.id] = state.value
    return {
        "format": PROFILE_FORMAT,
        "version": PROFILE_VERSION,
        "app": "lpc",
        "app_version": __version__,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "description": description,
        "environment": environment or {},
        "values": dict(sorted(values.items())),
    }


def export_profile(path: Path, data: dict[str, Any]) -> Path:
    if data.get("format") != PROFILE_FORMAT:
        raise ProfileError("refusing to export an object that is not an LPC profile")
    text = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    _atomic_write(path, text)
    return path


def load_profile(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ProfileError(f"profile not found: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ProfileError(f"cannot read profile {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ProfileError("profile root must be a JSON object")
    _validate_header(data)
    return data


def _validate_header(data: dict[str, Any]) -> None:
    fmt = data.get("format")
    if fmt not in (None, PROFILE_FORMAT):
        raise ProfileError(f"unknown profile format: {fmt!r}")
    version = data.get("version", 1)
    if not isinstance(version, int) or version not in SUPPORTED_PROFILE_VERSIONS:
        raise ProfileError(f"unsupported profile version: {version!r}")
    values = data.get("values")
    if not isinstance(values, dict):
        raise ProfileError("profile 'values' must be an object mapping setting ids to values")


def plan_profile(
    data: dict[str, Any],
    settings: dict[str, SettingState],
    source: Path | None = None,
) -> ProfilePlan:
    """Resolve a profile against the current environment without writing."""
    plan = ProfilePlan(metadata={k: v for k, v in data.items() if k != "values"}, source=source)
    for setting_id, raw_value in data.get("values", {}).items():
        state = settings.get(setting_id)
        if state is None:
            plan.issues.append(f"unknown setting ignored: {setting_id}")
            plan.ignored[setting_id] = raw_value
            continue
        definition = state.definition
        if definition.kind.value == "action":
            plan.issues.append(f"action skipped: {setting_id}")
            plan.ignored[setting_id] = raw_value
            continue
        if state.support is Support.UNSUPPORTED:
            plan.issues.append(f"not supported on this system, skipped: {setting_id}")
            plan.ignored[setting_id] = raw_value
            continue
        if state.locked:
            plan.issues.append(f"locked by the desktop, skipped: {setting_id}")
            plan.ignored[setting_id] = raw_value
            continue
        try:
            value = normalize_value(definition, raw_value)
        except ValueError as exc:
            plan.issues.append(str(exc))
            continue
        if value != state.value:
            plan.values[setting_id] = value
    return plan
