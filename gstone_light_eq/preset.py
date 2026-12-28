"""Presets for gStone Sound Equaliser.

Warm Bass is the agreed curve. A preset stores the absolute gain of each
of the five bands, in this order: 55 Hz bell, 110 Hz low shelf, 300 Hz
bell, 3 kHz bell, 6 kHz high shelf. The 30 Hz hi-pass is always on and
has no gain.

Older preset files stored bass, mid and treble offsets on top of Warm Bass.
Those still load. The 3 kHz bell had no offset, so it stays at -2 dB.

User-saved copies of the nine built-in presets live in one file:
eq-user-settings.json in the app data folder.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


# slope is the Easy Effects slope step. x2 on the hi-pass is two sections.
BASE_BANDS: tuple[dict, ...] = (
    {"type": "highpass", "frequency": 30.0, "gain_db": 0.0, "q": 0.71, "slope": 2},
    {"type": "bell", "frequency": 55.0, "gain_db": 4.0, "q": 1.0, "slope": 1},
    {"type": "lowshelf", "frequency": 110.0, "gain_db": 5.0, "q": 0.71, "slope": 1},
    {"type": "bell", "frequency": 300.0, "gain_db": -2.0, "q": 0.9, "slope": 1},
    {"type": "bell", "frequency": 3000.0, "gain_db": -2.0, "q": 1.0, "slope": 1},
    {"type": "highshelf", "frequency": 6000.0, "gain_db": -5.0, "q": 0.71, "slope": 1},
)

GAIN_BANDS: tuple[tuple[float, str], ...] = (
    (55.0, "55 Hz"),
    (110.0, "110 Hz"),
    (300.0, "300 Hz"),
    (3000.0, "3 kHz"),
    (6000.0, "6 kHz"),
)

WARM_BASS_GAINS: tuple[float, float, float, float, float] = (4.0, 5.0, -2.0, -2.0, -5.0)
MAX_BAND_DB = 6.0
EQ_OUTPUT_DB = -6.0
BASS_OUTPUT_DB = -3.0
LIMITER_INPUT_DB = 6.0
LIMITER_OUTPUT_DB = 0.5
COMP_THRESHOLD_DB = -18.0
LATE_NIGHT_THRESHOLD_DB = -22.0
# The installed LSP limiter release port stops at 20 ms. The preset asks for 80.
LIMITER_RELEASE_MS = 20.0
LIMITER_RELEASE_ASKED_MS = 80.0

BUILTIN_NAMES: tuple[str, ...] = (
    "Warm Bass",
    "Rock",
    "Pop",
    "Classical",
    "Flat",
    "Voice",
    "Bass Boost",
    "Treble Boost",
    "Late Night",
)
OLD_VOICE_NAME = "Voice (YouTube, podcasts)"
USER_SETTINGS_FILENAME = "eq-user-settings.json"

APP_DIR = Path(__file__).resolve().parent.parent
BUILTIN_PRESET_DIR = APP_DIR / "presets"


def user_data_dir() -> Path:
    return Path.home() / ".local" / "share" / "gstone-light-eq"


def user_settings_path(folder: Path | None = None) -> Path:
    dest = folder if folder is not None else user_data_dir()
    return dest / USER_SETTINGS_FILENAME


def remembered_preset_name(name: str) -> str:
    """Map a saved preset name onto the names used now."""
    cleaned = name.strip()
    if cleaned == OLD_VOICE_NAME:
        return "Voice"
    return cleaned


def preset_is_available(name: str) -> bool:
    wanted = remembered_preset_name(name)
    return wanted in BUILTIN_NAMES


def is_builtin_name(name: str) -> bool:
    folded = name.strip().casefold()
    if folded == OLD_VOICE_NAME.casefold():
        return True
    if any(item.casefold() == folded for item in BUILTIN_NAMES):
        return True
    if BUILTIN_PRESET_DIR.is_dir():
        for path in BUILTIN_PRESET_DIR.glob("*.json"):
            if path.stem.casefold() == folded:
                return True
    return False


@dataclass
class Preset:
    name: str = "Warm Bass"
    gains_db: tuple[float, float, float, float, float] = WARM_BASS_GAINS
    balance: float = 0.0
    comp_threshold_db: float = COMP_THRESHOLD_DB

    def __post_init__(self) -> None:
        gains = tuple(float(item) for item in self.gains_db)
        if len(gains) != len(GAIN_BANDS):
            raise ValueError("A gStone Sound Equaliser preset needs five band gains.")
        self.gains_db = gains  # type: ignore[assignment]
        self.balance = float(self.balance)
        self.comp_threshold_db = float(self.comp_threshold_db)

    def band_gain_db(self, band: dict) -> float:
        if band["type"] == "highpass":
            return 0.0
        freq = float(band["frequency"])
        for index, (band_freq, _label) in enumerate(GAIN_BANDS):
            if band_freq == freq:
                return min(MAX_BAND_DB, float(self.gains_db[index]))
        raise KeyError(freq)

    def to_json(self) -> str:
        payload = {
            "name": self.name,
            "gains_db": [float(item) for item in self.gains_db],
            "balance": self.balance,
            "comp_threshold_db": self.comp_threshold_db,
        }
        return json.dumps(payload, indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Preset:
        data = json.loads(text)
        raw = data.get("gains_db")
        if raw is None:
            bass = float(data.get("bass_db", 0.0))
            mid = float(data.get("mid_db", 0.0))
            treble = float(data.get("treble_db", 0.0))
            raw = (
                WARM_BASS_GAINS[0] + bass,
                WARM_BASS_GAINS[1] + bass,
                WARM_BASS_GAINS[2] + mid,
                WARM_BASS_GAINS[3],
                WARM_BASS_GAINS[4] + treble,
            )
        return cls(
            name=str(data.get("name") or "Warm Bass"),
            gains_db=tuple(float(item) for item in raw),
            balance=float(data.get("balance", 0.0)),
            comp_threshold_db=float(data.get("comp_threshold_db", COMP_THRESHOLD_DB)),
        )


def copy_preset(preset: Preset) -> Preset:
    return Preset(
        name=preset.name,
        gains_db=tuple(preset.gains_db),
        balance=preset.balance,
        comp_threshold_db=preset.comp_threshold_db,
    )


def copy_presets(presets: dict[str, Preset]) -> dict[str, Preset]:
    copied: dict[str, Preset] = {}
    defaults = None
    for name in BUILTIN_NAMES:
        preset = presets.get(name)
        if preset is None:
            if defaults is None:
                defaults = default_presets()
            preset = defaults[name]
        copied[name] = copy_preset(preset)
        copied[name].name = name
    return copied


def _rounded_preset(preset: Preset) -> tuple:
    return (
        preset.name,
        tuple(round(float(item), 4) for item in preset.gains_db),
        round(float(preset.balance), 4),
        round(float(preset.comp_threshold_db), 4),
    )


def presets_match(left: dict[str, Preset], right: dict[str, Preset]) -> bool:
    for name in BUILTIN_NAMES:
        first = left.get(name)
        second = right.get(name)
        if first is None or second is None:
            return False
        if _rounded_preset(first) != _rounded_preset(second):
            return False
    return True


def balance_gains(balance: float) -> tuple[float, float]:
    """Linear left/right gains. Center stays at unity on both sides."""
    clipped = max(-1.0, min(1.0, balance))
    if clipped >= 0.0:
        return (1.0 - clipped, 1.0)
    return (1.0, 1.0 + clipped)


def load_preset(path: Path) -> Preset:
    return Preset.from_json(path.read_text(encoding="utf-8"))


def load_builtin(name: str) -> Preset:
    return load_preset(BUILTIN_PRESET_DIR / f"{name}.json")


def default_presets() -> dict[str, Preset]:
    """The nine built-in presets. Balance starts centred on every default."""
    presets: dict[str, Preset] = {}
    for name in BUILTIN_NAMES:
        try:
            preset = load_builtin(name)
        except (OSError, ValueError, json.JSONDecodeError, KeyError, TypeError):
            preset = Preset(name=name)
        preset.name = name
        preset.balance = 0.0
        presets[name] = preset
    return presets


def _preset_from_entry(name: str, data: object) -> Preset | None:
    if not isinstance(data, dict):
        return None
    try:
        payload = dict(data)
        payload["name"] = name
        preset = Preset.from_json(json.dumps(payload))
    except (TypeError, ValueError, json.JSONDecodeError, KeyError):
        return None
    preset.name = name
    return preset


def _entries_from_settings(data: object) -> dict[str, object]:
    if not isinstance(data, dict):
        return {}
    raw = data.get("presets", data)
    if isinstance(raw, dict):
        return {str(key): value for key, value in raw.items()}
    if isinstance(raw, list):
        entries: dict[str, object] = {}
        for item in raw:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                entries[item["name"]] = item
        return entries
    return {}


def load_user_presets(folder: Path | None = None) -> dict[str, Preset]:
    """Load the nine presets. Missing or broken entries fall back to the built-in default."""
    defaults = default_presets()
    path = user_settings_path(folder)
    if not path.is_file():
        return defaults
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return defaults
    entries = _entries_from_settings(data)
    loaded: dict[str, Preset] = {}
    for name in BUILTIN_NAMES:
        parsed = _preset_from_entry(name, entries.get(name))
        loaded[name] = parsed if parsed is not None else copy_preset(defaults[name])
    return loaded


def _settings_payload(presets: dict[str, Preset]) -> dict:
    filled = copy_presets(presets)
    return {
        "presets": {
            name: {
                "name": name,
                "gains_db": [float(item) for item in filled[name].gains_db],
                "balance": float(filled[name].balance),
                "comp_threshold_db": float(filled[name].comp_threshold_db),
            }
            for name in BUILTIN_NAMES
        }
    }


def save_user_presets(presets: dict[str, Preset], folder: Path | None = None) -> Path:
    """Write all nine presets. A temporary file is replaced so a crash cannot leave a half-written file."""
    dest_dir = folder if folder is not None else user_data_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / USER_SETTINGS_FILENAME
    text = json.dumps(_settings_payload(presets), indent=2) + "\n"
    fd = None
    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=dest_dir,
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = None
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return path


def reset_user_presets(folder: Path | None = None) -> dict[str, Preset]:
    """Delete the saved file if it exists and return the built-in defaults."""
    path = user_settings_path(folder)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    leftover = path.with_name(path.name + ".tmp")
    try:
        leftover.unlink(missing_ok=True)
    except OSError:
        pass
    if path.parent.is_dir():
        for stale in path.parent.glob(f".{path.name}.*.tmp"):
            try:
                stale.unlink(missing_ok=True)
            except OSError:
                pass
    return default_presets()


def iter_presets() -> list[tuple[Path, Preset]]:
    """Built-ins in panel order."""
    items: list[tuple[Path, Preset]] = []
    for name in BUILTIN_NAMES:
        path = BUILTIN_PRESET_DIR / f"{name}.json"
        try:
            preset = load_builtin(name)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        items.append((path, preset))
    return items
