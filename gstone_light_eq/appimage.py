"""First-run setup when gStone Sound Equaliser starts from an AppImage.

The window and tray icons load from the package assets. Desktop files still
use the theme name, so the packaged icon is copied into the user hicolor
theme on first run.
"""

from __future__ import annotations

from gstone_light_eq.host import running_from_appimage
from gstone_light_eq.icons import install_user_icons
from gstone_light_eq.preset import user_data_dir


def prepare_appimage() -> None:
    """Copy the packaged icon into the user theme on first run from the AppImage."""
    if not running_from_appimage():
        return
    user_data_dir().mkdir(parents=True, exist_ok=True)
    install_user_icons()
