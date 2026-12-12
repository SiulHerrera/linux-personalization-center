"""Safe installation and removal of themes, cursors and user fonts.

All operations are reversible: overwritten files are backed up, new paths are
recorded for deletion on revert, and replaced theme directories are renamed
aside. Archives are treated as untrusted input (no absolute paths, no ``..``,
no links, size/count limits).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lpc.core import paths
from lpc.core.errors import AssetError
from lpc.core.logs import get_logger

if TYPE_CHECKING:  # pragma: no cover
    from lpc.core.service import LpcService

log = get_logger("assets")

MAX_ARCHIVE_BYTES = 500 * 1024 * 1024
MAX_ARCHIVE_FILES = 20000
FONT_SUFFIXES = {".ttf", ".otf", ".ttc", ".otc"}
_THEME_NAME_RE = re.compile(r"[^A-Za-z0-9._ +-]+")
_FONT_CACHE = Path.home() / ".cache" / "fontconfig"


@dataclass
class FontEntry:
    path: Path
    family: str
    style: str

    @property
    def user_installed(self) -> bool:
        return is_user_font(self.path)


@dataclass
class InstalledAsset:
    kind: str
    name: str
    path: Path
    backup_id: str | None = None


def user_font_dirs() -> list[Path]:
    return [Path.home() / ".local" / "share" / "fonts", Path.home() / ".fonts"]


def is_user_font(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    for root in user_font_dirs():
        try:
            root_resolved = root.resolve()
        except OSError:
            continue
        if root_resolved == resolved or root_resolved in resolved.parents:
            return True
    return False


def _run(command: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _sanitize_name(raw: str, fallback: str) -> str:
    name = _THEME_NAME_RE.sub("-", raw.strip()).strip(".- ")
    return (name or fallback)[:64]


def _archive_stem(path: Path) -> str:
    name = path.name
    for suffix in (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst", ".tgz", ".txz", ".tbz2", ".zip", ".tar"):
        if name.lower().endswith(suffix):
            return name[: -len(suffix)]
    return path.stem


def read_theme_name(root: Path, fallback: str) -> str:
    index = root / "index.theme"
    try:
        for line in index.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("name="):
                return _sanitize_name(line.split("=", 1)[1], fallback)
    except OSError:
        pass
    return _sanitize_name(fallback, "theme")


class AssetManager:
    def __init__(self, service: LpcService):
        self.service = service
        self.adapter = service.adapter

    # ------------------------------------------------------------------
    # Manifest
    # ------------------------------------------------------------------
    def _load_manifest(self) -> dict[str, Any]:
        import json

        path = paths.install_manifest_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
        return {"version": 1, "themes": [], "fonts": [], "cursors": []}

    def _save_manifest(self, data: dict[str, Any]) -> None:
        import json

        path = paths.install_manifest_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(path)

    def _record(self, kind: str, name: str, path: Path, backup_id: str | None) -> None:
        manifest = self._load_manifest()
        key = {"font": "fonts", "theme": "themes", "cursor": "cursors"}.get(kind, "themes")
        entry = {
            "kind": kind,
            "name": name,
            "path": str(path),
            "installed_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "backup_id": backup_id,
        }
        manifest.setdefault(key, []).append(entry)
        self._save_manifest(manifest)

    def installed(self) -> list[dict[str, Any]]:
        manifest = self._load_manifest()
        result: list[dict[str, Any]] = []
        for key in ("themes", "cursors"):
            result.extend(manifest.get(key, []))
        return result

    # ------------------------------------------------------------------
    # Fonts
    # ------------------------------------------------------------------
    def list_user_fonts(self) -> list[FontEntry]:
        proc = _run(["fc-list", "--format", "%{file}\t%{family}\t%{style}\n"], timeout=10.0)
        if not proc or proc.returncode != 0:
            return []
        entries: list[FontEntry] = []
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            path = Path(parts[0])
            if is_user_font(path):
                entries.append(FontEntry(path, parts[1], parts[2]))
        entries.sort(key=lambda entry: (entry.family.casefold(), entry.style.casefold()))
        return entries

    def install_fonts(self, files: list[Path], origin: str = "gui") -> list[Path]:
        sources = [Path(item).expanduser() for item in files]
        if not sources:
            raise AssetError("no font files selected")
        for source in sources:
            if not source.is_file():
                raise AssetError(f"font file not found: {source}")
            if source.suffix.lower() not in FONT_SUFFIXES:
                raise AssetError(f"unsupported font format: {source.suffix or source.name}")
            if source.stat().st_size > 50 * 1024 * 1024:
                raise AssetError(f"font file is suspiciously large: {source}")

        destination_dir = Path.home() / ".local" / "share" / "fonts" / "lpc"
        destination_dir.mkdir(parents=True, exist_ok=True)
        targets = [destination_dir / source.name for source in sources]

        existing = [target for target in targets if target.exists()]
        new_paths = [target for target in targets if not target.exists()]
        backup = self.service.backups.create(
            f"Install {len(sources)} font(s)",
            files=existing,
            created_paths=new_paths,
            setting_ids=[f"font:{target.name}" for target in targets],
            scopes=["fonts"],
        )
        installed: list[Path] = []
        try:
            for source, target in zip(sources, targets, strict=True):
                shutil.copy2(source, target)
                installed.append(target)
            self._refresh_font_cache()
            for target in installed:
                self.service.history.append(
                    "install",
                    f"font:{target.name}",
                    None,
                    str(target),
                    module="fonts",
                    backup_id=backup.id,
                    origin=origin,
                )
                self._record("font", target.name, target, backup.id)
        except Exception:
            self.service.backups.restore(backup.id)
            raise
        return installed

    def remove_font(self, path: Path, origin: str = "gui") -> None:
        target = Path(path).expanduser()
        if not target.is_file():
            raise AssetError(f"font not found: {target}")
        if not is_user_font(target):
            raise AssetError("only user fonts (under ~/.local/share/fonts or ~/.fonts) can be removed")
        backup_id = self.service.backups.create(
            f"Remove font {target.name}",
            files=[target],
            setting_ids=[f"font:{target.name}"],
            scopes=["fonts"],
        ).id
        try:
            target.unlink()
            self._refresh_font_cache()
        except OSError:
            self.service.backups.restore(backup_id)
            raise
        self.service.history.append(
            "remove",
            f"font:{target.name}",
            str(target),
            None,
            module="fonts",
            backup_id=backup_id,
            origin=origin,
        )

    def _refresh_font_cache(self) -> None:
        proc = _run(["fc-cache", "-f"], timeout=120.0)
        if proc is None or proc.returncode != 0:
            log.warning("fc-cache failed; fonts may not appear until the next cache refresh")

    def font_manager_command(self) -> str | None:
        for candidate in ("gnome-font-viewer", "font-manager", "fontforge"):
            if shutil.which(candidate):
                return candidate
        return None

    # ------------------------------------------------------------------
    # Themes
    # ------------------------------------------------------------------
    def install_theme(self, archive: Path, origin: str = "gui") -> InstalledAsset:
        archive = Path(archive).expanduser()
        if not archive.is_file():
            raise AssetError(f"archive not found: {archive}")
        with tempfile.TemporaryDirectory(prefix="lpc-theme-", dir=str(paths.cache_dir())) as temp:
            extracted = Path(temp) / "extracted"
            extracted.mkdir(parents=True)
            self._extract(archive, extracted)
            root = self._single_root(extracted)
            kind = self._detect_kind(root)
            if kind is None:
                raise AssetError(
                    "the archive does not look like a GTK/Xfwm4 theme, icon theme or cursor theme"
                )
            fallback = _archive_stem(archive)
            name = read_theme_name(root, fallback)
            if kind == "cursor":
                destination = paths.xdg_data_home() / "icons" / name
            else:
                destination = paths.xdg_data_home() / "themes" / name

            replacement = None
            if destination.exists():
                replacement = destination.with_name(
                    f"{destination.name}.lpc-backup-{datetime.now().strftime('%Y%m%d%H%M%S')}"
                )
            backup = self.service.backups.create(
                f"Install {kind} theme {name}",
                created_paths=[destination],
                renamed=[(destination, replacement)] if replacement else [],
                setting_ids=[f"{kind}:{name}"],
                scopes=["themes"],
            )
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                if replacement and destination.exists():
                    destination.rename(replacement)
                shutil.move(str(root), str(destination))
                self._verify_theme(destination, kind)
            except Exception:
                self.service.backups.restore(backup.id)
                raise
            self.service.history.append(
                "install",
                f"{kind}:{name}",
                None,
                str(destination),
                module="appearance",
                backup_id=backup.id,
                origin=origin,
            )
            self._record(kind, name, destination, backup.id)
            return InstalledAsset(kind=kind, name=name, path=destination, backup_id=backup.id)

    def remove_theme(self, kind: str, path: Path, origin: str = "gui") -> None:
        target = Path(path).expanduser()
        allowed_roots = [paths.xdg_data_home() / "themes", paths.xdg_data_home() / "icons"]
        if not any(root in target.parents for root in allowed_roots):
            raise AssetError("only themes installed in your user data directories can be removed")
        if not target.exists():
            raise AssetError(f"theme not found: {target}")
        stored = paths.config_dir() / "removed" / (
            f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{target.name}"
        )
        backup = self.service.backups.create(
            f"Remove {kind} theme {target.name}",
            renamed=[(target, stored)],
            setting_ids=[f"{kind}:{target.name}"],
            scopes=["themes"],
        )
        try:
            stored.parent.mkdir(parents=True, exist_ok=True)
            target.rename(stored)
        except OSError:
            self.service.backups.restore(backup.id)
            raise
        self.service.history.append(
            "remove",
            f"{kind}:{target.name}",
            str(target),
            None,
            module="appearance",
            backup_id=backup.id,
            origin=origin,
        )

    # ------------------------------------------------------------------
    def _detect_kind(self, root: Path) -> str | None:
        if (root / "cursors").is_dir():
            return "cursor"
        index = root / "index.theme"
        if index.is_file():
            try:
                text = index.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if "[Icon Theme]" in text and not (root / "gtk-3.0").is_dir():
                return "icon"
        if (root / "gtk-3.0").is_dir() or (root / "gtk-2.0").is_dir() or (root / "xfwm4").is_dir():
            return "theme"
        return None

    def _verify_theme(self, destination: Path, kind: str) -> None:
        if kind == "cursor" and not (destination / "cursors").is_dir():
            raise AssetError("cursor theme is missing its cursors/ directory")
        if kind == "theme" and not any(
            (destination / name).is_dir() for name in ("gtk-3.0", "gtk-4.0", "xfwm4", "gtk-2.0")
        ):
            raise AssetError("theme is missing gtk-3.0/gtk-4.0/xfwm4 directories")
        if kind == "icon" and not (destination / "index.theme").is_file():
            raise AssetError("icon theme is missing index.theme")

    @staticmethod
    def _single_root(extracted: Path) -> Path:
        entries = list(extracted.iterdir())
        if len(entries) == 1 and entries[0].is_dir():
            return entries[0]
        return extracted

    def _extract(self, archive: Path, target: Path) -> None:
        name = archive.name.lower()
        if name.endswith(".zip"):
            self._extract_zip(archive, target)
            return
        if name.endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2")):
            self._extract_tar(archive, target)
            return
        raise AssetError("unsupported archive format (use .zip, .tar, .tar.gz, .tar.xz or .tar.bz2)")

    def _extract_zip(self, archive: Path, target: Path) -> None:
        try:
            with zipfile.ZipFile(archive) as bundle:
                infos = bundle.infolist()
                if len(infos) > MAX_ARCHIVE_FILES:
                    raise AssetError("archive contains too many files")
                total = 0
                for info in infos:
                    self._validate_member(info.filename)
                    mode = (info.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        raise AssetError("symbolic links are not allowed in theme archives")
                    total += info.file_size
                    if total > MAX_ARCHIVE_BYTES:
                        raise AssetError("archive expands beyond the size limit")
                bundle.extractall(target)
        except zipfile.BadZipFile as exc:
            raise AssetError(f"invalid zip archive: {exc}") from exc

    def _extract_tar(self, archive: Path, target: Path) -> None:
        try:
            with tarfile.open(archive) as bundle:
                members = bundle.getmembers()
                if len(members) > MAX_ARCHIVE_FILES:
                    raise AssetError("archive contains too many files")
                total = 0
                for member in members:
                    self._validate_member(member.name)
                    if not (member.isfile() or member.isdir()):
                        raise AssetError("archives may only contain regular files and directories")
                    total += member.size
                    if total > MAX_ARCHIVE_BYTES:
                        raise AssetError("archive expands beyond the size limit")
                bundle.extractall(target)
        except tarfile.TarError as exc:
            raise AssetError(f"invalid tar archive: {exc}") from exc

    @staticmethod
    def _validate_member(name: str) -> None:
        normalized = name.replace("\\", "/")
        if normalized.startswith("/") or normalized.startswith("../") or "/../" in normalized:
            raise AssetError(f"unsafe path in archive: {name}")
        if normalized in ("", "."):
            return
