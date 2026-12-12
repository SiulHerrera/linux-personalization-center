"""Command line interface (``lpc``). Shares the same core as the GUI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from lpc import __app_name__, __version__
from lpc.core import i18n
from lpc.core.config import Config
from lpc.core.errors import LpcError, ValidationError
from lpc.core.logs import setup_logging
from lpc.core.model import Support
from lpc.core.service import LpcService

SUPPORT_MARK = {
    Support.SUPPORTED: "OK ",
    Support.PARTIAL: "PART",
    Support.UNSUPPORTED: "NO ",
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lpc",
        description=f"{__app_name__} — reversible desktop personalization for Linux",
        epilog="Every change is backed up under ~/.config/lpc/backups/ and recorded in the "
        "history. Use --dry-run to preview, --yes for non-interactive use.",
    )
    parser.add_argument("--version", action="version", version=f"lpc {__version__}")
    parser.add_argument("--lang", choices=["system", "es", "en"], help="UI language")
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    parser.add_argument("--dry-run", action="store_true", help="compute without writing")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="show the detected environment")
    info.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    caps = sub.add_parser("capabilities", help="capability matrix (settings + support)")
    caps.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    settings = sub.add_parser("settings", help="list settings")
    settings.add_argument("module", nargs="?", help="filter by module")
    settings.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    get = sub.add_parser("get", help="read one setting")
    get.add_argument("setting_id")

    set_cmd = sub.add_parser("set", help="change one setting")
    set_cmd.add_argument("setting_id")
    set_cmd.add_argument("value")
    set_cmd.add_argument("--yes", "-y", action="store_true", help="do not ask for confirmation")
    set_cmd.add_argument("--restart", action="store_true", help="restart the panel if required")

    apply_cmd = sub.add_parser("apply", help="apply a JSON profile")
    apply_cmd.add_argument("profile")
    apply_cmd.add_argument("--yes", "-y", action="store_true")
    apply_cmd.add_argument("--restart", action="store_true")

    export_cmd = sub.add_parser("export", help="export the current settings to a profile")
    export_cmd.add_argument("profile")

    revert = sub.add_parser("revert", help="revert the last change or a specific backup")
    revert.add_argument("--backup", help="backup id (default: last applied change)")
    revert.add_argument("--yes", "-y", action="store_true")
    revert.add_argument("--restart", action="store_true")

    backups = sub.add_parser("backups", help="inspect backups")
    backups.add_argument("action", nargs="?", default="list", choices=["list", "show", "delete"])
    backups.add_argument("backup_id", nargs="?")
    backups.add_argument("--yes", "-y", action="store_true")

    history = sub.add_parser("history", help="change history")
    history.add_argument("--limit", type=int, default=30)
    history.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    lock = sub.add_parser("lock", help="lock the session now")
    lock.add_argument("--yes", "-y", action="store_true")

    fonts = sub.add_parser("fonts", help="list/install/remove user fonts")
    fonts.add_argument("action", choices=["list", "install", "remove"])
    fonts.add_argument("paths", nargs="*")
    fonts.add_argument("--yes", "-y", action="store_true")

    themes = sub.add_parser("themes", help="list/install/remove themes")
    themes.add_argument("action", choices=["list", "install", "remove"])
    themes.add_argument("paths", nargs="*")
    themes.add_argument("--kind", choices=["theme", "icon", "cursor"])
    themes.add_argument("--yes", "-y", action="store_true")

    slideshow = sub.add_parser("slideshow", help="wallpaper slideshow")
    slideshow.add_argument("action", choices=["run", "status", "enable", "disable"])
    slideshow.add_argument("--folder", help="folder with images")
    slideshow.add_argument("--interval", type=int, default=300, help="seconds between images")
    slideshow.add_argument("--style", type=int, help="wallpaper fit mode (0-5)")

    gui = sub.add_parser("gui", help="launch the graphical interface")
    gui.add_argument(
        "--page",
        choices=["dashboard", "wallpaper", "appearance", "lock", "fonts", "panel", "profiles", "settings"],
        help="open a specific page",
    )

    sub.add_parser("doctor", help="diagnose the environment and permissions")

    logs = sub.add_parser("logs", help="show recent log lines")
    logs.add_argument("--lines", type=int, default=120)

    return parser


def _service(args) -> LpcService:
    config = Config()
    language = args.lang or config.get("language", "system")
    i18n.install(language)
    return LpcService(config=config, dry_run=True if args.dry_run else None)


def _confirm(args, message: str) -> bool:
    if getattr(args, "yes", False):
        return True
    if not sys.stdin.isatty():
        raise LpcError("confirmation required: re-run with --yes (non-interactive)")
    try:
        answer = input(f"{message} [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes", "s", "si", "sí")


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def _risk_warning(service: LpcService, setting_ids: list[str]) -> str:
    risky = []
    for setting_id in setting_ids:
        state = service.state(setting_id)
        if state and state.definition.risk.value in ("medium", "high"):
            risky.append(state.definition.label)
    return ("This affects: " + ", ".join(risky)) if risky else ""


def cmd_info(args) -> int:
    service = _service(args)
    env = service.environment()
    if args.json:
        _print_json(env.to_dict())
        return 0
    print(f"{__app_name__} {__version__}")
    for label, value in env.summary_lines():
        print(f"  {label:<22} {value}")
    if env.detection_notes:
        print("  Notes:")
        for note in env.detection_notes:
            print(f"    - {note}")
    print(f"  Adapter                {service.adapter.id} ({service.adapter.name})")
    return 0


def cmd_capabilities(args) -> int:
    service = _service(args)
    data = service.capabilities()
    if args.json:
        _print_json(data)
        return 0
    print("Modules")
    for module in data["modules"]:
        print(f"  [{SUPPORT_MARK[Support(module['support'])]}] {module['label']}: {module['summary']}")
        if module["reason"]:
            print(f"        {module['reason']}")
    print("\nSettings")
    for item in data["settings"]:
        mark = SUPPORT_MARK[Support(item["support"])]
        print(f"  [{mark}] {item['id']:<32} {item['value']!s:<24} {item['label']}")
        if item["reason"] and item["support"] != "supported":
            print(f"        {item['reason']}")
    return 0


def cmd_settings(args) -> int:
    service = _service(args)
    states = service.settings(args.module)
    if args.json:
        _print_json(
            [
                {
                    "id": state.id,
                    "module": state.definition.module,
                    "label": state.definition.label,
                    "kind": state.definition.kind.value,
                    "value": state.value,
                    "support": state.support.value,
                    "risk": state.definition.risk.value,
                    "requires_restart": state.definition.requires_restart,
                    "reason": state.reason,
                }
                for state in states
            ]
        )
        return 0
    if not states:
        print("No settings available.")
        return 0
    current_module = None
    for state in states:
        if state.definition.module != current_module:
            current_module = state.definition.module
            print(f"\n[{current_module}]")
        mark = SUPPORT_MARK[state.support]
        value = "(unset)" if state.value is None else state.value
        print(f"  [{mark}] {state.id:<32} {value!r:<26} {state.definition.label}")
    return 0


def cmd_get(args) -> int:
    service = _service(args)
    state = service.state(args.setting_id)
    if state is None:
        raise ValidationError(f"unknown setting: {args.setting_id}")
    if args.json:
        _print_json(
            {
                "id": state.id,
                "value": state.value,
                "support": state.support.value,
                "reason": state.reason,
            }
        )
    else:
        print(state.value if state.value is not None else "(unset)")
    return 0


def cmd_set(args) -> int:
    service = _service(args)
    state = service.state(args.setting_id)
    if state is None:
        raise ValidationError(f"unknown setting: {args.setting_id}")
    value: Any = args.value
    if state.definition.allow_none and str(value).lower() in ("default", "none", "null", "system"):
        value = None
    warning = _risk_warning(service, [args.setting_id])
    if not _confirm(args, f"Apply {args.setting_id} = {value!r}? {warning}"):
        print("Cancelled.")
        return 1
    result = service.apply({args.setting_id: value}, origin="cli", restart=args.restart)
    if args.json:
        _print_json(result.__dict__)
    elif result.ok:
        print(f"Applied {args.setting_id} = {value!r} (backup {result.backup_id})")
    else:
        print(f"Failed: {result.error}")
        return 1
    if result.requires_restart:
        print("Restart required: " + ", ".join(result.requires_restart))
    return 0


def cmd_apply(args) -> int:
    service = _service(args)
    path = Path(args.profile).expanduser()
    outcome = service.import_profile(path, apply=False, origin="cli")
    if outcome.plan.issues:
        print("Profile warnings:")
        for issue in outcome.plan.issues:
            print(f"  - {issue}")
    if not outcome.plan.has_changes:
        print("Nothing to apply (all values already match or are unsupported).")
        return 0
    print("Changes:")
    for setting_id, value in outcome.plan.values.items():
        print(f"  {setting_id} = {value!r}")
    warning = _risk_warning(service, list(outcome.plan.values))
    if not _confirm(args, f"Apply {len(outcome.plan.values)} setting(s)? {warning}"):
        print("Cancelled.")
        return 1
    result = service.import_profile(path, apply=True, origin="cli", restart=args.restart).result
    if result is None:
        return 0
    if result.ok:
        print(f"Applied {len(result.applied)} setting(s); backup {result.backup_id}")
        return 0
    print(f"Failed: {result.error}")
    return 1


def cmd_export(args) -> int:
    service = _service(args)
    path = service.export_profile(Path(args.profile))
    print(f"Profile written to {path}")
    return 0


def cmd_revert(args) -> int:
    service = _service(args)
    if not _confirm(args, "Restore the previous value(s) from the backup?"):
        print("Cancelled.")
        return 1
    if args.backup:
        result = service.restore_backup(args.backup, origin="cli", restart=args.restart)
    else:
        result = service.revert_last(origin="cli", restart=args.restart)
    if result.ok:
        print(f"Restored {len(result.applied)} setting(s) from backup {result.backup_id}")
        return 0
    print(f"Failed: {result.error}")
    return 1


def cmd_backups(args) -> int:
    service = _service(args)
    if args.action == "list":
        backups = service.backups.list()
        if args.json:
            _print_json(
                [
                    {"id": b.id, "created": b.created.isoformat(), "reason": b.reason}
                    for b in backups
                ]
            )
            return 0
        for backup in backups:
            print(f"{backup.id}  {backup.created.isoformat(timespec='minutes')}  {backup.reason}")
        return 0
    if not args.backup_id:
        raise LpcError("a backup id is required")
    if args.action == "show":
        record = service.backups.get(args.backup_id)
        if record is None:
            raise LpcError(f"backup not found: {args.backup_id}")
        _print_json(record.manifest)
        return 0
    if args.action == "delete":
        if not _confirm(args, f"Delete backup {args.backup_id}?"):
            print("Cancelled.")
            return 1
        print("Deleted." if service.backups.delete(args.backup_id) else "Not found.")
        return 0
    return 0


def cmd_history(args) -> int:
    service = _service(args)
    entries = service.history.entries(args.limit)
    if args.json:
        _print_json([entry.to_dict() for entry in entries])
        return 0
    for entry in entries:
        print(
            f"{entry.timestamp}  {entry.kind:<8} {entry.status:<9} {entry.setting_id:<30} "
            f"{entry.old!r} -> {entry.new!r}"
        )
    return 0


def cmd_lock(args) -> int:
    service = _service(args)
    if not _confirm(args, "Lock the session now?"):
        print("Cancelled.")
        return 1
    service.lock_now()
    print("Lock requested.")
    return 0


def cmd_fonts(args) -> int:
    service = _service(args)
    manager = service.assets
    if args.action == "list":
        fonts = manager.list_user_fonts()
        for entry in fonts:
            print(f"{entry.family}  [{entry.style}]  {entry.path}")
        if not fonts:
            print("No user-installed fonts found.")
        return 0
    if not args.paths:
        raise LpcError("provide at least one font file")
    if args.action == "install":
        files = [Path(item).expanduser() for item in args.paths]
        if not _confirm(args, f"Install {len(files)} font(s) into ~/.local/share/fonts?"):
            print("Cancelled.")
            return 1
        installed = manager.install_fonts(files, origin="cli")
        for path in installed:
            print(f"Installed {path}")
        return 0
    for item in args.paths:
        if not _confirm(args, f"Remove font {item}? A backup is kept."):
            continue
        manager.remove_font(Path(item), origin="cli")
        print(f"Removed {item}")
    return 0


def cmd_themes(args) -> int:
    service = _service(args)
    manager = service.assets
    adapter = service.adapter
    if args.action == "list":
        print("GTK themes:")
        for name in getattr(adapter, "list_gtk_themes", lambda: [])():
            print(f"  {name}")
        print("Window manager themes:")
        for name in getattr(adapter, "list_wm_themes", lambda: [])():
            print(f"  {name}")
        print("Icon themes:")
        for name in getattr(adapter, "list_icon_themes", lambda: [])():
            print(f"  {name}")
        print("Cursor themes:")
        for name in getattr(adapter, "list_cursor_themes", lambda: [])():
            print(f"  {name}")
        return 0
    if not args.paths:
        raise LpcError("provide an archive or theme path")
    if args.action == "install":
        archive = Path(args.paths[0]).expanduser()
        if not _confirm(args, f"Install theme from {archive}? Archives are treated as untrusted."):
            print("Cancelled.")
            return 1
        asset = manager.install_theme(archive, origin="cli")
        print(f"Installed {asset.kind} '{asset.name}' at {asset.path}")
        return 0
    target = Path(args.paths[0]).expanduser()
    kind = args.kind or ("cursor" if "icons" in target.parts else "theme")
    if not _confirm(args, f"Remove {kind} at {target}?"):
        print("Cancelled.")
        return 1
    manager.remove_theme(kind, target, origin="cli")
    print(f"Removed {target}")
    return 0


def cmd_slideshow(args) -> int:
    config = Config()
    if args.action in ("enable", "disable"):
        folder = Path(args.folder).expanduser() if args.folder else None
        if args.action == "enable" and folder is None:
            raise LpcError("--folder is required to enable the slideshow")
        target = __import__("lpc.core.slideshow", fromlist=["set_autostart"]).set_autostart(
            args.action == "enable", folder, args.interval
        )
        config.update(
            {
                "slideshow.enabled": args.action == "enable",
                "slideshow.folder": str(folder) if folder else config.get("slideshow.folder", ""),
                "slideshow.interval_seconds": args.interval,
                "slideshow.autostart": args.action == "enable",
            }
        )
        print(f"Autostart {'enabled' if target else 'disabled'}.")
        return 0
    if args.action == "status":
        print(f"Enabled: {config.get('slideshow.enabled')}")
        print(f"Folder: {config.get('slideshow.folder')}")
        print(f"Interval: {config.get('slideshow.interval_seconds')} s")
        return 0

    folder = args.folder or config.get("slideshow.folder")
    if not folder:
        raise LpcError("--folder is required")
    service = _service(args)
    from gi.repository import GLib

    from lpc.core.slideshow import SlideshowRunner

    runner = SlideshowRunner(
        service,
        Path(folder),
        interval=args.interval or int(config.get("slideshow.interval_seconds", 300)),
        style=args.style,
    )
    print(f"Slideshow: {len(runner.images)} image(s), every {runner.interval}s. Ctrl+C to stop.")
    runner.start()
    loop = GLib.MainLoop()
    try:
        loop.run()
    except KeyboardInterrupt:
        pass
    finally:
        runner.stop()
    return 0


def cmd_gui(args) -> int:
    from lpc.app import main as gui_main

    options: list[str] = []
    if args.lang:
        options.extend(["--lang", args.lang])
    if args.dry_run:
        options.append("--dry-run")
    page = getattr(args, "page", None)
    if page:
        options.extend(["--page", page])
    return gui_main(options)


def cmd_doctor(args) -> int:
    service = _service(args)
    for name, ok, detail in service.doctor():
        print(f"[{'OK' if ok else '!!'}] {name}: {detail}")
    print("\nDetected environment:")
    for label, value in service.environment().summary_lines():
        print(f"  {label:<22} {value}")
    return 0


def cmd_logs(args) -> int:
    print(_service(args).logs(args.lines))
    return 0


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    # Accept --dry-run after the subcommand too, not only before it.
    if "--dry-run" in argv:
        argv = ["--dry-run", *[item for item in argv if item != "--dry-run"]]
    parser = _build_parser()
    args = parser.parse_args(argv)
    setup_logging(verbose=args.verbose)
    config = Config()
    i18n.install(args.lang or config.get("language", "system"))
    handlers = {
        "info": cmd_info,
        "capabilities": cmd_capabilities,
        "settings": cmd_settings,
        "get": cmd_get,
        "set": cmd_set,
        "apply": cmd_apply,
        "export": cmd_export,
        "revert": cmd_revert,
        "backups": cmd_backups,
        "history": cmd_history,
        "lock": cmd_lock,
        "fonts": cmd_fonts,
        "themes": cmd_themes,
        "slideshow": cmd_slideshow,
        "gui": cmd_gui,
        "doctor": cmd_doctor,
        "logs": cmd_logs,
    }
    try:
        return handlers[args.command](args)
    except LpcError as exc:
        print(f"lpc: {exc}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        return 130
