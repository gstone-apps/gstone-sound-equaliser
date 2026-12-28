"""AppImage autostart and icon copy. These tests do not touch the sound path."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gstone_light_eq.icons import ICON_NAME, install_user_icons, user_icon_dirs
from gstone_light_eq.plugins import default_lv2_roots
from gstone_light_eq.settings import autostart_text, set_autostart


class AppImageAutostartTests(unittest.TestCase):
    def test_appimage_autostart_quotes_the_appimage_path_and_drops_path(self) -> None:
        image = "/opt/apps/gStone Sound Equaliser.AppImage"
        with (
            patch("gstone_light_eq.settings.running_from_appimage", return_value=True),
            patch("gstone_light_eq.settings.appimage_path", return_value=image),
        ):
            text = autostart_text(Path("/tmp/gstone-light-eq"))
        self.assertIn(f'Exec="{image}" --background', text)
        self.assertNotIn("Path=", text)
        self.assertNotIn("/usr/bin/python3 -m gstone_light_eq", text)
        self.assertNotIn("/tmp/.mount_", text)

    def test_source_autostart_keeps_python_and_the_project_path(self) -> None:
        with patch("gstone_light_eq.settings.running_from_appimage", return_value=False):
            text = autostart_text(Path("/tmp/gstone-light-eq"))
        self.assertIn("Exec=/usr/bin/python3 -m gstone_light_eq --background", text)
        self.assertIn("Path=/tmp/gstone-light-eq", text)

    def test_ticking_autostart_from_the_appimage_writes_the_appimage_exec(self) -> None:
        image = "/tmp/gStone-Sound-Equaliser-1.10-x86_64.AppImage"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with (
                patch("gstone_light_eq.settings.Path.home", return_value=home),
                patch("gstone_light_eq.settings.running_from_appimage", return_value=True),
                patch("gstone_light_eq.settings.appimage_path", return_value=image),
                patch("gstone_light_eq.settings.install_user_icons", return_value=True),
            ):
                set_autostart(True)
                text = (home / ".config" / "autostart" / "gstone-light-eq.desktop").read_text(
                    encoding="utf-8"
                )
        self.assertIn(f'Exec="{image}" --background', text)
        self.assertNotIn("Path=", text)


class AppImageIconTests(unittest.TestCase):
    def test_install_user_icons_copies_svg_and_png(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with patch("gstone_light_eq.icons.Path.home", return_value=home):
                self.assertTrue(install_user_icons())
                scalable, pixels = user_icon_dirs()
            self.assertTrue((scalable / f"{ICON_NAME}.svg").is_file())
            self.assertTrue((pixels / f"{ICON_NAME}.png").is_file())


class AppImagePackSearchTests(unittest.TestCase):
    def test_pack_search_uses_the_system_lv2_folders(self) -> None:
        roots = default_lv2_roots()
        self.assertEqual(
            roots[:2],
            [Path("/usr/lib/lv2"), Path("/usr/lib64/lv2")],
        )
        self.assertEqual(roots[2], Path.home() / ".lv2")
        self.assertEqual(len(roots), 3)


if __name__ == "__main__":
    unittest.main()
