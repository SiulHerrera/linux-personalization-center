#!/usr/bin/env python3
"""Compile the LPC gettext catalogs without requiring GNU gettext.

The reference machine has no ``msgfmt``/``xgettext``, so LPC ships a tiny
MO writer. Translations live in ``po/<lang>.json`` (msgid -> msgstr) and are
also exported as a conventional ``.po`` file for translators.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PO_DIR = ROOT / "po"
LOCALE_DIR = ROOT / "src" / "lpc" / "locale"
HEADER = (
    "Project-Id-Version: linux-personalization-center 0.1.0\n"
    "Report-Msgid-Bugs-To: \n"
    "MIME-Version: 1.0\n"
    "Content-Type: text/plain; charset=UTF-8\n"
    "Content-Transfer-Encoding: 8bit\n"
    "Plural-Forms: nplurals=2; plural=(n != 1);\n"
)


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def write_po(messages: dict[str, str], path: Path, language: str) -> None:
    lines = ['msgid ""', 'msgstr ""']
    header = HEADER + f"Language: {language}\n"
    for header_line in header.splitlines():
        lines.append(f'"{_escape(header_line)}\\n"')
    lines.append("")
    for msgid in sorted(messages):
        if not msgid:
            continue
        lines.append(f'msgid "{_escape(msgid)}"')
        lines.append(f'msgstr "{_escape(messages[msgid])}"')
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def write_mo(messages: dict[str, str], path: Path, language: str) -> None:
    header = HEADER + f"Language: {language}\n"
    keys = ["", *sorted(key for key in messages if key)]
    values = [header] + [messages[key] for key in keys if key]
    encoded_keys = [key.encode("utf-8") for key in keys]
    encoded_values = [value.encode("utf-8") for value in values]
    count = len(keys)
    original_table_offset = 28
    translation_table_offset = 28 + 8 * count
    strings_offset = translation_table_offset + 8 * count

    original_table: list[tuple[int, int]] = []
    translation_table: list[tuple[int, int]] = []
    blob = bytearray()
    for item in encoded_keys:
        original_table.append((len(item), strings_offset + len(blob)))
        blob.extend(item + b"\x00")
    for item in encoded_values:
        translation_table.append((len(item), strings_offset + len(blob)))
        blob.extend(item + b"\x00")

    data = bytearray(
        struct.pack(
            "<7I",
            0x950412DE,  # magic
            0,  # revision
            count,
            original_table_offset,
            translation_table_offset,
            0,  # hash table size (disabled)
            strings_offset,
        )
    )
    for length, offset in original_table:
        data.extend(struct.pack("<2I", length, offset))
    for length, offset in translation_table:
        data.extend(struct.pack("<2I", length, offset))
    data.extend(blob)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(data))


def load_catalog(language: str) -> dict[str, str]:
    source = PO_DIR / f"{language}.json"
    if not source.is_file():
        return {}
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"{source} must contain a JSON object")
    return {str(key): str(value) for key, value in data.items()}


def validate(messages: dict[str, str]) -> list[str]:
    import re

    placeholder = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
    problems = []
    for msgid, msgstr in messages.items():
        missing = set(placeholder.findall(msgid)) - set(placeholder.findall(msgstr))
        if missing:
            problems.append(f"{msgid!r}: missing placeholders {sorted(missing)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("languages", nargs="*", default=["es", "en"])
    parser.add_argument("--check", action="store_true", help="only validate, do not write")
    args = parser.parse_args(argv)
    languages = args.languages or ["es", "en"]
    failed = False
    for language in languages:
        messages = load_catalog(language)
        problems = validate(messages)
        if problems:
            failed = True
            for problem in problems:
                print(f"[{language}] {problem}", file=sys.stderr)
        if args.check:
            continue
        write_po(messages, LOCALE_DIR / language / "LC_MESSAGES" / "lpc.po", language)
        write_mo(messages, LOCALE_DIR / language / "LC_MESSAGES" / "lpc.mo", language)
        print(f"{language}: {len(messages)} entries -> {LOCALE_DIR / language}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
