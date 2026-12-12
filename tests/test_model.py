from __future__ import annotations

import unittest

from gi.repository import GLib

from lpc.adapters.xfce import (
    _hex_from_16bit,
    _hex_from_doubles,
    panel_position_string,
    parse_panel_position,
)
from lpc.core.model import color_to_rgb, normalize_value, rgb_to_color
from tests.support import make_defs


class ColorTests(unittest.TestCase):
    def test_hex_roundtrip(self):
        self.assertEqual(rgb_to_color((1.0, 0.0, 0.0, 1.0)), "#ff0000")
        self.assertEqual(rgb_to_color((1.0, 0.0, 0.0, 0.5)), "#ff000080")

    def test_u16_conversion(self):
        self.assertEqual(_hex_from_16bit([65535, 0, 0, 65535]), "#ff0000")
        self.assertEqual(_hex_from_16bit([0, 0, 0, 65535]), "#000000")

    def test_double_conversion(self):
        self.assertEqual(_hex_from_doubles([0.0, 1.0, 0.0, 1.0]), "#00ff00")

    def test_color_to_rgb(self):
        self.assertEqual(color_to_rgb("#ff0000"), (1.0, 0.0, 0.0, 1.0))
        self.assertAlmostEqual(color_to_rgb("#00000080")[3], 128 / 255, places=5)


class NormalizationTests(unittest.TestCase):
    def setUp(self):
        self.defs = {definition.id: definition for definition, _, _ in make_defs()}

    def test_int(self):
        self.assertEqual(normalize_value(self.defs["demo.int"], "7"), 7)
        with self.assertRaises(ValueError):
            normalize_value(self.defs["demo.int"], "11")

    def test_bool(self):
        self.assertTrue(normalize_value(self.defs["demo.bool"], "yes"))
        self.assertFalse(normalize_value(self.defs["demo.bool"], "off"))

    def test_choice(self):
        self.assertEqual(normalize_value(self.defs["demo.choice"], "Two"), 2)
        self.assertEqual(normalize_value(self.defs["demo.choice"], 2), 2)
        with self.assertRaises(ValueError):
            normalize_value(self.defs["demo.choice"], 9)

    def test_action_rejected(self):
        with self.assertRaises(ValueError):
            normalize_value(self.defs["demo.action"], "x")


class PanelMappingTests(unittest.TestCase):
    def test_parse_current_machine(self):
        self.assertEqual(parse_panel_position("p=8;x=683;y=752", 0), "bottom")

    def test_parse_edges(self):
        self.assertEqual(parse_panel_position("p=2;x=100;y=0", 0), "top")
        self.assertEqual(parse_panel_position("p=4;x=0;y=100", 1), "left")
        self.assertEqual(parse_panel_position("p=6;x=100;y=100", 1), "right")

    def test_generate(self):
        self.assertEqual(panel_position_string("top", 1366, 768, 30), ("p=2;x=683;y=0", 0))
        self.assertEqual(panel_position_string("bottom", 1366, 768, 30), ("p=8;x=683;y=738", 0))
        self.assertEqual(panel_position_string("left", 1366, 768, 30), ("p=4;x=0;y=384", 1))
        self.assertEqual(panel_position_string("right", 1366, 768, 30), ("p=6;x=1336;y=384", 1))


class VariantRoundtripTests(unittest.TestCase):
    def test_annotated_text_roundtrip(self):
        from lpc.core.xfconf import parse_variant_text

        original = GLib.Variant("av", [GLib.Variant("u", 7936), GLib.Variant("u", 65535)])
        parsed = parse_variant_text(original.print_(True), "av")
        self.assertEqual(parsed.unpack(), [7936, 65535])


if __name__ == "__main__":
    unittest.main()
