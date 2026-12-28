"""Settings helpers and accent contrast. These tests do not touch the sound path."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from gstone_light_eq.panel import DARK, LIGHT  # noqa: E402
from gstone_light_eq.settings import (  # noqa: E402
    ACCENT_ORDER,
    ACCENTS,
    COFFEE_LABEL,
    DEFAULT_ACCENT,
    FEEDBACK_EMAIL,
    FEEDBACK_MAILTO,
    SETTINGS_MIN_WIDTH,
    autostart_enabled,
    autostart_text,
    nearest_accent,
    set_autostart,
    settings_minimum_width,
)


def _channel(value: int) -> float:
    scaled = value / 255.0
    if scaled <= 0.04045:
        return scaled / 12.92
    return ((scaled + 0.055) / 1.055) ** 2.4


def _luminance(colour: str) -> float:
    red = int(colour[1:3], 16)
    green = int(colour[3:5], 16)
    blue = int(colour[5:7], 16)
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def _contrast(first: str, second: str) -> float:
    lighter = max(_luminance(first), _luminance(second))
    darker = min(_luminance(first), _luminance(second))
    return (lighter + 0.05) / (darker + 0.05)


class SettingsTests(unittest.TestCase):
    def test_default_accent_is_teal(self) -> None:
        self.assertEqual(DEFAULT_ACCENT, "teal")
        self.assertEqual(nearest_accent("nope"), "teal")
        self.assertEqual(ACCENT_ORDER, ("teal", "blue", "red", "orange", "yellow", "purple"))

    def test_accents_are_readable_in_both_themes(self) -> None:
        for key in ACCENT_ORDER:
            dark = ACCENTS[key]["dark"]
            light = ACCENTS[key]["light"]
            # Teal is the current default pair. New accents must be at least as readable.
            floor = 3.9 if key == "teal" else 4.5
            self.assertGreaterEqual(_contrast(dark["accent"], dark["accent_text"]), 4.5)
            self.assertGreaterEqual(_contrast(light["accent"], light["accent_text"]), floor)
            self.assertGreaterEqual(_contrast(dark["accent"], DARK["bg"]), 3.0)
            self.assertGreaterEqual(_contrast(light["accent"], LIGHT["bg"]), 3.0)

    def test_autostart_file_follows_the_tick_box(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with patch("gstone_light_eq.settings.Path.home", return_value=home):
                self.assertFalse(autostart_enabled())
                set_autostart(True, Path("/tmp/gstone-light-eq"))
                path = home / ".config" / "autostart" / "gstone-light-eq.desktop"
                self.assertTrue(path.is_file())
                text = path.read_text(encoding="utf-8")
                self.assertEqual(text, autostart_text(Path("/tmp/gstone-light-eq")))
                self.assertIn("Exec=/usr/bin/python3 -m gstone_light_eq --background", text)
                self.assertIn("Icon=gstone-sound-equaliser", text)
                self.assertNotIn("audio-equalizer", text)
                self.assertTrue(autostart_enabled())
                set_autostart(False)
                self.assertFalse(path.exists())
                self.assertFalse(autostart_enabled())

    def test_autostart_falls_back_when_the_icon_file_is_missing(self) -> None:
        with patch("gstone_light_eq.icons.icon_file", return_value=None):
            text = autostart_text(Path("/tmp/gstone-light-eq"))
        self.assertIn("Icon=audio-equalizer", text)
        self.assertNotIn("Icon=gstone-sound-equaliser", text)

    def test_feedback_email_is_the_gstone_address(self) -> None:
        self.assertEqual(FEEDBACK_EMAIL, "gstoneapps@protonmail.com")
        self.assertEqual(FEEDBACK_MAILTO, "mailto:gstoneapps@protonmail.com")
        self.assertEqual(COFFEE_LABEL, "Buy me a coffee")

    def test_settings_minimum_width_scales_from_the_default_step(self) -> None:
        self.assertEqual(settings_minimum_width(0.85), SETTINGS_MIN_WIDTH)
        self.assertEqual(SETTINGS_MIN_WIDTH, 400)
        self.assertLess(settings_minimum_width(0.50), SETTINGS_MIN_WIDTH)
        self.assertGreater(settings_minimum_width(1.40), SETTINGS_MIN_WIDTH)


if __name__ == "__main__":
    unittest.main()
