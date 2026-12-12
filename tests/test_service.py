from __future__ import annotations

import unittest

from gi.repository import GLib

from lpc.core import paths
from lpc.core.backups import BackupManager
from lpc.core.config import Config
from lpc.core.errors import ValidationError
from lpc.core.history import History
from lpc.core.service import LpcService
from tests.support import FakeAdapter, FakeXfconf, fake_environment, isolated_home


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self._context = isolated_home()
        self.root = self._context.__enter__()
        paths.ensure_dirs()
        self.client = FakeXfconf()
        self.client.set("test", "/int", GLib.Variant("i", 1))
        self.client.set("test", "/text", GLib.Variant("s", "hello"))
        self.client.set("test", "/bool", GLib.Variant("b", False))
        self.client.set("test", "/choice", GLib.Variant("i", 1))
        self.client.set("test", "/restart", GLib.Variant("i", 5))
        self.adapter = FakeAdapter(self.client)
        self.service = LpcService(
            adapter=self.adapter,
            env=fake_environment(),
            dry_run=False,
            config=Config(paths.config_file()),
            backups=BackupManager(self.client, root=paths.backups_dir(), retention=5),
            history=History(),
        )

    def tearDown(self):
        self._context.__exit__(None, None, None)

    def test_apply_persists_and_records_history(self):
        result = self.service.apply({"demo.int": 2})
        self.assertTrue(result.ok)
        self.assertEqual(result.applied, ["demo.int"])
        self.assertEqual(self.client.get("test", "/int").value, 2)
        self.assertIsNotNone(result.backup_id)
        self.assertEqual(len(self.service.backups.list()), 1)
        entries = self.service.history.entries()
        self.assertEqual(entries[0].setting_id, "demo.int")
        self.assertEqual(entries[0].old, 1)
        self.assertEqual(entries[0].new, 2)
        self.assertEqual(entries[0].status, "applied")

    def test_apply_noop_does_not_create_backup(self):
        result = self.service.apply({"demo.int": 1})
        self.assertTrue(result.ok)
        self.assertEqual(result.applied, [])
        self.assertEqual(self.service.backups.list(), [])

    def test_unsupported_and_actions_are_rejected_before_writing(self):
        with self.assertRaises(ValidationError):
            self.service.apply({"demo.unsupported": "x"})
        with self.assertRaises(ValidationError):
            self.service.apply({"demo.action": "x"})
        with self.assertRaises(ValidationError):
            self.service.apply({"missing.setting": "x"})
        self.assertEqual(self.service.backups.list(), [])

    def test_same_value_reapplies_when_a_managed_file_drifted(self):
        # A setting may own external state besides Xfconf (e.g. the panel color
        # block in gtk.css). Re-applying the same value must still rewrite it.
        written = {"done": False}
        original_settings = self.adapter.settings
        original_write = self.adapter.write

        def settings(module=None):
            states = original_settings(module)
            for state in states:
                if state.id == "demo.text":
                    state.files = (str(paths.config_dir() / "side.css"),)
            return states

        def write(state, value):
            original_write(state, value)
            if state.id == "demo.text":
                written["done"] = True

        self.adapter.settings = settings
        self.adapter.write = write

        def verify(state, value):
            return written["done"]

        self.adapter.verify = verify

        result = self.service.apply({"demo.text": "hello"})
        self.assertTrue(result.ok)
        self.assertEqual(result.applied, ["demo.text"])
        self.assertEqual(len(self.service.backups.list()), 1)

    def test_verification_failure_rolls_back(self):
        self.adapter.fail_verify = True
        result = self.service.apply({"demo.int": 3})
        self.assertFalse(result.ok)
        self.assertTrue(result.error)
        self.assertEqual(self.client.get("test", "/int").value, 1)
        entries = self.service.history.entries()
        self.assertEqual(entries[0].status, "failed")

    def test_write_failure_rolls_back(self):
        self.adapter.fail_write = "demo.int"
        result = self.service.apply({"demo.int": 4, "demo.text": "changed"})
        self.assertFalse(result.ok)
        self.assertEqual(self.client.get("test", "/int").value, 1)
        self.assertEqual(self.client.get("test", "/text").value, "hello")

    def test_revert_last_restores_previous_value(self):
        self.service.apply({"demo.int": 7})
        self.assertEqual(self.client.get("test", "/int").value, 7)
        result = self.service.revert_last()
        self.assertTrue(result.ok)
        self.assertEqual(self.client.get("test", "/int").value, 1)
        entries = self.service.history.entries()
        self.assertEqual(entries[0].kind, "revert")
        self.assertEqual(entries[0].new, 1)

    def test_dry_run_never_writes(self):
        self.service.dry_run = True
        result = self.service.apply({"demo.int": 9})
        self.assertTrue(result.ok)
        self.assertTrue(result.dry_run)
        self.assertEqual(result.planned, {"demo.int": 9})
        self.assertEqual(self.client.get("test", "/int").value, 1)
        self.assertEqual(self.service.backups.list(), [])

    def test_requires_restart_is_reported(self):
        result = self.service.apply({"demo.restart": 6})
        self.assertTrue(result.ok)
        self.assertIn("demo.restart", result.requires_restart)

    def test_profile_export_and_import(self):
        path = self.root / "profile.json"
        exported = self.service.export_profile(path)
        self.assertTrue(exported.is_file())
        self.service.apply({"demo.int": 8})
        outcome = self.service.import_profile(path, apply=False)
        self.assertEqual(outcome.plan.values.get("demo.int"), 1)
        applied = self.service.import_profile(path, apply=True)
        self.assertIsNotNone(applied.result)
        self.assertTrue(applied.result.ok)
        self.assertEqual(self.client.get("test", "/int").value, 1)

    def test_profile_import_without_changes(self):
        path = self.service.export_profile(self.root / "same.json")
        outcome = self.service.import_profile(path, apply=False)
        self.assertFalse(outcome.plan.has_changes)

    def test_doctor_and_logs(self):
        checks = self.service.doctor()
        self.assertTrue(any(name == "Backup directory" for name, _, _ in checks))
        self.assertIsInstance(self.service.logs(5), str)

    def test_settings_capabilities_serialization(self):
        data = self.service.capabilities()
        self.assertEqual(data["app"], "lpc")
        ids = [item["id"] for item in data["settings"]]
        self.assertIn("demo.int", ids)
        self.assertIn("demo.unsupported", ids)


if __name__ == "__main__":
    unittest.main()
