"""Host tools and AppImage detection.

AppRun sets LD_LIBRARY_PATH to the bundled libraries. Child processes inherit
that, so pactl and the PipeWire tools can load the wrong libraries. Cursor and
other AppImages can also leave APPIMAGE set in the environment, so a source
run is treated as an AppImage only when this package lives inside APPDIR.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


_LIBRARY_KEYS = (
    ("LD_LIBRARY_PATH", "LD_LIBRARY_PATH_ORIG"),
    ("LD_PRELOAD", "LD_PRELOAD_ORIG"),
)
_PYTHON_KEYS = ("PYTHONHOME", "PYTHONPATH")


def appimage_path() -> str:
    """The AppImage file path saved by the runtime, or an empty string."""
    return os.environ.get("APPIMAGE", "").strip()


def running_from_appimage() -> bool:
    """True only when this copy of the app was started from its own AppImage."""
    image = appimage_path()
    appdir = os.environ.get("APPDIR", "").strip()
    if not image or not appdir:
        return False
    try:
        Path(__file__).resolve().relative_to(Path(appdir).resolve())
    except (OSError, ValueError):
        return False
    return True


def host_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for pactl, PipeWire, systemd and lv2ls.

    Starts from os.environ. Restores LD_LIBRARY_PATH and LD_PRELOAD from the
    AppImage *_ORIG values when those were saved, otherwise removes them.
    Drops PYTHONHOME and PYTHONPATH if the bundle set them.
    """
    env = dict(os.environ if base is None else base)
    for key, orig in _LIBRARY_KEYS:
        if orig in env:
            restored = env.get(orig, "")
            if restored:
                env[key] = restored
            else:
                env.pop(key, None)
        else:
            env.pop(key, None)
    for key in _PYTHON_KEYS:
        env.pop(key, None)
    return env


def host_run(
    command: list[str],
    *,
    check: bool = True,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=check,
        text=True,
        capture_output=True,
        timeout=timeout,
        env=host_env(),
    )


def host_popen(command: list[str], **kwargs) -> subprocess.Popen[str]:
    kwargs.setdefault("env", host_env())
    return subprocess.Popen(command, **kwargs)
