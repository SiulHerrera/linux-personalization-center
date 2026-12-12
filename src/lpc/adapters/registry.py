"""Adapter selection based on the detected desktop session."""

from __future__ import annotations

import os

from lpc.adapters.base import BaseAdapter, UnsupportedAdapter
from lpc.core.capabilities import EnvironmentInfo, detect_environment
from lpc.core.logs import get_logger

log = get_logger("registry")


def select_adapter(env: EnvironmentInfo | None = None, dry_run: bool = False) -> BaseAdapter:
    env = env or detect_environment()
    forced = os.environ.get("LPC_FORCE_DESKTOP", "").strip().lower()
    kind = forced or env.desktop_kind

    if kind == "xfce":
        try:
            from lpc.adapters.xfce import XfceAdapter

            adapter = XfceAdapter(env=env, dry_run=dry_run)
            log.info("Using XFCE adapter")
            return adapter
        except Exception as exc:
            log.error("XFCE detected but the adapter could not start: %s", exc)
            return UnsupportedAdapter(
                f"XFCE was detected but Xfconf is unavailable: {exc}",
                env=env,
                adapter_id="xfce-unavailable",
                name="XFCE (unavailable)",
            )

    if kind == "gnome":
        from lpc.adapters.gnome import GnomeAdapter

        return GnomeAdapter(env=env, dry_run=dry_run)

    if kind == "kde":
        from lpc.adapters.kde import KdeAdapter

        return KdeAdapter(env=env, dry_run=dry_run)

    return UnsupportedAdapter(
        "No supported desktop session was detected. LPC currently implements and validates "
        "the XFCE 4.18 backend; the dashboard remains available.",
        env=env,
    )
