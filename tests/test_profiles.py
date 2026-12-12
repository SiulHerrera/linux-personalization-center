from __future__ import annotations

import json
import unittest

from lpc.core.errors import ProfileError
from lpc.core.model import (
    Kind,
    Risk,
    SettingDef,
    SettingState,
    Support,
    XfconfRef,
)
from lpc.core.profiles import build_profile, load_profile, plan_profile
from tests.support import isolated_home


def _state(setting_id: str, kind: Kind, value, support=Support.SUPPORTED, **kwargs):
    definition = SettingDef(
        id=setting_id,
        module="demo",
        kind=kind,
        label=setting_id,
        description=setting_id,
        **kwargs,
    )
    return SettingState(
        definition=definition,
        support=support,
        value=value,
        refs=(XfconfRef("test", f"/{setting_id}", "s"),),
    )


class ProfileTests(unittest.TestCase):
    def test_build_skips_unsupported_action_and_none(self):
        states = [
            _state("demo.one", Kind.INT, 3),
            _state("demo.two", Kind.STRING, "x", support=Support.UNSUPPORTED),
            _state("demo.three", Kind.ACTION, None),
            _state("demo.four", Kind.PATH, None),
        ]
        data = build_profile(states, {"desktop": "test"})
        self.assertEqual(data["values"], {"demo.one": 3})
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["format"], "lpc-profile")

    def test_plan_reports_unknown_unsupported_and_invalid(self):
        states = {
            "demo.int": _state("demo.int", Kind.INT, 1, minimum=0, maximum=5),
            "demo.locked": _state("demo.locked", Kind.STRING, "x"),
            "demo.none": _state("demo.none", Kind.STRING, "y", support=Support.UNSUPPORTED),
        }
        states["demo.locked"].locked = True
        data = {
            "format": "lpc-profile",
            "version": 1,
            "values": {
                "demo.int": 4,
                "demo.none": "ignored",
                "demo.locked": "ignored",
                "demo.missing": 1,
                "bad": "x",
            },
        }
        plan = plan_profile(data, states)
        self.assertEqual(plan.values, {"demo.int": 4})
        joined = " ".join(plan.issues)
        self.assertIn("unknown setting", joined)
        self.assertIn("not supported", joined)
        self.assertIn("locked", joined)

    def test_plan_invalid_value(self):
        states = {"demo.int": _state("demo.int", Kind.INT, 1, minimum=0, maximum=5)}
        data = {"version": 1, "values": {"demo.int": 99}}
        plan = plan_profile(data, states)
        self.assertEqual(plan.values, {})
        self.assertTrue(plan.issues)

    def test_load_rejects_bad_version(self):
        with isolated_home():
            from lpc.core import paths

            paths.ensure_dirs()
            path = paths.config_dir() / "bad.json"
            path.write_text(json.dumps({"version": 99, "values": {}}), encoding="utf-8")
            with self.assertRaises(ProfileError):
                load_profile(path)

    def test_load_rejects_bad_values(self):
        with isolated_home():
            from lpc.core import paths

            paths.ensure_dirs()
            path = paths.config_dir() / "bad2.json"
            path.write_text(json.dumps({"version": 1, "values": []}), encoding="utf-8")
            with self.assertRaises(ProfileError):
                load_profile(path)


class RiskEnumTests(unittest.TestCase):
    def test_risk_values(self):
        self.assertEqual(Risk.LOW.value, "low")


if __name__ == "__main__":
    unittest.main()
