"""Backups: logical Xfconf snapshots + file copies, with safe restore.

Every write performed by LPC goes through :class:`BackupManager`. A backup is
self-contained under ``~/.config/lpc/backups/<id>/`` and records:

  * xfconf properties (channel, key, whether it existed, GVariant type + text),
  * touched files (copied bytes, sha256, mode),
  * paths created by the operation (fonts/themes) to delete on revert,
  * directories renamed aside before an overwrite (theme reinstall).

Restoring uses xfconfd (``SetProperty``/``ResetProperty``) instead of editing
channel XML behind the daemon's back. Files are restored atomically.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lpc import __version__
from lpc.core import paths
from lpc.core.errors import BackupError
from lpc.core.logs import get_logger
from lpc.core.model import XfconfRef
from lpc.core.xfconf import XfconfClient, parse_variant_text

log = get_logger("backups")

MANIFEST_NAME = "manifest.json"
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024

# Directories where LPC is allowed to delete things it created on revert.
_WRITABLE_ROOTS = (
    "config_dir",
    "data_dir",
    "state_dir",
    "themes",
    "icons",
    "fonts",
    "autostart",
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class BackupTarget:
    xfconf: list[XfconfRef] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)
    created_paths: list[Path] = field(default_factory=list)
    renamed: list[tuple[Path, Path]] = field(default_factory=list)


@dataclass
class Backup:
    id: str
    created: datetime
    reason: str
    path: Path
    manifest: dict[str, Any]

    @property
    def xfconf_entries(self) -> list[dict[str, Any]]:
        return list(self.manifest.get("xfconf", []))

    @property
    def files(self) -> list[dict[str, Any]]:
        return list(self.manifest.get("files", []))

    @property
    def setting_ids(self) -> list[str]:
        return list(self.manifest.get("settings", []))

    @property
    def scopes(self) -> list[str]:
        return list(self.manifest.get("scopes", []))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_bytes(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp_name)
        raise


def _is_safe_to_delete(path: Path) -> bool:
    """Never delete arbitrary files: only under the user's home and known roots."""
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        return False
    home = Path.home().resolve()
    if resolved == home or home not in resolved.parents:
        return False
    candidates = [
        paths.config_dir(),
        paths.data_dir(),
        paths.state_dir(),
        home / ".themes",
        home / ".icons",
        home / ".fonts",
        home / ".local" / "share" / "themes",
        home / ".local" / "share" / "icons",
        home / ".local" / "share" / "fonts",
        paths.xdg_config_home() / "autostart",
        # gtk.css (and the managed accent/panel blocks) live here. Restoring a
        # backup that predates the file must be able to delete what LPC created.
        paths.xdg_config_home() / "gtk-3.0",
    ]
    for root in candidates:
        try:
            root_resolved = root.expanduser().resolve()
        except OSError:
            continue
        if resolved == root_resolved or root_resolved in resolved.parents:
            return True
    return False


