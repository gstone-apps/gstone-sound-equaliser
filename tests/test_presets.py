"""Built-in presets, absolute gains, and the user settings file. These tests do not touch the sound path."""

import json
import tempfile
import unittest
from pathlib import Path

from gstone_light_eq.biquad import cascade_db
from gstone_light_eq.chain import eq_sections, render_conf
from gstone_light_eq.preset import (
    BUILTIN_NAMES,
    BUILTIN_PRESET_DIR,
    COMP_THRESHOLD_DB,
    LATE_NIGHT_THRESHOLD_DB,
    OLD_VOICE_NAME,
    USER_SETTINGS_FILENAME,
    WARM_BASS_GAINS,
    Preset,
    copy_presets,
    default_presets,
    load_builtin,
    load_preset,
    load_user_presets,
    presets_match,
    remembered_preset_name,
    reset_user_presets,
    save_user_presets,
    user_settings_path,
)


RATE = 48000

EXPECTED = {
    "Warm Bass": (4.0, 5.0, -2.0, -2.0, -5.0),
    "Rock": (4.0, 3.0, -2.0, 2.0, 3.0),
    "Pop": (3.0, 2.0, -1.0, 2.0, 3.0),
    "Classical": (1.0, 1.0, 0.0, -1.0, 1.0),
    "Flat": (0.0, 0.0, 0.0, 0.0, 0.0),
    "Voice": (-3.0, -2.0, 1.0, 3.0, 1.0),
    "Bass Boost": (5.0, 6.0, 0.0, 0.0, 0.0),
    "Treble Boost": (0.0, 0.0, 0.0, 2.0, 4.0),
    "Late Night": (1.0, 1.0, 0.0, -1.0, -2.0),
}


