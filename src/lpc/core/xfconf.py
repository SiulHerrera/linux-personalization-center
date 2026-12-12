"""Thin, typed client for ``org.xfce.Xfconf`` over the session bus.

Verified against XFCE 4.18 on the reference machine:
  * GetProperty(channel, property) -> v
  * GetAllProperties(channel, prefix) -> a{sv}
  * SetProperty(channel, property, v)
  * ResetProperty(channel, property, recursive)
  * IsPropertyLocked(channel, property) -> b
  * PropertyChanged(channel, property, v) signal

Only Gio (PyGObject) is required. Writes are performed by xfconfd, which keeps
the channel XML files consistent; direct XML editing is never used.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from lpc.core.errors import AdapterError  # noqa: E402
from lpc.core.logs import get_logger  # noqa: E402

log = get_logger("xfconf")

BUS_NAME = "org.xfce.Xfconf"
OBJECT_PATH = "/org/xfce/Xfconf"
INTERFACE = "org.xfce.Xfconf"
DEFAULT_TIMEOUT_MS = 5000


@dataclass(frozen=True)
class XfValue:
    type_string: str
    variant: GLib.Variant
    value: Any

    @property
    def text(self) -> str:
        """Annotated GVariant text, suitable for durable snapshots."""
        return self.variant.print_(True)


def variant_from(type_string: str, value: Any) -> GLib.Variant:
    """Build a GVariant from a Python value and an explicit type string."""
    if isinstance(value, GLib.Variant):
        return value
    if type_string == "av":
        items = []
        raw_items = value or []
        for item in raw_items:
            if isinstance(item, GLib.Variant):
                items.append(item)
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                items.append(GLib.Variant(str(item[0]), item[1]))
            else:
                raise AdapterError("av values must be GVariant instances or (type, value) pairs")
        return GLib.Variant("av", items)
    try:
        return GLib.Variant(type_string, value)
    except TypeError as exc:
        raise AdapterError(f"cannot build GVariant {type_string!r} from {value!r}: {exc}") from exc


def parse_variant_text(text: str, type_string: str | None = None) -> GLib.Variant:
    """Parse annotated GVariant text produced by ``XfValue.text``."""
    try:
        return GLib.Variant.parse(None, text, None, None)
    except Exception:
        if type_string is None:
            raise
        return GLib.Variant.parse(GLib.VariantType(type_string), text, None, None)


class XfconfClient:
    def __init__(self, proxy: Gio.DBusProxy | None = None):
        self._proxy = proxy or self._create_proxy()
        self._subscriptions: list[int] = []

    @staticmethod
    def _create_proxy() -> Gio.DBusProxy:
        try:
            return Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                None,
                BUS_NAME,
                OBJECT_PATH,
                INTERFACE,
                None,
            )
        except GLib.Error as exc:
            raise AdapterError(
                "Cannot connect to org.xfce.Xfconf on the session bus. "
                "Is an XFCE session running and DBUS_SESSION_BUS_ADDRESS set?"
            ) from exc

    @classmethod
    def available(cls) -> bool:
        try:
            cls()
            return True
        except AdapterError:
            return False

    def _call(self, method: str, parameters: GLib.Variant | None) -> GLib.Variant:
        try:
            return self._proxy.call_sync(
                method, parameters, Gio.DBusCallFlags.NONE, DEFAULT_TIMEOUT_MS, None
            )
        except GLib.Error as exc:
            raise AdapterError(f"Xfconf {method} failed: {exc.message}") from exc

    def get(self, channel: str, prop: str) -> XfValue:
        result = self._call("GetProperty", GLib.Variant("(ss)", (channel, prop)))
        variant = result.get_child_value(0).get_variant()
        return XfValue(variant.get_type_string(), variant, variant.unpack())

    def get_all(self, channel: str) -> dict[str, XfValue]:
        result = self._call("GetAllProperties", GLib.Variant("(ss)", (channel, "")))
        dictionary = result.unpack()[0]
        values: dict[str, XfValue] = {}
        for key, raw in dictionary.items():
            variant = raw if isinstance(raw, GLib.Variant) else GLib.Variant("s", str(raw))
            values[key] = XfValue(variant.get_type_string(), variant, variant.unpack())
        return values

    def set(self, channel: str, prop: str, variant: GLib.Variant) -> None:
        self._call(
            "SetProperty",
            GLib.Variant("(ssv)", (channel, prop, variant)),
        )

    def reset(self, channel: str, prop: str, recursive: bool = False) -> None:
        self._call(
            "ResetProperty",
            GLib.Variant("(ssb)", (channel, prop, recursive)),
        )

    def exists(self, channel: str, prop: str) -> bool:
        result = self._call("PropertyExists", GLib.Variant("(ss)", (channel, prop)))
        return bool(result.unpack()[0])

    def is_locked(self, channel: str, prop: str) -> bool:
        result = self._call("IsPropertyLocked", GLib.Variant("(ss)", (channel, prop)))
        return bool(result.unpack()[0])

    def list_channels(self) -> list[str]:
        result = self._call("ListChannels", None)
        return list(result.unpack()[0])

    def subscribe(self, callback: Callable[[str, str, GLib.Variant], None]) -> int:
        """Subscribe to PropertyChanged. Returns a handler id for unsubscribe."""

        def _on_signal(_proxy, _sender, signal, params):
            if signal != "PropertyChanged":
                return
            try:
                channel, prop, variant = params.unpack()
            except Exception:  # pragma: no cover - defensive
                return
            callback(channel, prop, variant)

        handler_id = self._proxy.connect("g-signal", _on_signal)
        self._subscriptions.append(handler_id)
        return handler_id

    def unsubscribe(self, handler_id: int) -> None:
        if handler_id in self._subscriptions:
            self._proxy.disconnect(handler_id)
            self._subscriptions.remove(handler_id)
