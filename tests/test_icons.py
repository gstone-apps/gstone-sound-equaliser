"""Icon helper. These tests do not touch the sound path."""

import os
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gstone_light_eq.icons import (  # noqa: E402
    FALLBACK_THEME,
    ICON_NAME,
    colour_icon,
    desktop_icon_value,
    dimmed_icon,
    icon_file,
    render_image,
    tray_icon,
)


def _opaque_pixels(image):
    pixels = []
    for y in range(image.height()):
        for x in range(image.width()):
            colour = image.pixelColor(x, y)
            if colour.alpha() >= 40:
                pixels.append(colour)
    return pixels


def _has_colour(image) -> bool:
    for colour in _opaque_pixels(image):
        if max(colour.red(), colour.green(), colour.blue()) - min(
            colour.red(), colour.green(), colour.blue()
        ) > 18:
            return True
    return False


def _is_grey(image) -> bool:
    pixels = _opaque_pixels(image)
    if not pixels:
        return False
    for colour in pixels:
        if abs(colour.red() - colour.green()) > 8 or abs(colour.green() - colour.blue()) > 8:
            return False
    return True


class IconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_loads_the_packaged_svg(self) -> None:
        path = icon_file()
        self.assertIsNotNone(path)
        self.assertEqual(path.name, "gstone-sound-equaliser.svg")
        self.assertTrue(path.is_file())
        self.assertEqual(desktop_icon_value(), ICON_NAME)

    def test_colour_icon_is_not_empty_at_tray_sizes(self) -> None:
        icon = colour_icon()
        self.assertFalse(icon.isNull())
        for size in (22, 24):
            image = render_image(size, dimmed=False)
            self.assertIsNotNone(image)
            self.assertEqual((image.width(), image.height()), (size, size))
            self.assertTrue(_opaque_pixels(image))
            self.assertTrue(_has_colour(image))

    def test_dimmed_icon_is_grey_and_quieter_than_colour(self) -> None:
        colour = render_image(24, dimmed=False)
        grey = render_image(24, dimmed=True)
        self.assertIsNotNone(colour)
        self.assertIsNotNone(grey)
        self.assertTrue(_has_colour(colour))
        self.assertTrue(_is_grey(grey))
        colour_luma = sum(
            0.2126 * pixel.red() + 0.7152 * pixel.green() + 0.0722 * pixel.blue()
            for pixel in _opaque_pixels(colour)
        )
        grey_luma = sum(
            0.2126 * pixel.red() + 0.7152 * pixel.green() + 0.0722 * pixel.blue()
            for pixel in _opaque_pixels(grey)
        )
        self.assertLess(grey_luma, colour_luma)
        self.assertFalse(dimmed_icon().isNull())
        self.assertNotEqual(
            tray_icon(True).pixmap(24, 24).toImage(),
            tray_icon(False).pixmap(24, 24).toImage(),
        )

    def test_missing_artwork_falls_back_to_the_theme_icon(self) -> None:
        with patch("gstone_light_eq.icons.icon_file", return_value=None):
            self.assertEqual(desktop_icon_value(), FALLBACK_THEME)
            fallback = QIcon.fromTheme(FALLBACK_THEME)
            icon = colour_icon()
            if fallback.isNull():
                self.assertTrue(icon.isNull() or not icon.pixmap(24, 24).isNull())
            else:
                self.assertFalse(icon.isNull())


if __name__ == "__main__":
    unittest.main()