class PresetTests(unittest.TestCase):
    def test_warm_bass_matches_the_current_curve(self):
        warm = load_builtin("Warm Bass")
        self.assertEqual(warm.name, "Warm Bass")
        self.assertEqual(warm.gains_db, WARM_BASS_GAINS)
        self.assertEqual(warm.comp_threshold_db, COMP_THRESHOLD_DB)
        self.assertEqual(eq_sections(warm, RATE), eq_sections(Preset(), RATE))

    def test_builtin_table(self):
        self.assertEqual(tuple(EXPECTED), BUILTIN_NAMES)
        self.assertEqual(len(BUILTIN_NAMES), 9)
        self.assertNotIn("Jazz", BUILTIN_NAMES)
        self.assertIn("Voice", BUILTIN_NAMES)
        for name, gains in EXPECTED.items():
            preset = load_builtin(name)
            self.assertEqual(preset.name, name)
            self.assertEqual(preset.gains_db, gains)
            self.assertLessEqual(max(preset.gains_db), 6.0)
            for gain in preset.gains_db:
                self.assertLessEqual(gain, 6.0)
            if name == "Late Night":
                self.assertEqual(preset.comp_threshold_db, LATE_NIGHT_THRESHOLD_DB)
            else:
                self.assertEqual(preset.comp_threshold_db, COMP_THRESHOLD_DB)

    def test_every_builtin_keeps_the_highpass_and_headroom(self):
        from gstone_light_eq.biquad import db_to_linear
        from gstone_light_eq.preset import EQ_OUTPUT_DB

        gain = f"{db_to_linear(EQ_OUTPUT_DB):.10g}"
        for name in BUILTIN_NAMES:
            preset = load_builtin(name)
            names = [section_name for section_name, _section in eq_sections(preset, RATE)]
            self.assertEqual(names[:2], ["eq0_0", "eq0_1"])
            highpass = [section for section_name, section in eq_sections(preset, RATE) if section_name.startswith("eq0_")]
            self.assertLess(cascade_db(highpass, 15.0, RATE), -18.0)
            text = render_conf(preset, None)
            self.assertIn(f'"Gain 1" = {gain}', text)

    def test_old_offsets_become_absolute_gains(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.json"
            path.write_text(
                json.dumps(
                    {
                        "name": "Old",
                        "bass_db": 1.0,
                        "mid_db": -1.0,
                        "treble_db": 2.0,
                        "balance": 0.25,
                    }
                ),
                encoding="utf-8",
            )
            preset = load_preset(path)
        self.assertEqual(preset.gains_db, (5.0, 6.0, -3.0, -2.0, -3.0))
        self.assertEqual(preset.balance, 0.25)
        self.assertEqual(preset.comp_threshold_db, COMP_THRESHOLD_DB)

    def test_first_run_loads_builtin_defaults_with_centred_balance(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertFalse(user_settings_path(folder).exists())
            loaded = load_user_presets(folder)
            self.assertEqual(tuple(loaded), BUILTIN_NAMES)
            for name, gains in EXPECTED.items():
                preset = loaded[name]
                self.assertEqual(preset.name, name)
                self.assertEqual(preset.gains_db, gains)
                self.assertEqual(preset.balance, 0.0)
            self.assertEqual(loaded["Late Night"].comp_threshold_db, LATE_NIGHT_THRESHOLD_DB)
            self.assertTrue(presets_match(loaded, default_presets()))

    def test_save_writes_all_nine_presets(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            presets = default_presets()
            presets["Rock"].gains_db = (1.5, 3.0, -2.0, 2.0, 3.0)
            presets["Rock"].balance = -0.3
            presets["Late Night"].balance = 0.2
            path = save_user_presets(presets, folder)
            self.assertEqual(path.name, USER_SETTINGS_FILENAME)
            self.assertTrue(path.is_file())
            self.assertFalse(path.with_name(path.name + ".tmp").exists())
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("\n"))
            payload = json.loads(text)
            self.assertEqual(tuple(payload["presets"]), BUILTIN_NAMES)
            loaded = load_user_presets(folder)
            self.assertEqual(loaded["Rock"].gains_db, (1.5, 3.0, -2.0, 2.0, 3.0))
            self.assertEqual(loaded["Rock"].balance, -0.3)
            self.assertEqual(loaded["Late Night"].balance, 0.2)
            self.assertEqual(loaded["Late Night"].comp_threshold_db, LATE_NIGHT_THRESHOLD_DB)
            self.assertEqual(loaded["Warm Bass"].gains_db, WARM_BASS_GAINS)
            self.assertEqual(loaded["Warm Bass"].balance, 0.0)

    def test_missing_or_broken_entry_falls_back_to_the_builtin(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = user_settings_path(folder)
            path.write_text(
                json.dumps(
                    {
                        "presets": {
                            "Rock": {
                                "name": "Rock",
                                "gains_db": [1.0, 1.0, 1.0, 1.0, 1.0],
                                "balance": 0.4,
                                "comp_threshold_db": -18.0,
                            },
                            "Pop": {"name": "Pop", "gains_db": [1.0]},
                            "Voice": "broken",
                        }
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            loaded = load_user_presets(folder)
            self.assertEqual(loaded["Rock"].gains_db, (1.0, 1.0, 1.0, 1.0, 1.0))
            self.assertEqual(loaded["Rock"].balance, 0.4)
            self.assertEqual(loaded["Pop"].gains_db, EXPECTED["Pop"])
            self.assertEqual(loaded["Pop"].balance, 0.0)
            self.assertEqual(loaded["Voice"].gains_db, EXPECTED["Voice"])
            self.assertEqual(loaded["Warm Bass"].gains_db, WARM_BASS_GAINS)

    def test_unreadable_settings_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            user_settings_path(folder).write_text("{not json", encoding="utf-8")
            loaded = load_user_presets(folder)
            self.assertTrue(presets_match(loaded, default_presets()))

    def test_reset_deletes_the_settings_file_and_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            presets = copy_presets(default_presets())
            presets["Flat"].balance = 0.5
            save_user_presets(presets, folder)
            self.assertTrue(user_settings_path(folder).is_file())
            restored = reset_user_presets(folder)
            self.assertFalse(user_settings_path(folder).exists())
            self.assertTrue(presets_match(restored, default_presets()))
            self.assertEqual(restored["Flat"].balance, 0.0)
            again = reset_user_presets(folder)
            self.assertTrue(presets_match(again, default_presets()))

    def test_old_voice_name_maps_to_voice(self):
        self.assertEqual(remembered_preset_name(OLD_VOICE_NAME), "Voice")
        self.assertEqual(load_builtin("Voice").name, "Voice")
        self.assertTrue((BUILTIN_PRESET_DIR / "Voice.json").is_file())
        self.assertFalse((BUILTIN_PRESET_DIR / "Jazz.json").is_file())


if __name__ == "__main__":
    unittest.main()
