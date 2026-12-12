"""Application service: one core shared by the GUI and the CLI.

Every write is transactional in spirit: validate everything first, snapshot the
affected properties/files, write, read back and verify, record history, and
roll back automatically on any failure. Browser-only concerns (dialogs,
threads) stay in the UI.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lpc import __version__
from lpc.adapters.base import BaseAdapter
from lpc.adapters.registry import select_adapter
from lpc.core import paths
from lpc.core.backups import BackupManager
from lpc.core.capabilities import EnvironmentInfo, detect_environment
from lpc.core.config import Config
from lpc.core.errors import AdapterError, LpcError, ValidationError
from lpc.core.history import History, HistoryEntry
from lpc.core.logs import get_logger, tail
from lpc.core.model import SettingState, Support, normalize_value
from lpc.core.profiles import (
    ProfilePlan,
    build_profile,
    export_profile,
    load_profile,
    plan_profile,
)

if TYPE_CHECKING:  # pragma: no cover
    from lpc.core.assets import AssetManager

log = get_logger("service")


@dataclass
class ApplyResult:
    applied: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    planned: dict[str, Any] = field(default_factory=dict)
    backup_id: str | None = None
    dry_run: bool = False
    requires_restart: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.failed and not self.error

    @property
    def changed_count(self) -> int:
        return len(self.applied) if not self.dry_run else len(self.planned)


@dataclass
class ProfileOutcome:
    plan: ProfilePlan
    result: ApplyResult | None = None


class LpcService:
    def __init__(
        self,
        adapter: BaseAdapter | None = None,
        config: Config | None = None,
        env: EnvironmentInfo | None = None,
        dry_run: bool | None = None,
        backups: BackupManager | None = None,
        history: History | None = None,
    ):
        paths.ensure_dirs()
        self.config = config or Config()
        if dry_run is None:
            dry_run = os.environ.get("LPC_DRY_RUN", "").lower() in ("1", "true", "yes", "on")
        self.dry_run = bool(dry_run)
        self._env = env
        self.adapter = adapter or select_adapter(env=env, dry_run=self.dry_run)
        if self._env is None:
            self._env = self.adapter.environment()
        self.history = history or History()
        retention = int(self.config.get("backups.retention", 50) or 50)
        self.backups = backups or BackupManager(
            getattr(self.adapter, "client", None), retention=retention
        )
        self._assets: AssetManager | None = None

    # ------------------------------------------------------------------
    # Environment / capabilities
    # ------------------------------------------------------------------
    def environment(self) -> EnvironmentInfo:
        if self._env is None:
            self._env = detect_environment()
        return self._env

    def modules(self):
        return self.adapter.modules()

    def module(self, module_id: str):
        for module in self.modules():
            if module.id == module_id:
                return module
        return None

    def settings(self, module: str | None = None) -> list[SettingState]:
        try:
            return self.adapter.settings(module)
        except Exception as exc:  # never let a broken backend kill the UI
            log.error("Could not read settings: %s", exc)
            return []

    def state_map(self) -> dict[str, SettingState]:
        return {state.id: state for state in self.settings()}

    def state(self, setting_id: str) -> SettingState | None:
        return self.state_map().get(setting_id)

    @property
    def assets(self):
        if self._assets is None:
            from lpc.core.assets import AssetManager

            self._assets = AssetManager(self)
        return self._assets

    def capabilities(self) -> dict[str, Any]:
        settings = []
        for state in self.settings():
            definition = state.definition
            settings.append(
                {
                    "id": definition.id,
                    "module": definition.module,
                    "kind": definition.kind.value,
                    "label": definition.label,
                    "description": definition.description,
                    "support": state.support.value,
                    "reason": state.reason,
                    "risk": definition.risk.value,
                    "requires_restart": definition.requires_restart,
                    "locked": state.locked,
                    "value": state.value,
                    "unset": state.unset,
                    "choices": [{"value": c.value, "label": c.label} for c in state.choices],
                }
            )
        return {
            "app": "lpc",
            "version": __version__,
            "environment": self.environment().to_dict(),
            "adapter": {"id": self.adapter.id, "name": self.adapter.name},
            "modules": [
                {
                    "id": module.id,
                    "label": module.label,
                    "support": module.support.value,
                    "summary": module.summary,
                    "reason": module.reason,
                }
                for module in self.modules()
            ],
            "settings": settings,
        }

    # ------------------------------------------------------------------
    # Apply
    # ------------------------------------------------------------------
    def apply(
        self,
        changes: dict[str, Any],
        origin: str = "gui",
        reason: str = "",
        restart: bool = False,
    ) -> ApplyResult:
        if not changes:
            return ApplyResult(dry_run=self.dry_run)

        states = self.state_map()
        normalized: dict[str, Any] = {}
        problems: list[str] = []
        for setting_id, raw in changes.items():
            state = states.get(setting_id)
            if state is None:
                problems.append(f"unknown setting: {setting_id}")
                continue
            definition = state.definition
            if definition.kind.value == "action":
                problems.append(f"{setting_id} is an action, not a setting")
                continue
            if state.support is Support.UNSUPPORTED:
                problems.append(f"{setting_id}: {state.reason or 'not supported'}")
                continue
            if state.locked:
                problems.append(f"{setting_id}: locked by the desktop")
                continue
            try:
                normalized[setting_id] = normalize_value(definition, raw)
            except ValueError as exc:
                problems.append(str(exc))
        if problems:
            raise ValidationError("; ".join(problems))

        # Keep only real differences, but always apply explicit requests.
        effective: dict[str, Any] = {}
        for setting_id, value in normalized.items():
            state = states[setting_id]
            if value != state.value:
                effective[setting_id] = value
                continue
            # Some settings own external state in addition to Xfconf (the panel
            # color also lives in a managed gtk.css block). If that side state
            # drifted, re-apply instead of silently doing nothing: a stale CSS
            # block would keep overriding the panel color forever.
            if state.files:
                try:
                    if not self.adapter.verify(state, value):
                        effective[setting_id] = value
                except Exception as exc:  # pragma: no cover - backend dependent
                    log.warning("Could not verify %s before applying: %s", setting_id, exc)
        if not effective:
            return ApplyResult(
                dry_run=self.dry_run,
                requires_restart=[],
            )

        pending_restart = [
            setting_id
            for setting_id in effective
            if states[setting_id].definition.requires_restart
        ]

        if self.dry_run:
            return ApplyResult(
                planned=effective,
                dry_run=True,
                requires_restart=pending_restart,
            )

        refs = []
        seen: set[tuple[str, str]] = set()
        files: list[Path] = []
        scopes: set[str] = set()
        for setting_id in effective:
            state = states[setting_id]
            for ref in state.refs:
                key = (ref.channel, ref.property)
                if key not in seen:
                    seen.add(key)
                    refs.append(ref)
            files.extend(Path(item) for item in state.files)
            scopes.update(state.definition.scopes)

        backup = self.backups.create(
            reason or f"Apply: {', '.join(sorted(effective))}",
            refs=refs,
            files=files,
            setting_ids=effective.keys(),
            scopes=scopes,
        )

        try:
            for setting_id, value in effective.items():
                self.adapter.write(states[setting_id], value)
            self.adapter.reload(scopes)
            failures: dict[str, str] = {}
            for setting_id, value in effective.items():
                try:
                    verified = self.adapter.verify(states[setting_id], value)
                except Exception as exc:  # pragma: no cover - backend dependent
                    log.error("Verification error for %s: %s", setting_id, exc)
                    verified = False
                if not verified:
                    failures[setting_id] = "verification failed (value was not applied)"
            if failures:
                raise AdapterError(
                    "one or more settings failed verification: "
                    + ", ".join(sorted(failures))
                )
        except Exception as exc:
            log.error("Apply failed, rolling back %s: %s", backup.id, exc)
            rollback_error = ""
            try:
                self.backups.restore(backup.id)
                self.adapter.reload(scopes)
            except Exception as rollback_exc:  # pragma: no cover - backend dependent
                rollback_error = str(rollback_exc)
                log.error("Rollback failed: %s", rollback_exc)
            for setting_id, value in effective.items():
                self.history.append(
                    "apply",
                    setting_id,
                    states[setting_id].value,
                    value,
                    module=states[setting_id].definition.module,
                    status="failed",
                    backup_id=backup.id,
                    detail=str(exc) + (f" | rollback: {rollback_error}" if rollback_error else ""),
                    origin=origin,
                )
            return ApplyResult(
                failed={setting_id: str(exc) for setting_id in effective},
                backup_id=backup.id,
                dry_run=False,
                requires_restart=[],
                error=str(exc),
            )

        for setting_id, value in effective.items():
            state = states[setting_id]
            self.history.append(
                "apply",
                setting_id,
                state.value,
                value,
                module=state.definition.module,
                status="applied",
                backup_id=backup.id,
                origin=origin,
            )
        self.backups.prune()
        if restart and any(state.definition.module == "panel" for state in (states[i] for i in effective)):
            self.restart_panel()
            pending_restart = []
        return ApplyResult(
            applied=sorted(effective),
            backup_id=backup.id,
            dry_run=False,
            requires_restart=pending_restart,
        )

    def set_one(
        self,
        setting_id: str,
        value: Any,
        origin: str = "cli",
        restart: bool = False,
    ) -> ApplyResult:
        return self.apply({setting_id: value}, origin=origin, restart=restart)

    # ------------------------------------------------------------------
    # Revert / restore
    # ------------------------------------------------------------------
    def revert_last(self, origin: str = "gui", restart: bool = False) -> ApplyResult:
        last = self.history.last_applied()
        if last is None or not last.backup_id:
            raise LpcError("there is no applied change with a backup to revert")
        return self.restore_backup(last.backup_id, origin=origin, restart=restart)

    def restore_backup(self, backup_id: str, origin: str = "gui", restart: bool = False) -> ApplyResult:
        backup = self.backups.get(backup_id)
        if backup is None:
            raise LpcError(f"backup not found: {backup_id}")
        if self.dry_run:
            return ApplyResult(planned={"<restore>": backup_id}, dry_run=True)

        related: list[HistoryEntry] = [
            entry
            for entry in self.history.entries()
            if entry.backup_id == backup_id and entry.status in ("applied", "partial")
        ]
        self.backups.restore(backup_id)
        self.adapter.reload(backup.scopes)
        for entry in related:
            self.history.append(
                "revert",
                entry.setting_id,
                entry.new,
                entry.old,
                module=entry.module,
                status="reverted",
                backup_id=backup_id,
                origin=origin,
            )
        if restart and "panel" in backup.scopes:
            self.restart_panel()
        return ApplyResult(applied=[entry.setting_id for entry in related], backup_id=backup_id)

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------
    def export_profile(self, path: Path) -> Path:
        data = build_profile(self.settings(), self.environment().to_dict())
        return export_profile(Path(path).expanduser(), data)

    def import_profile(
        self,
        path: Path,
        apply: bool = False,
        origin: str = "cli",
        restart: bool = False,
    ) -> ProfileOutcome:
        data = load_profile(Path(path).expanduser())
        plan = plan_profile(data, self.state_map(), source=Path(path))
        result = None
        if apply and plan.values:
            result = self.apply(
                plan.values,
                origin=origin,
                reason=f"Profile: {Path(path).name}",
                restart=restart,
            )
        return ProfileOutcome(plan=plan, result=result)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def lock_now(self) -> None:
        if self.dry_run:
            log.info("Dry run: would lock the session")
            return
        try:
            from gi.repository import Gio

            proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                None,
                "org.freedesktop.ScreenSaver",
                "/org/freedesktop/ScreenSaver",
                "org.freedesktop.ScreenSaver",
                None,
            )
            proxy.call_sync("Lock", None, Gio.DBusCallFlags.NONE, 5000, None)
        except Exception as exc:
            raise AdapterError(f"could not lock the session: {exc}") from exc

    def restart_panel(self) -> None:
        self.adapter.restart_panel()

    def logs(self, lines: int = 200) -> str:
        return tail(lines)

    def doctor(self) -> list[tuple[str, bool, str]]:
        checks: list[tuple[str, bool, str]] = []
        checks.append(("Session bus", True, "available" if os.environ.get("DBUS_SESSION_BUS_ADDRESS") else "unknown"))
        checks.append(("Desktop adapter", self.adapter.id != "unsupported", f"{self.adapter.id} ({self.adapter.name})"))
        checks.append(("Writes enabled", not self.dry_run, "dry-run mode" if self.dry_run else "enabled"))
        checks.append(("Backup directory", os.access(self.backups.root, os.W_OK), str(self.backups.root)))
        checks.append(("State directory", os.access(paths.state_dir(), os.W_OK), str(paths.state_dir())))
        checks.append(
            (
                "freedesktop color-scheme",
                True,
                "read-only preference; XFCE does not provide a global switch",
            )
        )
        return checks

    def close(self) -> None:
        self.adapter.close()
