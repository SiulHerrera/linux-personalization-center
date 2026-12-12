from __future__ import annotations

import os
import unittest
from unittest import mock

from lpc.core import capabilities


class DetectionTests(unittest.TestCase):
    def test_desktop_from_environment(self):
        env = {"XDG_CURRENT_DESKTOP": "XFCE", "DESKTOP_SESSION": "xfce"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
            capabilities, "_dbus_name_has_owner", return_value=False
        ), mock.patch.object(capabilities, "_package_version", return_value="4.18.1"):
            os.environ.pop("WAYLAND_DISPLAY", None)
            detection = capabilities.detect_desktop()
        self.assertEqual(detection.kind, "xfce")
        self.assertEqual(detection.version, "4.18.1")

    def test_desktop_from_dbus_without_env(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            capabilities, "_dbus_name_has_owner", side_effect=lambda name: name == "org.xfce.Xfconf"
        ), mock.patch.object(capabilities, "_package_version", return_value=""):
            detection = capabilities.detect_desktop()
        self.assertEqual(detection.kind, "xfce")

    def test_gnome_detection(self):
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}, clear=False), mock.patch.object(
            capabilities, "_dbus_name_has_owner", return_value=False
        ):
            detection = capabilities.detect_desktop()
        self.assertEqual(detection.kind, "gnome")

    def test_unknown_desktop(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            capabilities, "_dbus_name_has_owner", return_value=False
        ), mock.patch.object(capabilities, "_x11_has_xfce", return_value=False), mock.patch.object(
            capabilities, "_xfconf_cli_works", return_value=False
        ):
            detection = capabilities.detect_desktop()
        self.assertEqual(detection.kind, "unknown")

    def test_session_type_from_env(self):
        with mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland"}, clear=False):
            self.assertEqual(capabilities.detect_session_type(), "wayland")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(capabilities.detect_session_type(), "unknown")

    def test_session_type_from_display(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}, clear=True):
            self.assertEqual(capabilities.detect_session_type(), "x11")


if __name__ == "__main__":
    unittest.main()
