"""Wallpaper slideshow support (LPC-managed, because xfdesktop has none)."""

from __future__ import annotations

import shlex
import sys
from contextlib import suppress
from pathlib import Path

from gi.repository import GLib

from lpc.core import paths
from lpc.core.errors import LpcError
from lpc.core.logs import get_logger

log = get_logger("slideshow")

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def collect_images(folder: Path) -> list[Path]:
    directory = Path(folder).expanduser()
    if not directory.is_dir():
        raise LpcError(f"slideshow folder not found: {directory}")
    images = [
        path
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return sorted(images, key=lambda path: path.name.casefold())


def command_prefix() -> str:
    import shutil

    found = shutil.which("lpc")
    if found:
        return shlex.quote(found)
    return f"{shlex.quote(sys.executable)} -m lpc"


def autostart_text(folder: Path, interval: int) -> str:
    command = (
        f"{command_prefix()} slideshow run "
        f"--folder {shlex.quote(str(Path(folder).expanduser()))} --interval {int(interval)}"
    )
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=LPC Slideshow\n"
        "Comment=Rotate desktop wallpapers (Linux Personalization Center)\n"
        f"Exec={command}\n"
        "Terminal=false\n"
        "NoDisplay=true\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def set_autostart(enabled: bool, folder: Path | None = None, interval: int = 300) -> Path | None:
    target = paths.autostart_file()
    if not enabled:
        with suppress(FileNotFoundError):
            target.unlink()
        return None
    if folder is None:
        raise LpcError("a folder is required to enable the slideshow autostart")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(autostart_text(folder, interval), encoding="utf-8")
    target.chmod(0o644)
    return target


class SlideshowRunner:
    """Advances the wallpaper with a GLib timeout inside the current process."""

    def __init__(self, service, folder: Path, interval: int = 300, style: int | None = None):
        self.service = service
        self.images = collect_images(folder)
        if not self.images:
            raise LpcError(f"no images found in {folder}")
        self.folder = Path(folder).expanduser()
        self.interval = max(10, int(interval))
        self.style = style
        self._index = -1
        self._source_id: int | None = None

    def start(self) -> None:
        if self._source_id is not None:
            return
        self.advance()
        self._source_id = GLib.timeout_add_seconds(self.interval, self._tick)

    def stop(self) -> None:
        if self._source_id is not None:
            GLib.source_remove(self._source_id)
            self._source_id = None

    @property
    def running(self) -> bool:
        return self._source_id is not None

    def advance(self) -> None:
        self._index = (self._index + 1) % len(self.images)
        image = self.images[self._index]
        try:
            self.service.set_one("wallpaper.image", str(image), origin="slideshow")
            if self.style is not None:
                self.service.set_one("wallpaper.style", int(self.style), origin="slideshow")
            log.info("Slideshow wallpaper: %s", image)
        except LpcError as exc:
            log.error("Slideshow could not apply %s: %s", image, exc)

    def _tick(self) -> bool:
        self.advance()
        return True
