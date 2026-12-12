"""KDE Plasma adapter scaffold.

Plasma was not present on the reference machine. The adapter detects KDE and
reports it honestly, but does not issue kwriteconfig/plasma-apply-* calls that
have never been validated. The toolkit-independent core (profiles, backups,
history) is ready for a future implementation.
"""

from __future__ import annotations

from lpc.adapters.base import UnsupportedAdapter
from lpc.core.capabilities import EnvironmentInfo
from lpc.core.model import ModuleInfo, Support


class KdeAdapter(UnsupportedAdapter):
    def __init__(self, env: EnvironmentInfo | None = None, dry_run: bool = False):
        super().__init__(
            "KDE Plasma was detected, but this LPC release only applies and verifies XFCE 4.18 "
            "settings. Plasma writes (kwriteconfig/plasma-apply-*) are disabled until they can "
            "be implemented and tested on a Plasma system.",
            env=env,
            adapter_id="kde",
            name="KDE Plasma (read-only)",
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
                "KDE backend not validated in this release" if module.id not in ("dashboard", "profiles") else "",
            )
            for module in modules
        ]
