"""Generic file-based adapter (read-only fallback).

Kept as an explicit placeholder: editing configuration files without a known
desktop API is the last resort, and this release deliberately does not do it.
"""

from __future__ import annotations

from lpc.adapters.base import UnsupportedAdapter


class GenericAdapter(UnsupportedAdapter):
    def __init__(self, env=None, dry_run: bool = False):
        super().__init__(
            "No verified desktop API is available. LPC will not edit configuration files "
            "blindly; only the dashboard and profiles are available.",
            env=env,
            adapter_id="generic",
            name="Generic (read-only)",
        )
        self.dry_run = dry_run
