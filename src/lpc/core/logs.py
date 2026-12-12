"""Logging setup: rotating local logs, no telemetry, defensive redaction."""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler

from lpc.core import paths

LOGGER_NAME = "lpc"
_REDACT_RE = re.compile(
    r"(?i)\b(password|passwd|token|secret|api[_-]?key|authorization)\b(\s*[:=]\s*)(\S+)"
)


class RedactFilter(logging.Filter):
    """Mask credential-looking values before they reach any handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - defensive
            return True
        record.msg = _REDACT_RE.sub(r"\1\2<redacted>", message)
        record.args = ()
        return True


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def setup_logging(verbose: bool = False, log_dir=None) -> logging.Logger:
    logger = get_logger()
    if getattr(logger, "_lpc_configured", False):
        logger.setLevel(logging.DEBUG if verbose else logging.INFO)
        return logger

    paths.ensure_dirs()
    directory = log_dir or paths.logs_dir()
    handler = RotatingFileHandler(
        directory / "lpc.log",
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)sZ %(levelname)s %(name)s: %(message)s", "%Y-%m-%dT%H:%M:%S")
    )
    handler.addFilter(RedactFilter())
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False

    if verbose or sys.stderr.isatty():
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        stream.addFilter(RedactFilter())
        logger.addHandler(stream)

    logger._lpc_configured = True  # type: ignore[attr-defined]
    logger.debug("Logging started (log file: %s)", directory / "lpc.log")
    return logger


def tail(lines: int = 200) -> str:
    """Return the last *lines* of the current log file (for the UI/CLI)."""
    log_file = paths.logs_dir() / "lpc.log"
    try:
        content = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(content[-max(1, lines) :])