class BackupManager:
    def __init__(self, xfconf: XfconfClient | None, root: Path | None = None, retention: int = 50):
        self.xfconf = xfconf
        self.root = root or paths.backups_dir()
        self.retention = max(1, retention)
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    def create(
        self,
        reason: str,
        refs: Iterable[XfconfRef] = (),
        files: Iterable[Path] = (),
        created_paths: Iterable[Path] = (),
        renamed: Iterable[tuple[Path, Path]] = (),
        setting_ids: Iterable[str] = (),
        scopes: Iterable[str] = (),
    ) -> Backup:
        now = _utcnow()
        backup_id = f"{now.strftime('%Y%m%dT%H%M%S')}-{os.urandom(3).hex()}"
        directory = self.root / backup_id
        directory.mkdir(parents=True, exist_ok=False)
        try:
            entries = self._snapshot_xfconf(refs, directory)
            file_entries = self._snapshot_files(files, directory)
            manifest = {
                "version": 1,
                "id": backup_id,
                "created": now.isoformat(),
                "app_version": __version__,
                "reason": reason,
                "settings": sorted(set(setting_ids)),
                "scopes": sorted(set(scopes)),
                "xfconf": entries,
                "files": file_entries,
                "created_paths": [str(Path(p).expanduser()) for p in created_paths],
                "renamed": [
                    {"original": str(Path(a).expanduser()), "backup": str(Path(b).expanduser())}
                    for a, b in renamed
                ],
            }
            _atomic_write_bytes(
                directory / MANIFEST_NAME,
                json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True).encode("utf-8"),
                0o600,
            )
            log.info("Created backup %s (%s)", backup_id, reason)
            return Backup(backup_id, now, reason, directory, manifest)
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def _snapshot_xfconf(self, refs: Iterable[XfconfRef], directory: Path) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for ref in refs:
            if self.xfconf is None:
                raise BackupError("cannot snapshot xfconf properties without an Xfconf client")
            key = (ref.channel, ref.property)
            if key in seen:
                continue
            seen.add(key)
            entry: dict[str, Any] = {
                "channel": ref.channel,
                "property": ref.property,
                "existed": False,
                "type": ref.type,
                "text": None,
                "locked": False,
            }
            try:
                value = self.xfconf.get(ref.channel, ref.property)
            except Exception:
                value = None
            if value is not None:
                entry.update(
                    existed=True,
                    type=value.type_string,
                    text=value.text,
                )
                try:
                    entry["locked"] = self.xfconf.is_locked(ref.channel, ref.property)
                except Exception:
                    entry["locked"] = False
            entries.append(entry)
        return entries

    def _snapshot_files(self, files: Iterable[Path], directory: Path) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        total = 0
        for index, raw_path in enumerate(files):
            path = Path(raw_path).expanduser()
            entry: dict[str, Any] = {
                "path": str(path),
                "existed": path.exists(),
                "stored": None,
                "sha256": None,
                "mode": None,
                "size": 0,
            }
            if path.exists():
                if not paths.is_under_home(path):
                    raise BackupError(f"refusing to back up a file outside HOME: {path}")
                size = path.stat().st_size
                if size > MAX_FILE_BYTES:
                    raise BackupError(f"file too large to back up safely ({size} bytes): {path}")
                total += size
                if total > MAX_TOTAL_BYTES:
                    raise BackupError("backup exceeds the maximum total size")
                stored_name = f"files/{index:03d}-{path.name}"
                destination = directory / stored_name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                entry.update(
                    stored=stored_name,
                    sha256=_sha256(path),
                    mode=path.stat().st_mode & 0o777,
                    size=size,
                )
            entries.append(entry)
        return entries

    # ------------------------------------------------------------------
    def list(self) -> list[Backup]:
        backups: list[Backup] = []
        if not self.root.is_dir():
            return backups
        for directory in self.root.iterdir():
            if not directory.is_dir():
                continue
            manifest_path = directory / MANIFEST_NAME
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                created = datetime.fromisoformat(manifest["created"])
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                log.warning("Skipping invalid backup directory %s", directory.name)
                continue
            backups.append(
                Backup(
                    id=manifest.get("id", directory.name),
                    created=created,
                    reason=manifest.get("reason", ""),
                    path=directory,
                    manifest=manifest,
                )
            )
        backups.sort(key=lambda item: item.created, reverse=True)
        return backups

    def get(self, backup_id: str) -> Backup | None:
        for backup in self.list():
            if backup.id == backup_id:
                return backup
        return None

    def latest(self) -> Backup | None:
        backups = self.list()
        return backups[0] if backups else None

    # ------------------------------------------------------------------
    def restore(self, backup_id: str, only_keys: set[tuple[str, str]] | None = None) -> Backup:
        backup = self.get(backup_id)
        if backup is None:
            raise BackupError(f"backup not found: {backup_id}")

        failures: list[str] = []
        if backup.xfconf_entries:
            if self.xfconf is None:
                raise BackupError("cannot restore xfconf properties without an Xfconf client")
            client = self.xfconf
            for entry in backup.xfconf_entries:
                channel, prop = entry["channel"], entry["property"]
                if only_keys is not None and (channel, prop) not in only_keys:
                    continue
                try:
                    if entry.get("existed"):
                        variant = parse_variant_text(entry["text"], entry.get("type"))
                        client.set(channel, prop, variant)
                    else:
                        client.reset(channel, prop, False)
                except Exception as exc:  # keep restoring the rest, report at the end
                    log.error("Could not restore xfconf %s %s: %s", channel, prop, exc)
                    failures.append(f"{channel}{prop}: {exc}")

        for entry in backup.files:
            path = Path(entry["path"]).expanduser()
            try:
                if entry.get("existed"):
                    stored = backup.path / entry["stored"]
                    data = stored.read_bytes()
                    _atomic_write_bytes(path, data, int(entry.get("mode") or 0o600))
                elif path.exists() and _is_safe_to_delete(path):
                    path.unlink()
            except OSError as exc:
                log.error("Could not restore file %s: %s", path, exc)
                failures.append(f"{path}: {exc}")

        for raw in backup.manifest.get("created_paths", []):
            path = Path(raw)
            try:
                if path.exists() and _is_safe_to_delete(path):
                    if path.is_dir():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
            except OSError as exc:
                failures.append(f"{path}: {exc}")

        for pair in backup.manifest.get("renamed", []):
            original = Path(pair["original"])
            stored = Path(pair["backup"])
            try:
                if not stored.exists():
                    continue
                if original.exists() and _is_safe_to_delete(original):
                    if original.is_dir():
                        shutil.rmtree(original)
                    else:
                        original.unlink()
                stored.parent.mkdir(parents=True, exist_ok=True)
                stored.rename(original)
            except OSError as exc:
                failures.append(f"{original}: {exc}")

        if failures:
            raise BackupError("restore completed with errors: " + "; ".join(failures))
        log.info("Restored backup %s", backup_id)
        return backup

    # ------------------------------------------------------------------
    def prune(self) -> Sequence[str]:
        backups = self.list()
        removed: list[str] = []
        for backup in backups[self.retention :]:
            if not _is_safe_to_delete(backup.path):
                continue
            shutil.rmtree(backup.path, ignore_errors=True)
            removed.append(backup.id)
        return removed

    def delete(self, backup_id: str) -> bool:
        backup = self.get(backup_id)
        if backup is None:
            return False
        if not _is_safe_to_delete(backup.path):
            raise BackupError(f"refusing to delete backup outside LPC directories: {backup.path}")
        shutil.rmtree(backup.path, ignore_errors=True)
        return True
