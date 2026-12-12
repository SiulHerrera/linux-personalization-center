"""GNOME adapter scaffold.

GNOME is detected and reported on the dashboard, but this release does not
apply GNOME changes: the XFCE backend is the only one validated on the
reference machine. Refusing to write is safer than shipping untested gsettings
operations. A future adapter can reuse the settings model, backups and history.
"""

from __future__ import annotations

from lpc.adapters.base import UnsupportedAdapter
from lpc.core.capabilities import EnvironmentInfo
from lpc.core.model import ModuleInfo, Support


class GnomeAdapter(UnsupportedAdapter):
    def __init__(self, env: EnvironmentInfo | None = None, dry_run: bool = False):
        super().__init__(
            "GNOME was detected, but this LPC release only applies and verifies XFCE 4.18 "
            "settings. Writes are intentionally disabled to avoid untested changes; the "
            "dashboard still reports the environment.",
            env=env,
            adapter_id="gnome",
            name="GNOME (read-only)",
        )
        self.dry_run = dry_run

    def modules(self) -> list[ModuleInfo]:
        modules = super().modules()
        return [
            ModuleInfo(
                module.id,
                module.label,
                module.icon,
                Support.PARTIAL if module.id in ("dashboard", "profiles") else Support.UNSUPPORTED,
                module.summary,
                "GNOME backend not validated in this release" if module.id not in ("dashboard", "profiles") else "",
            )
            for module in modules
        ]
