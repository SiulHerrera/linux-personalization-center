"""Shared test helpers: isolated HOME/XDG and a fake Xfconf backend."""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from gi.repository import GLib

from lpc.adapters.base import BaseAdapter
from lpc.core.capabilities import EnvironmentInfo
from lpc.core.errors import AdapterError
from lpc.core.model import (
    Choice,
    Kind,
    Risk,
    SettingDef,
    SettingState,
    Support,
    XfconfRef,
)
from lpc.core.xfconf import XfValue


class FakeXfconf:
    """In-memory implementation of the small XfconfClient surface LPC uses."""

    def __init__(self):
        self.data: dict[tuple[str, str], GLib.Variant] = {}
        self.locked: set[tuple[str, str]] = set()

    def get(self, channel: str, prop: str) -> XfValue:
        key = (channel, prop)
        if key not in self.data:
            raise AdapterError(f"no such property {channel}{prop}")
        variant = self.data[key]
        return XfValue(variant.get_type_string(), variant, variant.unpack())

    def set(self, channel: str, prop: str, variant: GLib.Variant) -> None:
        self.data[(channel, prop)] = variant

    def reset(self, channel: str, prop: str, recursive: bool = False) -> None:
        self.data.pop((channel, prop), None)

    def exists(self, channel: str, prop: str) -> bool:
        return (channel, prop) in self.data

    def is_locked(self, channel: str, prop: str) -> bool:
        return (channel, prop) in self.locked

    def get_all(self, channel: str) -> dict[str, XfValue]:
        return {
            prop: XfValue(v.get_type_string(), v, v.unpack())
            for (chan, prop), v in self.data.items()
            if chan == channel
        }

    def list_channels(self) -> list[str]:
        return sorted({chan for chan, _ in self.data})

    def subscribe(self, callback):
        return 0

    def unsubscribe(self, handler_id: int) -> None:
        return None


def fake_environment(**overrides) -> EnvironmentInfo:
    data = {
        "hostname": "test",
        "user": "tester",
        "distro": "Test Linux",
        "desktop": "Fake",
        "desktop_kind": "fake",
        "desktop_version": "1.0",
        "session_type": "x11",
        "ram_total": "8 GiB",
        "python_version": "3.11",
    }
    data.update(overrides)
    return EnvironmentInfo(**data)


@contextmanager
def isolated_home():
    with tempfile.TemporaryDirectory(prefix="lpc-test-") as tmp:
        root = Path(tmp)
        env = {
            "HOME": str(root),
            "XDG_CONFIG_HOME": str(root / "config"),
            "XDG_STATE_HOME": str(root / "state"),
            "XDG_DATA_HOME": str(root / "data"),
            "XDG_CACHE_HOME": str(root / "cache"),
            "LPC_DRY_RUN": "0",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            for key in ("LPC_CONFIG_HOME", "LPC_STATE_HOME", "LPC_DATA_HOME", "LPC_CACHE_HOME"):
                os.environ.pop(key, None)
            yield root


def make_defs() -> list[tuple[SettingDef, XfconfRef, Support]]:
    return [
        (
            SettingDef(
                id="demo.int",
                module="demo",
                kind=Kind.INT,
                label="Integer",
                description="An integer",
                minimum=0,
                maximum=10,
                default=1,
            ),
            XfconfRef("test", "/int", "i"),
            Support.SUPPORTED,
        ),
        (
            SettingDef(
                id="demo.text",
                module="demo",
                kind=Kind.STRING,
                label="Text",
                description="Some text",
                default="hello",
            ),
            XfconfRef("test", "/text", "s"),
            Support.SUPPORTED,
        ),
        (
            SettingDef(
                id="demo.bool",
                module="demo",
                kind=Kind.BOOL,
                label="Boolean",
                description="A boolean",
                default=False,
            ),
            XfconfRef("test", "/bool", "b"),
            Support.SUPPORTED,
        ),
        (
            SettingDef(
                id="demo.choice",
                module="demo",
                kind=Kind.CHOICE,
                label="Choice",
                description="A choice",
                choices=(Choice(1, "One"), Choice(2, "Two")),
                default=1,
            ),
            XfconfRef("test", "/choice", "i"),
            Support.SUPPORTED,
        ),
        (
            SettingDef(
                id="demo.restart",
                module="demo",
                kind=Kind.INT,
                label="Needs restart",
                description="An integer that needs a restart",
                default=5,
                requires_restart=True,
                risk=Risk.MEDIUM,
            ),
            XfconfRef("test", "/restart", "i"),
            Support.SUPPORTED,
        ),
        (
            SettingDef(
                id="demo.font",
                module="demo",
                kind=Kind.FONT,
                label="Font",
                description="A font",
                default="Sans 10",
            ),
            XfconfRef("test", "/font", "s"),
            Support.SUPPORTED,
        ),
        (
            SettingDef(
                id="demo.unsupported",
                module="demo",
                kind=Kind.STRING,
                label="Unsupported",
                description="Not available",
                default="",
            ),
            XfconfRef("test", "/unsupported", "s"),
            Support.UNSUPPORTED,
        ),
        (
            SettingDef(
                id="demo.action",
                module="demo",
                kind=Kind.ACTION,
                label="Action",
                description="An action",
            ),
            XfconfRef("test", "/action", "s"),
            Support.SUPPORTED,
        ),
    ]


class FakeAdapter(BaseAdapter):
    id = "fake"
    name = "Fake"
    writable = True

    def __init__(self, client: FakeXfconf):
        super().__init__(env=fake_environment())
        self.client = client
        self.defs = make_defs()
        self.fail_write: str | None = None
        self.fail_verify = False
        self.reload_calls: list[set[str]] = []

    def settings(self, module: str | None = None) -> list[SettingState]:
        states = []
        for definition, ref, support in self.defs:
            try:
                value = self.client.get(ref.channel, ref.property).value
            except AdapterError:
                value = definition.default
            if module and definition.module != module:
                continue
            states.append(
                SettingState(
                    definition=definition,
                    support=support,
                    value=value,
                    choices=definition.choices,
                    refs=(ref,),
                )
            )
        return states

    def write(self, state: SettingState, value) -> None:
        if self.fail_write == state.id:
            raise AdapterError("write failed on purpose")
        ref = state.refs[0]
        if value is None:
            self.client.reset(ref.channel, ref.property)
            return
        variant = GLib.Variant(ref.type, value)
        self.client.set(ref.channel, ref.property, variant)

    def verify(self, state: SettingState, value) -> bool:
        if self.fail_verify:
            return False
        ref = state.refs[0]
        try:
            current = self.client.get(ref.channel, ref.property).value
        except AdapterError:
            return value is None
        return current == value

    def reload(self, scopes) -> None:
        self.reload_calls.append(set(scopes))

    def restart_panel(self) -> None:
        self.reload_calls.append({"restart"})
