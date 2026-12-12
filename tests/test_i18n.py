from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from lpc.core import i18n

ROOT = Path(__file__).resolve().parent.parent


class I18nTests(unittest.TestCase):
    def setUp(self):
        self._previous = i18n.current_language()

    def tearDown(self):
        i18n.install(self._previous)

    def test_spanish_catalog(self):
        i18n.install("es")
        self.assertEqual(i18n._("Wallpaper"), "Fondo de pantalla")
        self.assertEqual(i18n._("Supported"), "Soportado")
        self.assertEqual(i18n._("Apply changes ({count})"), "Aplicar cambios ({count})")
        self.assertEqual(i18n._("1x (default)"), "1x (predeterminado)")

    def test_english_falls_back_to_msgid(self):
        i18n.install("en")
        self.assertEqual(i18n._("Wallpaper"), "Wallpaper")

    def test_unknown_string_falls_back(self):
        i18n.install("es")
        self.assertEqual(i18n._("This string does not exist"), "This string does not exist")

    def test_available_languages(self):
        codes = [code for code, _label in i18n.available_languages()]
        self.assertIn("es", codes)
        self.assertIn("en", codes)

    def test_mo_files_exist(self):
        for language in ("es", "en"):
            path = ROOT / "src" / "lpc" / "locale" / language / "LC_MESSAGES" / "lpc.mo"
            self.assertTrue(path.is_file(), path)

    def test_placeholders_are_preserved(self):
        catalog = json.loads((ROOT / "po" / "es.json").read_text(encoding="utf-8"))
        pattern = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
        for msgid, msgstr in catalog.items():
            self.assertEqual(
                set(pattern.findall(msgid)),
                set(pattern.findall(msgstr)),
                f"placeholder mismatch for {msgid!r}",
            )


if __name__ == "__main__":
    unittest.main()
