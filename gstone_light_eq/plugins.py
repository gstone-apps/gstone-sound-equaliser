"""Check the LV2 packs gStone Sound Equaliser needs before it touches the sound path.

Calf supplies the bass enhancer. LSP supplies the compressor and the limiter.
Nothing here installs a package or changes a route. The AppImage uses the
Calf and LSP packages already installed on the computer.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from gstone_light_eq import APP_NAME
from gstone_light_eq.chain import BASS_URI, COMPRESSOR_URI, LIMITER_URI
from gstone_light_eq.host import host_run


REQUIRED_URIS: tuple[str, ...] = (BASS_URI, COMPRESSOR_URI, LIMITER_URI)
PACK_HINT = "Also check that the Calf and LSP sound packs are installed."


def pack_install_lines(missing: list[str] | None = None) -> str:
    """Plain-English install commands for the main Linux families."""
    names = missing or ["Calf", "LSP"]
    apt: list[str] = []
    dnf: list[str] = []
    pacman: list[str] = []
    if "Calf" in names:
        apt.append("calf-plugins")
        dnf.append("calf")
        pacman.append("calf")
    if "LSP" in names:
        apt.append("lsp-plugins-lv2")
        dnf.append("lsp-plugins-lv2")
        pacman.append("lsp-plugins-lv2")
    if not apt:
        apt = ["calf-plugins", "lsp-plugins-lv2"]
        dnf = ["calf", "lsp-plugins-lv2"]
        pacman = ["calf", "lsp-plugins-lv2"]
    return (
        "Ubuntu / Linux Mint / Debian: sudo apt install " + " ".join(apt) + "\n"
        "Fedora: sudo dnf install " + " ".join(dnf) + "\n"
        "Arch / CachyOS / Manjaro: sudo pacman -S " + " ".join(pacman)
    )


BOTH_MISSING = (
    f"{APP_NAME} needs two free sound packs that aren't installed on this computer: "
    "Calf and LSP.\n\n"
    + pack_install_lines(["Calf", "LSP"])
)


def default_lv2_roots() -> list[Path]:
    return [
        Path("/usr/lib/lv2"),
        Path("/usr/lib64/lv2"),
        Path.home() / ".lv2",
    ]


def _present_in_blob(blob: str) -> set[str]:
    return {uri for uri in REQUIRED_URIS if uri in blob}


def _missing_from_present(present: set[str]) -> list[str]:
    missing: list[str] = []
    if BASS_URI not in present:
        missing.append("Calf")
    if COMPRESSOR_URI not in present or LIMITER_URI not in present:
        missing.append("LSP")
    return missing


def _present_in_roots(roots: list[Path]) -> set[str]:
    needed = set(REQUIRED_URIS)
    present: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() != ".ttl":
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for uri in needed - present:
                if uri in text:
                    present.add(uri)
            if present == needed:
                return present
    return present


def _lv2ls_text() -> str | None:
    exe = shutil.which("lv2ls")
    if not exe:
        return None
    try:
        result = host_run([exe], check=False, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 and not result.stdout.strip():
        return None
    return result.stdout


def find_missing_packs(
    roots: list[Path] | None = None,
    listing: list[str] | None = None,
) -> list[str]:
    """Return the missing pack names, in the order Calf then LSP.

    `listing` is a ready LV2 list (one URI a line), used by tests and by
    `lv2ls` when it is installed. Otherwise the usual LV2 folders are scanned.
    """
    if listing is not None:
        return _missing_from_present(_present_in_blob("\n".join(listing)))
    if roots is not None:
        return _missing_from_present(_present_in_roots(roots))
    present = _present_in_roots(default_lv2_roots())
    if present != set(REQUIRED_URIS):
        text = _lv2ls_text()
        if text is not None:
            present |= _present_in_blob(text)
    return _missing_from_present(present)


def packs_message(missing: list[str]) -> str:
    if missing == ["Calf", "LSP"]:
        return BOTH_MISSING
    names = " and ".join(missing)
    install = pack_install_lines(missing)
    if len(missing) == 1:
        return (
            f"{APP_NAME} needs a free sound pack that isn't installed on this computer: "
            f"{names}.\n\n{install}"
        )
    return (
        f"{APP_NAME} needs free sound packs that aren't installed on this computer: "
        f"{names}.\n\n{install}"
    )


def with_pack_hint(message: str) -> str:
    text = message.strip() or f"Could not start {APP_NAME}."
    if "sound pack" in text:
        return text
    return f"{text} {PACK_HINT}"
