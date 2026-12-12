"""Minimal gettext integration.

Runtime translations are shipped pre-compiled (``locale/<lang>/LC_MESSAGES/
lpc.mo``) so the app works without ``msgfmt`` (not installed on the reference
machine). ``scripts/compile_mo.py`` regenerates the catalogs from ``.po``.
"""

from __future__ import annotations

import gettext
import os
from pathlib import Path

DOMAIN = "lpc"
LOCALE_DIR = Path(__file__).resolve().parent.parent / "locale"

_translation: gettext.NullTranslations = gettext.NullTranslations()
_current_language = "system"


def _(message: str) -> str:
    return _translation.gettext(message)


def ngettext(singular: str, plural: str, n: int) -> str:
    return _translation.ngettext(singular, plural, n)


def install(language: str = "system") -> None:
    """Load the requested language (``system`` follows the locale)."""
    global _translation, _current_language
    _current_language = language or "system"
    languages = None if _current_language in ("system", "") else [_current_language]
    try:
        _translation = gettext.translation(
            DOMAIN, localedir=str(LOCALE_DIR), languages=languages, fallback=True
        )
    except Exception:  # pragma: no cover - fallback is always safe
        _translation = gettext.NullTranslations()


def current_language() -> str:
    return _current_language


def language_from_env() -> str:
    """Pick a supported language from LANGUAGE/LANG, or ``system``."""
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(variable)
        if not value:
            continue
        code = value.split(":", 1)[0].split("_", 1)[0].split(".", 1)[0].lower()
        if code in ("es", "en"):
            return code
    return "system"


def available_languages() -> list[tuple[str, str]]:
    """(code, native label) pairs offered by the settings page."""
    languages = [("system", "System language")]
    for code, label in (("es", "Español"), ("en", "English")):
        if (LOCALE_DIR / code / "LC_MESSAGES" / f"{DOMAIN}.mo").is_file():
            languages.append((code, label))
    return languages
