"""Clean environment for host tools, and AppImage detection."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from gstone_light_eq.host import host_env, running_from_appimage


class HostEnvTests(unittest.TestCase):
    def test_restores_saved_library_path_and_drops_python_bundle_vars(self) -> None:
        env = host_env(
            {
                "PATH": "/usr/bin",
                "LD_LIBRARY_PATH": "/tmp/.mount_eq/usr/lib",
                "LD_LIBRARY_PATH_ORIG": "/opt/custom/lib",
                "LD_PRELOAD": "/tmp/.mount_eq/libhook.so",
                "LD_PRELOAD_ORIG": "",
                "PYTHONHOME": "/tmp/.mount_eq/opt/python",
                "PYTHONPATH": "/tmp/.mount_eq/opt/app",
            }
        )
        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/custom/lib")
        self.assertNotIn("LD_PRELOAD", env)
        self.assertNotIn("PYTHONHOME", env)
        self.assertNotIn("PYTHONPATH", env)

    def test_removes_bundle_library_path_when_no_original_was_saved(self) -> None:
        env = host_env(
            {
                "LD_LIBRARY_PATH": "/tmp/.mount_eq/usr/lib",
                "LD_PRELOAD": "/tmp/.mount_eq/libhook.so",
            }
        )
        self.assertNotIn("LD_LIBRARY_PATH", env)
        self.assertNotIn("LD_PRELOAD", env)

    def test_cursor_appimage_environment_is_not_this_app(self) -> None:
        here = Path(__file__).resolve()
        with patch.dict(
            os.environ,
            {
                "APPIMAGE": "/opt/apps/other-app.AppImage",
                "APPDIR": "/tmp/.mount_cursorExample",
            },
            clear=False,
        ):
            self.assertFalse(running_from_appimage())
            self.assertTrue(here.is_file())

    def test_this_package_inside_appdir_counts_as_the_appimage(self) -> None:
        package = Path(__file__).resolve().parents[1]
        with patch.dict(
            os.environ,
            {
                "APPIMAGE": "/tmp/gStone-Sound-Equaliser-1.10-x86_64.AppImage",
                "APPDIR": str(package),
            },
            clear=False,
        ):
            self.assertTrue(running_from_appimage())


if __name__ == "__main__":
    unittest.main()
