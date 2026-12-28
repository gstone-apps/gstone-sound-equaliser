"""Missing pactl must not crash launch or the On switch. These tests do not touch the sound path."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication  # noqa: E402

from gstone_light_eq.engine import (  # noqa: E402
    PACTL_MISSING,
    EngineError,
    RouteState,
    recover_if_stuck,
    switch_on,
)
from gstone_light_eq.panel import Panel  # noqa: E402
from gstone_light_eq.preset import Preset  # noqa: E402


_REAL_WHICH = shutil.which


def _which_without_pactl(name: str) -> str | None:
    if name == "pactl":
        return None
    return _REAL_WHICH(name)


class MissingPactlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_recover_if_stuck_returns_when_pactl_is_absent(self) -> None:
        with patch("gstone_light_eq.engine.shutil.which", side_effect=_which_without_pactl):
            state = recover_if_stuck()
        self.assertIsNotNone(state)

    def test_switch_on_without_pactl_raises_an_install_message(self) -> None:
        with patch("gstone_light_eq.engine.shutil.which", side_effect=_which_without_pactl):
            with self.assertRaises(EngineError) as raised:
                switch_on(Preset())
        message = str(raised.exception)
        self.assertEqual(message, PACTL_MISSING)
        self.assertIn("pulseaudio-utils", message)
        self.assertIn("apt", message)
        self.assertIn("dnf", message)
        self.assertIn("pacman", message)

    def test_panel_opens_when_pactl_is_absent_and_on_shows_install_help(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with (
                patch("gstone_light_eq.engine.shutil.which", side_effect=_which_without_pactl),
                patch("gstone_light_eq.panel.recover_if_stuck", return_value=RouteState()),
                patch("gstone_light_eq.panel.switch_off", return_value=RouteState()),
                patch("gstone_light_eq.panel.user_data_dir", return_value=folder),
                patch("gstone_light_eq.panel.QMessageBox.warning") as warn,
            ):
                panel = Panel()
                self.addCleanup(panel.shutdown)
                panel.show()
                self._app.processEvents()
                self.assertTrue(panel.isVisible())
                self.assertFalse(panel.power.isChecked())
                self.assertFalse(panel._watch.isRunning())
                panel.power.click()
                self._app.processEvents()
                self.assertFalse(panel.power.isChecked())
                warn.assert_called()
                shown = warn.call_args[0][2]
                self.assertIn("pulseaudio-utils", shown)
                self.assertIn("pactl", shown)
                self.assertFalse(panel._watch.isRunning())

    def test_missing_pactl_binary_does_not_raise_filenotfound_on_recover(self) -> None:
        with (
            patch("gstone_light_eq.engine.pactl_available", return_value=True),
            patch(
                "gstone_light_eq.engine.subprocess.run",
                side_effect=FileNotFoundError(2, "No such file or directory", "pactl"),
            ),
        ):
            state = recover_if_stuck()
        self.assertIsNotNone(state)
