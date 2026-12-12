"""Adapter interface and honest fallback for unsupported environments."""

from __future__ import annotations

from collections.abc import Iterable

from lpc.core.capabilities import EnvironmentInfo, detect_environment
from lpc.core.errors import UnsupportedError
from lpc.core.model import ModuleInfo, SettingDef, SettingState, Support


class BaseAdapter:
    id = "base"
    name = "Generic"
    writable = False

    def __init__(self, env: EnvironmentInfo | None = None, dry_run: bool = False):
        self.dry_run = dry_run
        self._env = env

    def environment(self) -> EnvironmentInfo:
        if self._env is None:
            self._env = detect_environment()
        return self._env

    def modules(self) -> list[ModuleInfo]:
        return []

    def settings(self, module: str | None = None) -> list[SettingState]:
        return []

    def reload(self, scopes: Iterable[str]) -> None:
        return None

    def restart_panel(self) -> None:
        raise UnsupportedError("restarting the panel is not supported by this adapter")

    def write(self, state: SettingState, value) -> None:
        raise UnsupportedError(f"writing {state.id} is not supported by this adapter")

    def verify(self, state: SettingState, value) -> bool:
        return True

    def close(self) -> None:
        return None


class UnsupportedAdapter(BaseAdapter):
    """Read-only adapter used when no verified backend is available."""

    def __init__(
        self,
        reason: str,
        env: EnvironmentInfo | None = None,
        adapter_id: str = "generic",
        name: str = "Generic",
    ):
        super().__init__(env=env)
        self.id = adapter_id
        self.name = name
        self.reason = reason

    def modules(self) -> list[ModuleInfo]:
        modules = [
            ("dashboard", "Dashboard", "view-dashboard-symbolic"),
            ("wallpaper", "Wallpaper", "preferences-desktop-wallpaper-symbolic"),
            ("appearance", "Colors and themes", "preferences-desktop-theme-symbolic"),
            ("lock", "Lock screen", "system-lock-screen-symbolic"),
            ("fonts", "Fonts", "preferences-desktop-font-symbolic"),
            ("panel", "Panel and taskbar", "preferences-desktop-panel-symbolic"),
            ("profiles", "Profiles and history", "document-save-symbolic"),
        ]
        result = []
        for module_id, label, icon in modules:
            supported = module_id in ("dashboard", "profiles")
            result.append(
                ModuleInfo(
                    id=module_id,
                    label=label,
                    icon=icon,
                    support=Support.SUPPORTED if supported else Support.UNSUPPORTED,
                    summary="Read-only information" if supported else "Not available",
                    reason="" if supported else self.reason,
                )
            )
        return result

    def settings(self, module: str | None = None) -> list[SettingState]:
        return []

    def write(self, state: SettingState, value) -> None:
        raise UnsupportedError(self.reason)

    def restart_panel(self) -> None:
        raise UnsupportedError(self.reason)


def pseudo_state(
    definition: SettingDef,
    support: Support,
    reason: str,
    value=None,
) -> SettingState:
    return SettingState(
        definition=definition,
        support=support,
        reason=reason,
        value=value,
        choices=definition.choices,
    )
