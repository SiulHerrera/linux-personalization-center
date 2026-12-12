"""GTK 3 application entry point."""

from __future__ import annotations

import argparse
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, Gtk  # noqa: E402

from lpc import __app_id__  # noqa: E402
from lpc.core import i18n  # noqa: E402
from lpc.core.config import Config  # noqa: E402
from lpc.core.logs import get_logger, setup_logging  # noqa: E402
from lpc.core.service import LpcService  # noqa: E402
from lpc.ui.main_window import MainWindow  # noqa: E402
from lpc.ui.widgets import install_css, show_error  # noqa: E402

log = get_logger("app")


class LpcApplication(Gtk.Application):
    def __init__(self, lang: str | None = None, dry_run: bool = False, page: str | None = None):
        super().__init__(application_id=__app_id__, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.lang = lang
        self.dry_run = dry_run
        self.page = page
        self.config = Config()
        self.service: LpcService | None = None
        self.window: MainWindow | None = None

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        install_css()
        setup_logging()
        i18n.install(self.lang or self.config.get("language", "system"))
        try:
            self.service = LpcService(config=self.config, dry_run=True if self.dry_run else None)
        except Exception as exc:  # pragma: no cover - startup failure
            log.exception("Could not start LPC")
            dialog = Gtk.MessageDialog(
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.CLOSE,
                text="LPC could not start",
            )
            dialog.format_secondary_text(str(exc))
            dialog.run()
            dialog.destroy()
            self.quit()

    def do_activate(self) -> None:
        if self.service is None:
            return
        if self.window is None:
            try:
                self.window = MainWindow(self, self.service, initial_page=self.page)
            except Exception as exc:  # pragma: no cover - UI failure
                log.exception("Could not build the main window")
                show_error(None, "Could not build the main window", str(exc))
                self.quit()
                return
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
        self.window.present()


def _parse(argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(prog="lpc-gui", add_help=True)
    parser.add_argument("--lang", choices=["system", "es", "en"], default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--page",
        choices=[
            "dashboard",
            "wallpaper",
            "appearance",
            "lock",
            "fonts",
            "panel",
            "profiles",
            "settings",
        ],
        default=None,
        help="open a specific page",
    )
    return parser.parse_known_args(argv)


def main(argv: list[str] | None = None) -> int:
    args, remaining = _parse(argv)
    application = LpcApplication(lang=args.lang, dry_run=args.dry_run, page=args.page)
    return application.run([sys.argv[0], *remaining])


if __name__ == "__main__":
    raise SystemExit(main())
