"""Typed exceptions used across LPC.

The UI turns these into localized messages; the CLI maps them to exit codes.
No traceback is ever shown to end users unless --debug is used.
"""

from __future__ import annotations


class LpcError(Exception):
    """Base class for all expected LPC failures."""

    exit_code = 1


class AdapterError(LpcError):
    """The desktop adapter or its backend (D-Bus, xfconf, tool) failed."""


class UnsupportedError(LpcError):
    """The requested operation is not supported in the detected environment."""

    exit_code = 3


class ValidationError(LpcError):
    """A setting id or value failed validation before touching the system."""

    exit_code = 2


class BackupError(LpcError):
    """A snapshot could not be created or restored."""


class ProfileError(LpcError):
    """A profile file is malformed, unsupported or incompatible."""

    exit_code = 2


class AssetError(LpcError):
    """Theme/font installation or removal failed."""


class DryRun(LpcError):
    """Raised internally to stop a write path during a dry run."""
