"""Core data model: settings, capabilities and support levels.

A ``SettingDef`` is declarative metadata (what the setting is, how risky it
is, which xfconf key backs it). A ``SettingState`` is the runtime snapshot
(value, support level, reason, resolved xfconf keys). Adapters produce states
from definitions; the service performs validated, backed-up writes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Support(StrEnum):
    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"

    @property
    def label(self) -> str:
        return {
            Support.SUPPORTED: "Supported",
            Support.PARTIAL: "Partial",
            Support.UNSUPPORTED: "Not supported",
        }[self]


class Risk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def label(self) -> str:
        return {Risk.LOW: "Low", Risk.MEDIUM: "Medium", Risk.HIGH: "High"}[self]


class Kind(StrEnum):
    BOOL = "bool"
    INT = "int"
    FLOAT = "float"
    STRING = "string"
    CHOICE = "choice"
    COLOR = "color"
    FONT = "font"
    PATH = "path"
    ACTION = "action"


@dataclass(frozen=True)
class Choice:
    value: Any
    label: str


@dataclass(frozen=True)
class XfconfRef:
    """A single Xfconf property that backs a setting.

    ``property`` may contain ``{monitor}``; the adapter resolves it against the
    active monitor before reading or writing.
    """

    channel: str
    property: str
    type: str
    default: Any = None
    encoding: str = "plain"
    monitor_scoped: bool = False

    def resolved(self, monitor_key: str | None) -> tuple[str, str]:
        prop = self.property
        if "{monitor}" in prop:
            prop = prop.format(monitor=monitor_key or "monitor0")
        return self.channel, prop


@dataclass(frozen=True)
class SettingDef:
    id: str
    module: str
    kind: Kind
    label: str
    description: str
    risk: Risk = Risk.LOW
    requires_restart: bool = False
    choices: tuple[Choice, ...] = ()
    minimum: int | float | None = None
    maximum: int | float | None = None
    step: int | float = 1
    default: Any = None
    unit: str = ""
    xfconf: XfconfRef | None = None
    advanced: bool = False
    confirm: bool = False
    allow_none: bool = False
    scopes: tuple[str, ...] = ()
    """Reload scopes after a successful write (e.g. ``wallpaper``, ``panel``)."""


@dataclass
class SettingState:
    definition: SettingDef
    support: Support
    reason: str = ""
    value: Any = None
    locked: bool = False
    choices: tuple[Choice, ...] = ()
    refs: tuple[XfconfRef, ...] = ()
    files: tuple[str, ...] = ()
    unset: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.definition.id

    @property
    def xfconf_keys(self) -> tuple[tuple[str, str], ...]:
        return tuple((ref.channel, ref.property) for ref in self.refs)

    @property
    def supported(self) -> bool:
        return self.support is not Support.UNSUPPORTED

    @property
    def editable(self) -> bool:
        return self.supported and not self.locked and self.definition.kind is not Kind.ACTION


@dataclass(frozen=True)
class ModuleInfo:
    id: str
    label: str
    icon: str
    support: Support
    summary: str
    reason: str = ""


_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on", "si", "sí", "enabled"}:
        return True
    if text in {"0", "false", "no", "off", "disabled"}:
        return False
    raise ValueError(f"not a boolean: {value!r}")


def _choice_match(choices: tuple[Choice, ...], value: Any) -> Any | None:
    for choice in choices:
        if choice.value == value:
            return choice.value
    if isinstance(value, str):
        low = value.strip().lower()
        for choice in choices:
            if str(choice.value).lower() == low or choice.label.lower() == low:
                return choice.value
    return None


def normalize_value(definition: SettingDef, value: Any) -> Any:
    """Validate and canonicalize a user/CLI/profile value.

    Raises ``ValueError`` with a human-readable reason on invalid input.
    """
    kind = definition.kind
    if kind is Kind.ACTION:
        raise ValueError(f"setting {definition.id} is an action, not a value")

    if value is None:
        if definition.allow_none:
            return None
        if definition.default is not None:
            return definition.default
        raise ValueError(f"setting {definition.id} does not accept a null value")

    if kind is Kind.BOOL:
        return _as_bool(value)

    if kind is Kind.INT:
        if isinstance(value, bool):
            raise ValueError(f"{definition.id} expects an integer")
        try:
            number = int(str(value).strip(), 10)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{definition.id} expects an integer, got {value!r}") from exc
        _check_range(definition, number)
        return number

    if kind is Kind.FLOAT:
        try:
            decimal = float(str(value).strip().replace(",", "."))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{definition.id} expects a number, got {value!r}") from exc
        _check_range(definition, decimal)
        return decimal

    if kind is Kind.CHOICE:
        matched = _choice_match(definition.choices, value)
        if matched is None:
            allowed = ", ".join(str(choice.value) for choice in definition.choices)
            raise ValueError(f"{definition.id} expects one of: {allowed}")
        return matched

    if kind is Kind.COLOR:
        text = str(value).strip()
        if not _COLOR_RE.match(text):
            raise ValueError(f"{definition.id} expects a color like #rrggbb")
        return text.lower()

    if kind in (Kind.STRING, Kind.FONT, Kind.PATH):
        text = str(value).strip()
        if not text:
            raise ValueError(f"{definition.id} does not accept an empty value")
        return text

    raise ValueError(f"unknown kind for {definition.id}: {kind}")


def _check_range(definition: SettingDef, number: int | float) -> None:
    if definition.minimum is not None and number < definition.minimum:
        raise ValueError(f"{definition.id} must be >= {definition.minimum}")
    if definition.maximum is not None and number > definition.maximum:
        raise ValueError(f"{definition.id} must be <= {definition.maximum}")


def color_to_rgb(text: str) -> tuple[float, float, float, float]:
    """#rrggbb / #rrggbbaa -> (r, g, b, a) floats in 0..1."""
    raw = text.lstrip("#")
    if len(raw) == 6:
        raw += "ff"
    return tuple(int(raw[i : i + 2], 16) / 255.0 for i in (0, 2, 4, 6))  # type: ignore[return-value]


def rgb_to_color(rgba: tuple[float, float, float, float]) -> str:
    r, g, b, a = rgba
    parts = [round(max(0.0, min(1.0, c)) * 255) for c in (r, g, b, a)]
    if parts[3] >= 255:
        return "#{:02x}{:02x}{:02x}".format(*parts[:3])
    return "#{:02x}{:02x}{:02x}{:02x}".format(*parts)
