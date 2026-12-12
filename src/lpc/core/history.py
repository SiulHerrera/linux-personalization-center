"""Append-only change history (JSON Lines).

Every applied change produces an entry with the old/new canonical values, the
backup that can undo it and the outcome. The UI and CLI read this file to show
what happened and to offer "revert last change".
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lpc.core import paths
from lpc.core.logs import get_logger

log = get_logger("history")


@dataclass
class HistoryEntry:
    timestamp: str
    kind: str
    status: str
    setting_id: str
    module: str
    old: Any
    new: Any
    backup_id: str | None = None
    detail: str = ""
    origin: str = "gui"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.timestamp,
            "kind": self.kind,
            "status": self.status,
            "setting_id": self.setting_id,
            "module": self.module,
            "old": self.old,
            "new": self.new,
            "backup_id": self.backup_id,
            "detail": self.detail,
            "origin": self.origin,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HistoryEntry:
        return cls(
            timestamp=str(data.get("ts", "")),
            kind=str(data.get("kind", "apply")),
            status=str(data.get("status", "applied")),
            setting_id=str(data.get("setting_id", "")),
            module=str(data.get("module", "")),
            old=data.get("old"),
            new=data.get("new"),
            backup_id=data.get("backup_id"),
            detail=str(data.get("detail", "")),
            origin=str(data.get("origin", "gui")),
        )


class History:
    def __init__(self, path: Path | None = None):
        self.path = path or paths.history_file()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(
        self,
        kind: str,
        setting_id: str,
        old: Any,
        new: Any,
        *,
        module: str = "",
        status: str = "applied",
        backup_id: str | None = None,
        detail: str = "",
        origin: str = "gui",
    ) -> HistoryEntry:
        entry = HistoryEntry(
            timestamp=datetime.now(UTC).isoformat(timespec="seconds"),
            kind=kind,
            status=status,
            setting_id=setting_id,
            module=module,
            old=old,
            new=new,
            backup_id=backup_id,
            detail=detail,
            origin=origin,
        )
        try:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            log.error("Could not append history entry: %s", exc)
        return entry

    def entries(self, limit: int | None = None) -> list[HistoryEntry]:
        if not self.path.is_file():
            return []
        entries: list[HistoryEntry] = []
        try:
            for line in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    entries.append(HistoryEntry.from_dict(json.loads(line)))
                except json.JSONDecodeError:
                    log.warning("Skipping malformed history line")
        except OSError as exc:
            log.error("Could not read history: %s", exc)
            return []
        entries.reverse()  # newest first
        return entries[:limit] if limit else entries

    def last_applied(self) -> HistoryEntry | None:
        for entry in self.entries():
            if entry.status in ("applied", "partial") and entry.kind in ("apply", "install", "remove"):
                return entry
        return None

    def last_batch_backup(self) -> str | None:
        """Backup id of the most recent applied batch."""
        last = self.last_applied()
        return last.backup_id if last else None
