"""Panel layout. These tests do not touch the sound path."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QPoint, QRect, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QScrollArea  # noqa: E402

from gstone_light_eq.engine import EngineError, RouteState  # noqa: E402
from gstone_light_eq.panel import (  # noqa: E402
    DEFAULT_SCALE,
    POWER_OFF_LABEL,
    POWER_ON_LABEL,
    SAVE_FEEDBACK_MS,
    SIZE_STEPS,
    Panel,
    balance_readout_text,
    keep_off_taskbar,
    power_accessible_name,
)
from gstone_light_eq.preset import BUILTIN_NAMES, USER_SETTINGS_FILENAME, load_builtin  # noqa: E402
from gstone_light_eq.settings import HELP_SECTIONS, HELP_TITLE  # noqa: E402


def _mapped(panel: Panel, widget) -> QRect:
    origin = widget.mapTo(panel, QPoint(0, 0))
    return QRect(origin, widget.size())


class PanelLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])
        quiet = RouteState()
        cls._ui_dir = tempfile.TemporaryDirectory()
        cls._patches = [
            patch("gstone_light_eq.panel.recover_if_stuck", return_value=quiet),
            patch("gstone_light_eq.panel.switch_off", return_value=quiet),
            patch("gstone_light_eq.panel.switch_on", return_value=quiet),
            patch("gstone_light_eq.panel.apply_sliders"),
            patch("gstone_light_eq.panel.follow_once", return_value=quiet),
            patch("gstone_light_eq.panel.user_data_dir", return_value=Path(cls._ui_dir.name)),
        ]
        for item in cls._patches:
            item.start()
        cls.panel = Panel()
        cls.panel.show()
        cls._app.processEvents()
        cls.panel.resize(cls.panel.minimumSize())
        cls._app.processEvents()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.panel.shutdown()
        for item in cls._patches:
            item.stop()
        cls._ui_dir.cleanup()

    def setUp(self) -> None:
        """Put the shared panel back to its own step after another panel restyles the app."""
        panel = self.panel
        panel._apply_theme()
        panel._apply_metrics()
        panel._fit_window()
        self._app.processEvents()

    def test_all_nine_preset_chips_are_shown(self) -> None:
        panel = self.panel
        chips = list(panel._chips.buttons())
        shown = {button.text(): button for button in chips}
        self.assertEqual([button.text() for button in chips], list(BUILTIN_NAMES))
        for name in BUILTIN_NAMES:
            self.assertIn(name, shown)
            button = shown[name]
            self.assertTrue(button.isVisible())
            rect = _mapped(panel, button)
            self.assertGreater(rect.width(), 0)
            self.assertGreater(rect.height(), 0)
            self.assertGreaterEqual(rect.left(), 0)
            self.assertGreaterEqual(rect.top(), 0)
            self.assertLessEqual(rect.right(), panel.width())
            self.assertLessEqual(rect.bottom(), panel.height())
            self.assertGreaterEqual(button.width(), button.sizeHint().width())
        self.assertNotIn("Jazz", shown)
        self.assertFalse(panel.findChildren(QScrollArea))
        tops = sorted(button.mapTo(panel, QPoint(0, 0)).y() for button in chips)
        first_row = [y for y in tops if abs(y - tops[0]) <= 4]
        self.assertEqual(len(first_row), 5)
        self.assertEqual(len(tops) - len(first_row), 4)
        checked = [button.text() for button in chips if button.isChecked()]
        self.assertEqual(checked, ["Warm Bass"])
        self.assertEqual(panel.windowTitle(), "gStone Sound Equaliser")
        self.assertTrue(panel.settings_button.isVisible())
        self._assert_theme_button(panel)
        self._assert_power_centred(panel)
        self._assert_balance_row(panel)
        self.assertEqual(keep_off_taskbar(panel), "unchanged")
        self.assertEqual(panel.windowType(), Qt.WindowType.Window)

    def test_rows_fit_without_overlap_at_minimum_size(self) -> None:
        panel = self.panel
        self.assertAlmostEqual(panel._scale, DEFAULT_SCALE)
        self.assertLess(panel.minimumWidth(), 760)
        self.assertLessEqual(panel.minimumHeight(), 700)
        order = [
            panel.power,
            panel.graph,
            panel.note,
            panel._bands[0],
            panel.balance_readout,
            panel.balance,
            next(button for button in panel._chips.buttons() if button.text() == "Warm Bass"),
            next(button for button in panel.findChildren(type(panel.power)) if button.text() == "Save"),
            panel.status,
        ]
        rects = [_mapped(panel, widget) for widget in order]
        for earlier, later in zip(rects, rects[1:]):
            self.assertLessEqual(earlier.bottom(), later.top())
        for slider in panel._bands:
            rect = _mapped(panel, slider)
            self.assertGreaterEqual(rect.top(), _mapped(panel, panel.graph).bottom())
            self.assertLessEqual(rect.bottom(), _mapped(panel, panel.balance_readout).top())
        captions = [slider._caption for slider in panel._bands]
        self.assertEqual(captions, ["55 Hz", "110 Hz", "300 Hz", "3 kHz", "6 kHz"])
        slider = panel._bands[0]
        _center, top, bottom = slider._track()
        text_bottom = slider._px(2) + slider._px(26)
        self.assertGreaterEqual(top - slider._radius, text_bottom)
        self.assertLessEqual(bottom + slider._radius, slider.height() - slider._px(30))
        font_before = panel.font_px()
        grown = panel.minimumHeight() + 120
        panel.resize(panel.minimumWidth(), grown)
        self._app.processEvents()
        self.assertGreater(panel.graph.height(), panel.graph.minimumHeight())
        self.assertGreater(panel._bands[0].height(), panel._bands[0].minimumHeight())
        self.assertEqual(panel.font_px(), font_before)
        self.assertLessEqual(_mapped(panel, panel.graph).bottom(), _mapped(panel, panel.note).top())
        self.assertLessEqual(_mapped(panel, panel._bands[0]).bottom(), _mapped(panel, panel.balance_readout).top())
        self.assertLessEqual(_mapped(panel, panel.status).bottom(), panel.height())
        panel.resize(panel.minimumSize())
        self._app.processEvents()
        self.assertEqual(panel.status.text(), "Off. The current sound path is unchanged.")
        for label in panel.findChildren(QLabel):
            self.assertNotIn("pactl", label.text().lower())
            self.assertNotIn("easy effects", label.text().lower())
            self.assertNotIn("if the sound is wrong", label.text().lower())

    def _open(self, folder: Path) -> Panel:
        patcher = patch("gstone_light_eq.panel.user_data_dir", return_value=folder)
        patcher.start()
        self.addCleanup(patcher.stop)
        panel = Panel()
        self.addCleanup(panel.shutdown)
        panel.show()
        self._app.processEvents()
        panel.resize(panel.minimumSize())
        self._app.processEvents()
        return panel

    def _assert_theme_button(self, panel: Panel) -> None:
        self.assertEqual(panel.theme.text(), "Light/Dark")
        self.assertGreaterEqual(
            panel.theme.width(),
            panel.theme.fontMetrics().horizontalAdvance("Light/Dark"),
        )
        image = panel.theme.grab().toImage()
        sample = image.pixelColor(max(2, image.width() // 8), image.height() // 2)
        colours = panel._colors()
        accent = colours["accent"]
        chip = colours["chip"]
        self.assertNotEqual(
            f"#{sample.red():02x}{sample.green():02x}{sample.blue():02x}",
            accent.lower(),
        )
        # Outline buttons keep the chip fill, not the accent fill, in both themes.
        self.assertLess(abs(sample.red() - int(chip[1:3], 16)), 40)
        self.assertLess(abs(sample.green() - int(chip[3:5], 16)), 40)
        self.assertLess(abs(sample.blue() - int(chip[5:7], 16)), 40)

    def _assert_power_centred(self, panel: Panel) -> None:
        power = _mapped(panel, panel.power)
        left = _mapped(panel, panel._top_left)
        right = _mapped(panel, panel._top_right)
        self.assertAlmostEqual(left.width(), right.width(), delta=2)
        self.assertAlmostEqual(power.center().x(), panel.rect().center().x(), delta=3)
        self.assertLessEqual(left.right(), power.left())
        self.assertGreaterEqual(right.left(), power.right())
        self._assert_power_label(panel)

    def _assert_power_label(self, panel: Panel) -> None:
        on = panel.power.isChecked()
        self.assertEqual(panel.power.text(), POWER_ON_LABEL if on else POWER_OFF_LABEL)
        self.assertEqual(panel.power.accessibleName(), power_accessible_name(on))
        self.assertEqual(panel.power.toolTip(), power_accessible_name(on))
        self.assertEqual(panel.power.width(), panel.power.height())
        metrics = panel.power.fontMetrics()
        lines = panel.power.text().split("\n")
        self.assertEqual(lines, ["EQ", "ON"] if on else ["EQ", "OFF"])
        text_width = max(metrics.horizontalAdvance(line) for line in lines)
        text_height = metrics.height() * len(lines)
        half_w = text_width / 2
        half_h = text_height / 2
        radius = min(panel.power.width(), panel.power.height()) / 2 - 3
        for x, y in ((-half_w, -half_h), (half_w, -half_h), (-half_w, half_h), (half_w, half_h)):
            self.assertLessEqual((x * x + y * y) ** 0.5, radius)
        image = panel.power.grab().toImage()
        colours = panel._colors()
        fill = colours["accent"] if on else colours["power_off"]
        sample_x = max(4, (image.width() - text_width) // 4)
        sample = image.pixelColor(sample_x, image.height() // 2)
        self.assertLess(abs(sample.red() - int(fill[1:3], 16)), 40)
        self.assertLess(abs(sample.green() - int(fill[3:5], 16)), 40)
        self.assertLess(abs(sample.blue() - int(fill[5:7], 16)), 40)
        text_colour = colours["accent_text"] if on else colours["text"]
        ink = 0
        border = 6 if on else 4
        cx = (image.width() - 1) / 2
        cy = (image.height() - 1) / 2
        outer = min(image.width(), image.height()) / 2 - 1
        inner = min(image.width(), image.height()) / 2 - border
        for y in range(image.height()):
            for x in range(image.width()):
                distance = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                if distance > outer:
                    continue
                pixel = image.pixelColor(x, y)
                if (
                    abs(pixel.red() - int(text_colour[1:3], 16)) < 12
                    and abs(pixel.green() - int(text_colour[3:5], 16)) < 12
                    and abs(pixel.blue() - int(text_colour[5:7], 16)) < 12
                ):
                    ink += 1
                    self.assertLessEqual(distance, inner)
        self.assertGreater(ink, 8)

    def _assert_balance_row(self, panel: Panel) -> None:
        readout = _mapped(panel, panel.balance_readout)
        left = _mapped(panel, panel.balance_left)
        slider = _mapped(panel, panel.balance)
        right = _mapped(panel, panel.balance_right)
        self.assertEqual(panel.balance_left.text(), "L")
        self.assertEqual(panel.balance_right.text(), "R")
        self.assertTrue(panel.balance_readout.text().startswith("Balance:"))
        self.assertNotIn("center", panel.balance_readout.text().lower())
        self.assertLessEqual(readout.bottom(), slider.top())
        self.assertLessEqual(left.right(), slider.left())
        self.assertGreaterEqual(right.left(), slider.right())
        self.assertLess(left.center().x(), slider.center().x())
        self.assertGreater(right.center().x(), slider.center().x())
        self.assertEqual(panel.balance_readout.text(), balance_readout_text(panel.balance.value() / 100.0))

    def _assert_fits(self, panel: Panel) -> None:
        self.assertGreaterEqual(panel.font_px(), 13)
        self.assertGreaterEqual(panel.note.font().pixelSize(), 13)
        chips = {button.text(): button for button in panel._chips.buttons()}
        for name in BUILTIN_NAMES:
            button = chips[name]
            self.assertTrue(button.isVisible())
            rect = _mapped(panel, button)
            self.assertGreaterEqual(rect.left(), 0)
            self.assertGreaterEqual(rect.top(), 0)
            self.assertLessEqual(rect.right(), panel.width())
            self.assertLessEqual(rect.bottom(), panel.height())
            self.assertGreaterEqual(button.width(), button.fontMetrics().horizontalAdvance(name))
        voice = chips["Voice"]
        self.assertEqual(voice.text(), "Voice")
        self.assertFalse(panel.findChildren(QScrollArea))
        if panel._scale < 0.75:
            self.assertFalse(panel.graph.isVisible())
            self.assertFalse(panel.note.isVisible())
        else:
            self.assertTrue(panel.graph.isVisible())
            self.assertTrue(panel.note.isVisible())
        order = [
            panel.power,
            panel.graph,
            panel.note,
            panel._bands[0],
            panel.balance_readout,
            panel.balance,
            chips["Warm Bass"],
            panel.status,
        ]
        order = [widget for widget in order if widget.isVisible()]
        rects = [_mapped(panel, widget) for widget in order]
        for earlier, later in zip(rects, rects[1:]):
            self.assertLessEqual(earlier.bottom(), later.top())
        for widget in (panel.power, panel.smaller, panel.bigger, panel.theme, panel.settings_button, panel.quit_button):
            rect = _mapped(panel, widget)
            self.assertTrue(widget.isVisible())
            self.assertGreaterEqual(rect.left(), 0)
            self.assertGreaterEqual(rect.top(), 0)
            self.assertLessEqual(rect.right(), panel.width())
            self.assertLessEqual(rect.bottom(), panel.height())
            self.assertGreaterEqual(rect.width(), 24)
            self.assertGreaterEqual(rect.height(), 24)
        self.assertEqual(panel.save_button.text(), "Save")
        self.assertEqual(panel.reset_button.text(), "Reset")
        self.assertEqual(panel.quit_button.text(), "Quit")
        self.assertGreaterEqual(
            panel.quit_button.width(),
            panel.quit_button.fontMetrics().horizontalAdvance("Quit"),
        )
        labels = [button.text() for button in panel.findChildren(type(panel.quit_button))]
        self.assertNotIn("Load file", labels)
        self._assert_theme_button(panel)
        self._assert_power_centred(panel)
        self._assert_balance_row(panel)

    def test_size_steps_change_the_text_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            start = panel.font_px()
            self.assertEqual(panel.note.font().pixelSize(), start)
            panel.bigger.click()
            self._app.processEvents()
            self.assertEqual(panel._scale, 1.0)
            self.assertEqual(panel.font_px(), 18)
            self.assertGreater(panel.font_px(), start)
            self.assertGreaterEqual(panel.minimumWidth(), 760)
            self.assertLessEqual(panel.minimumHeight(), 700)
            panel.resize(panel.width() + 100, panel.height() + 80)
            self._app.processEvents()
            self.assertEqual(panel.font_px(), 18)
            panel.smaller.click()
            self._app.processEvents()
            self.assertEqual(panel.font_px(), start)
            while panel.smaller.isEnabled():
                panel.smaller.click()
            self.assertFalse(panel.smaller.isEnabled())
            self.assertEqual(panel.smaller.toolTip(), "Make smaller")
            while panel.bigger.isEnabled():
                panel.bigger.click()
            self.assertFalse(panel.bigger.isEnabled())
            self.assertEqual(panel.bigger.toolTip(), "Make bigger")
            self.assertEqual(panel._scale, SIZE_STEPS[-1])
            self.assertGreater(panel.font_px(), 18)

    def test_smallest_step_stays_readable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            seen: list[float] = []
            while panel.smaller.isEnabled():
                panel.smaller.click()
            self._app.processEvents()
            panel.resize(panel.minimumSize())
            self._app.processEvents()
            while True:
                panel.resize(panel.minimumSize())
                self._app.processEvents()
                seen.append(panel._scale)
                self._assert_fits(panel)
                if panel._scale == 1.0:
                    self.assertEqual(panel.font_px(), 18)
                if not panel.bigger.isEnabled():
                    break
                panel.bigger.click()
                self._app.processEvents()
            self.assertEqual(seen, list(SIZE_STEPS))
            self.assertGreaterEqual(min(panel.font_px() for _ in seen), 13)
            self.assertEqual(panel.status.text(), "Off. The current sound path is unchanged.")

    def test_size_is_remembered_without_losing_the_theme(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch("gstone_light_eq.panel.user_data_dir", return_value=folder):
                (folder / "ui.json").write_text(json.dumps({"dark": False}) + "\n", encoding="utf-8")
                panel = Panel()
                panel.show()
                self._app.processEvents()
                self.assertFalse(panel._dark)
                self.assertAlmostEqual(panel._scale, DEFAULT_SCALE)
                panel.bigger.click()
                self._app.processEvents()
                saved = json.loads((folder / "ui.json").read_text(encoding="utf-8"))
                self.assertFalse(saved["dark"])
                self.assertAlmostEqual(saved["scale"], 1.0)
                panel.theme.click()
                saved = json.loads((folder / "ui.json").read_text(encoding="utf-8"))
                self.assertTrue(saved["dark"])
                self.assertAlmostEqual(saved["scale"], 1.0)
                panel.shutdown()
                again = Panel()
                self.assertTrue(again._dark)
                self.assertAlmostEqual(again._scale, 1.0)
                again.smaller.click()
                saved = json.loads((folder / "ui.json").read_text(encoding="utf-8"))
                self.assertTrue(saved["dark"])
                self.assertAlmostEqual(saved["scale"], DEFAULT_SCALE)
                again.shutdown()

    def test_same_step_is_the_same_size(self) -> None:
        """A step's size does not depend on the size the window had before the press."""
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            sizes: dict[float, tuple[int, int]] = {}

            def remember() -> None:
                self._app.processEvents()
                scale = panel._scale
                size = (panel.width(), panel.height())
                self.assertEqual(size, (panel.minimumWidth(), panel.minimumHeight()))
                if scale in sizes:
                    self.assertEqual(size, sizes[scale])
                else:
                    sizes[scale] = size

            while panel.smaller.isEnabled():
                panel.smaller.click()
                remember()
            while panel.bigger.isEnabled():
                panel.bigger.click()
                remember()
            while panel.smaller.isEnabled():
                panel.smaller.click()
                remember()
            self.assertEqual(set(sizes), set(SIZE_STEPS))
            scale = panel._scale
            panel.resize(panel.width() + 140, panel.height() + 100)
            self._app.processEvents()
            self.assertGreater(panel.width(), sizes[scale][0])
            panel.bigger.click()
            self._app.processEvents()
            self.assertEqual((panel.width(), panel.height()), sizes[panel._scale])
            panel.smaller.click()
            self._app.processEvents()
            self.assertEqual((panel.width(), panel.height()), sizes[scale])
            fresh_scale = panel._scale
            panel.shutdown()
            again = Panel()
            self.addCleanup(again.shutdown)
            again.show()
            self._app.processEvents()
            self.assertAlmostEqual(again._scale, fresh_scale)
            self.assertEqual((again.width(), again.height()), sizes[fresh_scale])

    def test_compact_layout_hides_the_curve_below_75(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            while panel.smaller.isEnabled():
                panel.smaller.click()
            self._app.processEvents()
            self.assertLess(panel._scale, 0.75)
            self.assertFalse(panel.graph.isVisible())
            self.assertFalse(panel.note.isVisible())
            self._assert_fits(panel)
            compact_height = panel.height()
            while panel._scale < 0.75:
                panel.bigger.click()
                self._app.processEvents()
            self.assertGreaterEqual(panel._scale, 0.75)
            self.assertTrue(panel.graph.isVisible())
            self.assertTrue(panel.note.isVisible())
            self.assertGreater(panel.height(), compact_height + 40)
            slider = panel._bands[0]
            _center, top, bottom = slider._track()
            text_bottom = slider._px(2) + slider._px(26)
            self.assertGreaterEqual(top - slider._radius, text_bottom)
            self.assertLessEqual(bottom + slider._radius, slider.height() - slider._px(30))

    def test_preset_name_theme_and_size_are_restored_without_unsaved_sliders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch("gstone_light_eq.panel.user_data_dir", return_value=folder):
                panel = Panel()
                self.addCleanup(panel.shutdown)
                panel.show()
                self._app.processEvents()
                rock = next(button for button in panel._chips.buttons() if button.text() == "Rock")
                rock.click()
                self._app.processEvents()
                panel._bands[0].setValue(15)
                panel.balance.setValue(-30)
                panel.bigger.click()
                self._app.processEvents()
                panel.theme.click()
                saved = json.loads((folder / "ui.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["preset"], "Rock")
                self.assertNotIn("gains_db", saved)
                self.assertNotIn("balance", saved)
                self.assertFalse(saved["dark"])
                self.assertAlmostEqual(saved["scale"], 1.0)
                panel.shutdown()
                again = Panel()
                self.addCleanup(again.shutdown)
                self.assertEqual(again._selected_name, "Rock")
                self.assertEqual(again._bands[0].value(), 40)
                self.assertEqual(again.balance.value(), 0)
                self.assertFalse(again._dark)
                self.assertAlmostEqual(again._scale, 1.0)
                checked = [button.text() for button in again._chips.buttons() if button.isChecked()]
                self.assertEqual(checked, ["Rock"])
                late = next(button for button in again._chips.buttons() if button.text() == "Late Night")
                late.click()
                self._app.processEvents()
                again.shutdown()
                restored = Panel()
                self.addCleanup(restored.shutdown)
                self.assertEqual(restored._selected_name, "Late Night")
                self.assertAlmostEqual(restored._comp_threshold, -22.0)
                self.assertFalse(restored._dark)
                self.assertAlmostEqual(restored._scale, 1.0)

    def test_closing_the_panel_does_not_switch_the_sound_off(self) -> None:
        from gstone_light_eq import panel as panel_mod

        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            panel.power.setChecked(True)
            panel.power.setText(POWER_ON_LABEL)
            panel_mod.switch_off.reset_mock()
            panel.close()
            self._app.processEvents()
            panel_mod.switch_off.assert_not_called()
            self.assertFalse(panel.isVisible())
            self.assertTrue(panel.power.isChecked())
            panel.quit_button.click()
            panel_mod.switch_off.assert_called()
            self.assertFalse(panel.power.isChecked())

    def test_quiet_login_hides_the_panel_and_leaves_easyeffects(self) -> None:
        from gstone_light_eq import panel as panel_mod
        from gstone_light_eq.__main__ import quiet_start, should_raise_window

        self.assertTrue(quiet_start(["--background"]))
        self.assertFalse(quiet_start([]))
        self.assertFalse(should_raise_window(b"quiet\n"))
        self.assertTrue(should_raise_window(b"raise\n"))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch("gstone_light_eq.panel.user_data_dir", return_value=folder):
                panel = Panel()
                self.addCleanup(panel.shutdown)
                self.assertFalse(panel.isVisible())
                panel_mod.switch_on.reset_mock()
                with (
                    patch.object(panel, "_start_watch") as watch,
                    patch("gstone_light_eq.panel.default_sink", return_value="easyeffects_sink"),
                ):
                    panel.start_quietly()
                panel_mod.switch_on.assert_not_called()
                watch.assert_not_called()
                self.assertFalse(panel.isVisible())
                self.assertFalse(panel.power.isChecked())
                with (
                    patch.object(panel, "_start_watch") as watch,
                    patch("gstone_light_eq.panel.default_sink", return_value="speakers"),
                    patch("gstone_light_eq.panel.QMessageBox.warning") as warn,
                    patch("gstone_light_eq.panel.switch_on", side_effect=EngineError("missing packs")),
                ):
                    panel.start_quietly()
                    warn.assert_not_called()
                    self.assertFalse(panel.isVisible())
                    self.assertEqual(panel._pending_message, "missing packs")
                    panel._reveal_pending_message()
                    warn.assert_called_once()
                fresh = Panel()
                self.addCleanup(fresh.shutdown)
                with (
                    patch.object(fresh, "_start_watch") as watch,
                    patch("gstone_light_eq.panel.default_sink", return_value="speakers"),
                ):
                    fresh.start_quietly()
                self.assertFalse(fresh.isVisible())
                self.assertTrue(fresh.power.isChecked())
                self.assertEqual(fresh.power.text(), POWER_ON_LABEL)
                self.assertEqual(fresh.power.accessibleName(), "EQ: ON")
                watch.assert_called_once()

    def test_largest_step_fits_a_1080_screen(self) -> None:
        # 1080 minus the 46 px desktop panel on this machine, minus a title bar.
        work_area = 1034
        title_bar = 46
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            while panel.bigger.isEnabled():
                panel.bigger.click()
                self._app.processEvents()
            self.assertEqual(panel._scale, SIZE_STEPS[-1])
            self.assertLessEqual(panel.height() + title_bar, work_area)
            self.assertLessEqual(panel.width(), 1920)
            self._assert_fits(panel)

    def test_remembered_voice_name_and_missing_preset(self) -> None:
        from gstone_light_eq.preset import OLD_VOICE_NAME

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch("gstone_light_eq.panel.user_data_dir", return_value=folder):
                (folder / "ui.json").write_text(
                    json.dumps(
                        {
                            "preset": OLD_VOICE_NAME,
                            "gains_db": [1.0, 1.0, 1.0, 1.0, 1.0],
                            "balance": 0.4,
                            "comp_threshold_db": -18.0,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                panel = Panel()
                self.addCleanup(panel.shutdown)
                self.assertEqual(panel._selected_name, "Voice")
                self.assertEqual(panel._bands[0].value(), -30)
                self.assertEqual(panel.balance.value(), 0)
                checked = [button.text() for button in panel._chips.buttons() if button.isChecked()]
                self.assertEqual(checked, ["Voice"])
                panel.shutdown()
                (folder / "ui.json").write_text(
                    json.dumps(
                        {
                            "preset": "Jazz",
                            "gains_db": [2.0, 2.0, 0.0, 1.0, 2.0],
                            "balance": 0.0,
                            "comp_threshold_db": -18.0,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                fallback = Panel()
                self.addCleanup(fallback.shutdown)
                self.assertEqual(fallback._selected_name, "Warm Bass")
                checked = [button.text() for button in fallback._chips.buttons() if button.isChecked()]
                self.assertEqual(checked, ["Warm Bass"])

    def test_settings_window_follows_theme_and_saves_accent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            home = Path(tmp) / "home"
            home.mkdir()
            with (
                patch("gstone_light_eq.panel.user_data_dir", return_value=folder),
                patch("gstone_light_eq.settings.Path.home", return_value=home),
            ):
                panel = Panel()
                self.addCleanup(panel.shutdown)
                panel.show()
                self._app.processEvents()
                panel.settings_button.click()
                self._app.processEvents()
                settings = panel._settings
                self.assertIsNotNone(settings)
                self.assertTrue(settings.isVisible())
                self.assertEqual(settings.name_label.text(), "gStone Sound Equaliser")
                self.assertEqual(settings.version_label.text(), "Version: 1.10")
                self.assertEqual(settings.licence_label.text(), "Licence: GPL-3.0-or-later")
                self.assertEqual(settings.credit_label.text(), "Wayne Fletcher (gStone)")
                self.assertEqual(settings.windowTitle(), "Settings")
                self.assertGreaterEqual(settings.minimumWidth(), 400)
                self.assertGreaterEqual(settings.width(), 400)
                self.assertEqual(settings.feedback_heading.text(), "Support / feedback")
                headings = [
                    label.text()
                    for label in settings.findChildren(QLabel)
                    if label.objectName() == "settingsHeading"
                ]
                self.assertIn("Support / feedback", headings)
                self.assertNotIn("Support", headings)
                self.assertLess(settings.feedback_heading.y(), settings.feedback_link.y())
                self.assertLess(settings.feedback_link.y(), settings.support_link.y())
                self.assertIn("https://ko-fi.com/fletchgstoneapps", settings.support_link.text())
                self.assertIn("Buy me a coffee", settings.support_link.text())
                self.assertNotIn("Support", settings.support_link.text())
                self.assertTrue(settings.support_link.openExternalLinks())
                self.assertIn("mailto:gstoneapps@protonmail.com", settings.feedback_link.text())
                self.assertIn("gstoneapps@protonmail.com", settings.feedback_link.text())
                self.assertTrue(settings.feedback_link.openExternalLinks())
                default_width = settings.minimumWidth()
                while panel.smaller.isEnabled():
                    panel.smaller.click()
                    self._app.processEvents()
                self.assertLess(settings.minimumWidth(), default_width)
                self.assertGreaterEqual(settings.width(), settings.minimumWidth())
                while panel.bigger.isEnabled():
                    panel.bigger.click()
                    self._app.processEvents()
                self.assertGreater(settings.minimumWidth(), default_width)
                self.assertGreaterEqual(settings.width(), settings.minimumWidth())
                panel._set_scale(DEFAULT_SCALE)
                self._app.processEvents()
                self.assertEqual(settings.minimumWidth(), default_width)
                self.assertFalse(settings.windowIcon().isNull())
                self.assertFalse(panel.windowIcon().isNull())
                self.assertFalse(settings.autostart.isChecked())
                settings.autostart.setChecked(True)
                desktop = home / ".config" / "autostart" / "gstone-light-eq.desktop"
                self.assertTrue(desktop.is_file())
                text = desktop.read_text(encoding="utf-8")
                self.assertIn("Name=gStone Sound Equaliser", text)
                self.assertIn("--background", text)
                self.assertIn("Icon=gstone-sound-equaliser", text)
                self.assertNotIn("audio-equalizer", text)
                settings.autostart.setChecked(False)
                self.assertFalse(desktop.exists())
                blue = next(
                    button
                    for button in settings._accents.buttons()
                    if button.property("accentKey") == "blue"
                )
                blue.click()
                saved = json.loads((folder / "ui.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["accent"], "blue")
                self.assertEqual(panel._accent, "blue")
                panel.theme.click()
                self._app.processEvents()
                self.assertFalse(panel._dark)
                settings.close()

    def test_tray_menu_toggles_eq_and_quit_matches_the_panel(self) -> None:
        from gstone_light_eq.tray import AppTray

        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            tray = AppTray(panel)
            self.assertEqual(tray.icon.toolTip(), "gStone Sound Equaliser")
            self.assertEqual(tray.open_action.text(), "Open")
            self.assertEqual(tray.eq_action.text(), "Switch EQ on")
            self.assertEqual(tray.quit_action.text(), "Quit")
            self.assertFalse(tray.icon.icon().isNull())
            off_image = tray.icon.icon().pixmap(24, 24).toImage()
            tray._toggle_eq()
            self._app.processEvents()
            self.assertTrue(panel.power.isChecked())
            self.assertEqual(tray.eq_action.text(), "Switch EQ off")
            on_image = tray.icon.icon().pixmap(24, 24).toImage()
            self.assertNotEqual(off_image, on_image)
            tray._toggle_eq()
            self._app.processEvents()
            self.assertFalse(panel.power.isChecked())
            self.assertEqual(tray.eq_action.text(), "Switch EQ on")
            self.assertEqual(tray.icon.icon().pixmap(24, 24).toImage(), off_image)
            tray._toggle_eq()
            self._app.processEvents()
            self.assertTrue(panel.power.isChecked())
            self.assertEqual(tray.eq_action.text(), "Switch EQ off")
            tray._open()
            self.assertTrue(panel.isVisible())
            panel.close()
            self._app.processEvents()
            self.assertFalse(panel.isVisible())
            self.assertTrue(panel.power.isChecked())
            tray._quit()
            self.assertFalse(panel.power.isChecked())

    def test_balance_readout_uses_centre_and_percent(self) -> None:
        self.assertEqual(balance_readout_text(0.0), "Balance: Centre")
        self.assertEqual(balance_readout_text(-0.2), "Balance: L 20%")
        self.assertEqual(balance_readout_text(0.2), "Balance: R 20%")
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            self.assertEqual(panel.balance_readout.text(), "Balance: Centre")
            panel.balance.setValue(-20)
            self._app.processEvents()
            self.assertEqual(panel.balance_readout.text(), "Balance: L 20%")
            panel.balance.setValue(20)
            self._app.processEvents()
            self.assertEqual(panel.balance_readout.text(), "Balance: R 20%")
            while panel.smaller.isEnabled():
                panel.smaller.click()
            self._app.processEvents()
            self._assert_power_centred(panel)
            self._assert_balance_row(panel)
            while panel.bigger.isEnabled():
                panel.bigger.click()
            self._app.processEvents()
            self._assert_power_centred(panel)
            self._assert_balance_row(panel)

    def test_power_label_fits_at_every_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            self.assertEqual(panel.power.text(), POWER_OFF_LABEL)
            self.assertEqual(panel.power.accessibleName(), "EQ: OFF")
            for dark in (True, False):
                if panel._dark != dark:
                    panel.theme.click()
                    self._app.processEvents()
                while panel.smaller.isEnabled():
                    panel.smaller.click()
                    self._app.processEvents()
                while True:
                    panel.resize(panel.minimumSize())
                    self._app.processEvents()
                    self.assertFalse(panel.power.isChecked())
                    self._assert_power_label(panel)
                    self._assert_power_centred(panel)
                    panel.power.click()
                    self._app.processEvents()
                    self.assertTrue(panel.power.isChecked())
                    self._assert_power_label(panel)
                    self._assert_power_centred(panel)
                    panel.power.click()
                    self._app.processEvents()
                    self.assertFalse(panel.power.isChecked())
                    if not panel.bigger.isEnabled():
                        break
                    panel.bigger.click()
                    self._app.processEvents()

    def _tick_sample(self, panel: Panel) -> tuple[int, int, int]:
        tick = panel.balance.centre_tick_rect()
        image = panel.balance.grab().toImage()
        colour = image.pixelColor(tick.center().x(), tick.center().y())
        return colour.red(), colour.green(), colour.blue()

    def _groove_sample(self, panel: Panel) -> tuple[int, int, int]:
        tick = panel.balance.centre_tick_rect()
        image = panel.balance.grab().toImage()
        x = min(image.width() - 2, tick.right() + max(8, panel._px(12)))
        colour = image.pixelColor(x, tick.center().y())
        return colour.red(), colour.green(), colour.blue()

    def test_balance_centre_tick_is_visible_and_scales(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            panel.balance.setValue(40)
            self._app.processEvents()
            heights: dict[float, int] = {}
            for dark in (True, False):
                if panel._dark != dark:
                    panel.theme.click()
                    self._app.processEvents()
                while panel.smaller.isEnabled():
                    panel.smaller.click()
                    self._app.processEvents()
                while True:
                    panel.balance.setValue(40)
                    self._app.processEvents()
                    tick = panel.balance.centre_tick_rect()
                    slider = panel.balance.rect()
                    self.assertGreaterEqual(tick.width(), 2)
                    self.assertGreater(tick.height(), tick.width())
                    self.assertTrue(slider.contains(tick.center()))
                    self.assertAlmostEqual(tick.center().x(), slider.center().x(), delta=2)
                    tick_rgb = self._tick_sample(panel)
                    groove_rgb = self._groove_sample(panel)
                    muted = panel._colors()["muted"]
                    self.assertLess(abs(tick_rgb[0] - int(muted[1:3], 16)), 40)
                    self.assertLess(abs(tick_rgb[1] - int(muted[3:5], 16)), 40)
                    self.assertLess(abs(tick_rgb[2] - int(muted[5:7], 16)), 40)
                    self.assertGreater(
                        abs(tick_rgb[0] - groove_rgb[0])
                        + abs(tick_rgb[1] - groove_rgb[1])
                        + abs(tick_rgb[2] - groove_rgb[2]),
                        30,
                    )
                    previous = heights.get(panel._scale)
                    if previous is None:
                        heights[panel._scale] = tick.height()
                    else:
                        self.assertEqual(tick.height(), previous)
                    if panel._scale in heights and panel._scale != SIZE_STEPS[0]:
                        smaller = SIZE_STEPS[SIZE_STEPS.index(panel._scale) - 1]
                        if smaller in heights:
                            self.assertGreaterEqual(tick.height(), heights[smaller])
                    if not panel.bigger.isEnabled():
                        break
                    panel.bigger.click()
                    self._app.processEvents()
            self.assertEqual(set(heights), set(SIZE_STEPS))
            self.assertGreater(heights[SIZE_STEPS[-1]], heights[SIZE_STEPS[0]])
            panel.balance.setValue(0)
            self._app.processEvents()
            self._assert_balance_row(panel)

    def test_theme_button_stays_an_outline_in_both_themes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            self.assertTrue(panel._dark)
            self.assertFalse(panel.theme.isChecked())
            self._assert_theme_button(panel)
            panel.theme.click()
            self._app.processEvents()
            self.assertFalse(panel._dark)
            self.assertTrue(panel.theme.isChecked())
            self._assert_theme_button(panel)
            self._assert_power_centred(panel)
            panel.theme.click()
            self._app.processEvents()
            self.assertTrue(panel._dark)
            self.assertFalse(panel.theme.isChecked())
            self._assert_theme_button(panel)

    def _chip(self, panel: Panel, name: str):
        return next(button for button in panel._chips.buttons() if button.text() == name)

    def _answer_reset(self, accept: bool) -> None:
        def answer() -> None:
            for widget in self._app.topLevelWidgets():
                if not isinstance(widget, QMessageBox) or not widget.isVisible():
                    continue
                self.assertEqual(widget.defaultButton(), widget.button(QMessageBox.StandardButton.Cancel))
                self.assertIn("Reset all presets to their default settings?", widget.text())
                self.assertIn("eq-user-settings.json", widget.text())
                if accept:
                    for button in widget.buttons():
                        if button.text() == "Reset":
                            button.click()
                            return
                widget.button(QMessageBox.StandardButton.Cancel).click()
                return

        QTimer.singleShot(0, answer)

    def test_first_run_disables_save_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            self.assertFalse((Path(tmp) / USER_SETTINGS_FILENAME).exists())
            self.assertEqual(panel.balance.value(), 0)
            self.assertEqual(panel.balance_readout.text(), "Balance: Centre")
            self.assertTrue(panel.save_button.isEnabled())
            self.assertEqual(panel.save_button.property("saveState"), "clean")
            self.assertFalse(panel.reset_button.isEnabled())
            self.assertEqual(
                [button.text() for button in panel._chips.buttons()],
                list(BUILTIN_NAMES),
            )
            labels = [button.text() for button in (panel.save_button, panel.reset_button, panel.quit_button)]
            self.assertEqual(labels, ["Save", "Reset", "Quit"])

    def test_edits_enable_save_and_survive_preset_switches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            panel._bands[0].setValue(15)
            self._app.processEvents()
            self.assertTrue(panel.save_button.isEnabled())
            self.assertEqual(panel.save_button.property("saveState"), "dirty")
            self.assertTrue(panel.reset_button.isEnabled())
            self._chip(panel, "Rock").click()
            self._app.processEvents()
            self.assertEqual(panel._bands[0].value(), 40)
            panel.balance.setValue(25)
            self._app.processEvents()
            self._chip(panel, "Warm Bass").click()
            self._app.processEvents()
            self.assertEqual(panel._bands[0].value(), 15)
            self.assertEqual(panel.balance.value(), 0)
            self._chip(panel, "Rock").click()
            self._app.processEvents()
            self.assertEqual(panel._bands[0].value(), 40)
            self.assertEqual(panel.balance.value(), 25)
            self.assertTrue(panel.save_button.isEnabled())

    def test_save_writes_all_presets_and_disables_save(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            panel = self._open(folder)
            panel._bands[0].setValue(15)
            panel.balance.setValue(-20)
            self._chip(panel, "Pop").click()
            self._app.processEvents()
            panel._bands[4].setValue(10)
            self.assertTrue(panel.save_button.isEnabled())
            panel.save_button.click()
            self._app.processEvents()
            path = folder / USER_SETTINGS_FILENAME
            self.assertTrue(path.is_file())
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(tuple(payload["presets"]), BUILTIN_NAMES)
            self.assertAlmostEqual(payload["presets"]["Warm Bass"]["gains_db"][0], 1.5)
            self.assertAlmostEqual(payload["presets"]["Warm Bass"]["balance"], -0.2)
            self.assertAlmostEqual(payload["presets"]["Pop"]["gains_db"][4], 1.0)
            self.assertEqual(payload["presets"]["Late Night"]["comp_threshold_db"], -22.0)
            self.assertTrue(panel.save_button.isEnabled())
            self.assertEqual(panel.save_button.property("saveState"), "saved")
            self.assertTrue(panel.reset_button.isEnabled())
            self.assertEqual(len(panel._chips.buttons()), 9)

    def test_restart_loads_saved_presets_and_ignores_stale_ui_sliders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch("gstone_light_eq.panel.user_data_dir", return_value=folder):
                panel = Panel()
                self.addCleanup(panel.shutdown)
                panel.show()
                self._app.processEvents()
                self._chip(panel, "Rock").click()
                panel._bands[0].setValue(15)
                panel.balance.setValue(-30)
                panel.save_button.click()
                self._app.processEvents()
                panel.shutdown()
                (folder / "ui.json").write_text(
                    json.dumps(
                        {
                            "preset": "Rock",
                            "gains_db": [0.0, 0.0, 0.0, 0.0, 0.0],
                            "balance": 0.5,
                            "dark": True,
                            "scale": 0.85,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                again = Panel()
                self.addCleanup(again.shutdown)
                self.assertEqual(again._selected_name, "Rock")
                self.assertEqual(again._bands[0].value(), 15)
                self.assertEqual(again.balance.value(), -30)
                self.assertTrue(again.save_button.isEnabled())
                self.assertEqual(again.save_button.property("saveState"), "clean")
                self.assertTrue(again.reset_button.isEnabled())

    def test_reset_cancel_keeps_settings_and_confirm_restores_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            panel = self._open(folder)
            self._chip(panel, "Voice").click()
            self._app.processEvents()
            panel._bands[0].setValue(5)
            panel.balance.setValue(40)
            panel.save_button.click()
            self._app.processEvents()
            path = folder / USER_SETTINGS_FILENAME
            self.assertTrue(path.is_file())
            before = path.read_text(encoding="utf-8")
            self._answer_reset(False)
            panel.reset_button.click()
            self._app.processEvents()
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            self.assertEqual(panel._bands[0].value(), 5)
            self.assertEqual(panel.balance.value(), 40)
            self.assertTrue(panel.save_button.isEnabled())
            self.assertEqual(panel.save_button.property("saveState"), "saved")
            self.assertTrue(panel.reset_button.isEnabled())
            panel._bands[1].setValue(0)
            self.assertTrue(panel.save_button.isEnabled())
            self.assertEqual(panel.save_button.property("saveState"), "dirty")
            self._answer_reset(True)
            panel.reset_button.click()
            self._app.processEvents()
            self.assertFalse(path.exists())
            voice = load_builtin("Voice")
            self.assertEqual(panel._selected_name, "Voice")
            self.assertEqual(panel._bands[0].value(), round(voice.gains_db[0] * 10))
            self.assertEqual(panel.balance.value(), 0)
            self.assertEqual(panel.balance_readout.text(), "Balance: Centre")
            self.assertTrue(panel.save_button.isEnabled())
            self.assertEqual(panel.save_button.property("saveState"), "clean")
            self.assertFalse(panel.reset_button.isEnabled())
            self.assertEqual(len(panel._chips.buttons()), 9)

    def _assert_no_band_balance_overlap(self, panel: Panel) -> None:
        readout = _mapped(panel, panel.balance_readout)
        for slider in panel._bands:
            band = _mapped(panel, slider)
            self.assertFalse(readout.intersects(band))
            self.assertLessEqual(band.bottom(), readout.top())
            caption_top = band.bottom() - slider._px(30)
            self.assertLessEqual(caption_top + slider._px(26), readout.top())
        self.assertGreaterEqual(readout.top() - _mapped(panel, panel._bands[0]).bottom(), 2)
        self.assertLessEqual(readout.bottom(), _mapped(panel, panel.balance).top())
        self.assertLessEqual(_mapped(panel, panel.status).bottom(), panel.height())

    def _show_long_status(self, panel: Panel) -> None:
        panel.power.setChecked(True)
        panel._route.previous_sink = (
            "Example USB Audio Device Analog Stereo Output"
        )
        panel._route.note = ""
        panel._refresh_status()
        self._app.processEvents()

    def test_long_status_does_not_overlap_balance_and_55hz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            for dark in (True, False):
                if panel._dark != dark:
                    panel.theme.click()
                    self._app.processEvents()
                while panel.smaller.isEnabled():
                    panel.smaller.click()
                    self._app.processEvents()
                while True:
                    panel.status.setText("Off. The current sound path is unchanged.")
                    panel._refresh_status()
                    self._app.processEvents()
                    self._assert_no_band_balance_overlap(panel)
                    self._show_long_status(panel)
                    self.assertIn("Example USB Audio Device", panel.status.text())
                    self._assert_no_band_balance_overlap(panel)
                    self._assert_fits(panel)
                    wrapped = (
                        "On. Following Example USB Audio Device Analog Stereo "
                        "Output Extra Long Device Name That Must Wrap."
                    )
                    one_line = panel.font_px() + 8
                    panel.status.setText(wrapped)
                    panel._sync_wrapped_layout()
                    self._app.processEvents()
                    self.assertGreater(panel.status.heightForWidth(panel.status.width()), one_line)
                    self.assertGreater(panel.status.height(), one_line)
                    self.assertGreaterEqual(panel.height(), panel.minimumHeight())
                    self._assert_no_band_balance_overlap(panel)
                    if panel._scale >= 1.15:
                        self.assertGreaterEqual(panel.font_px(), 21)
                    if not panel.bigger.isEnabled():
                        break
                    panel.bigger.click()
                    self._app.processEvents()
            panel.power.setChecked(False)
            panel._refresh_status()

    def _button_fill(self, button) -> str:
        image = button.grab().toImage()
        sample = image.pixelColor(max(2, image.width() // 8), image.height() // 2)
        return f"#{sample.red():02x}{sample.green():02x}{sample.blue():02x}"

    def _assert_save_outline(self, panel: Panel) -> None:
        fill = self._button_fill(panel.save_button)
        colours = panel._colors()
        chip = colours["chip"]
        sample = panel.save_button.grab().toImage().pixelColor(
            max(2, panel.save_button.width() // 8),
            panel.save_button.height() // 2,
        )
        self.assertLess(abs(sample.red() - int(chip[1:3], 16)), 40)
        self.assertLess(abs(sample.green() - int(chip[3:5], 16)), 40)
        self.assertLess(abs(sample.blue() - int(chip[5:7], 16)), 40)
        self.assertNotEqual(fill, colours["accent"].lower())

    def test_save_button_colour_states_and_timer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            self.assertEqual(SAVE_FEEDBACK_MS, 7_000)
            self.assertEqual(panel._save_feedback_ms, 7_000)
            self.assertEqual(panel.save_button.property("saveState"), "clean")
            self._assert_save_outline(panel)
            panel.save_button.click()
            self._app.processEvents()
            self.assertFalse((Path(tmp) / USER_SETTINGS_FILENAME).exists())
            self.assertEqual(panel.save_button.property("saveState"), "clean")

            panel._bands[0].setValue(15)
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "dirty")
            dirty = panel.save_button.grab().toImage().pixelColor(
                max(2, panel.save_button.width() // 8),
                panel.save_button.height() // 2,
            )
            accent = panel._colors()["accent"]
            self.assertLess(abs(dirty.red() - int(accent[1:3], 16)), 40)
            self.assertLess(abs(dirty.green() - int(accent[3:5], 16)), 40)
            self.assertLess(abs(dirty.blue() - int(accent[5:7], 16)), 40)

            panel.save_button.click()
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "saved")
            self.assertTrue(panel._save_timer.isActive())
            self.assertEqual(panel._save_timer.interval(), 7_000)
            saved = panel.save_button.grab().toImage().pixelColor(
                max(2, panel.save_button.width() // 8),
                panel.save_button.height() // 2,
            )
            groove = panel._colors()["groove"]
            self.assertLess(abs(saved.red() - int(groove[1:3], 16)), 40)
            self.assertLess(abs(saved.green() - int(groove[3:5], 16)), 40)
            self.assertLess(abs(saved.blue() - int(groove[5:7], 16)), 40)

            panel._save_timer.timeout.emit()
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "clean")
            self.assertFalse(panel._save_timer.isActive())
            self._assert_save_outline(panel)

            panel._bands[1].setValue(10)
            panel.save_button.click()
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "saved")
            panel.balance.setValue(20)
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "dirty")
            self.assertFalse(panel._save_timer.isActive())

            panel.save_button.click()
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "saved")
            self._answer_reset(True)
            panel.reset_button.click()
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "clean")
            self.assertFalse(panel._save_timer.isActive())
            self._assert_save_outline(panel)

            panel.theme.click()
            self._app.processEvents()
            self.assertFalse(panel._dark)
            self._assert_save_outline(panel)
            panel._bands[0].setValue(12)
            self._app.processEvents()
            self.assertEqual(panel.save_button.property("saveState"), "dirty")

    def test_settings_help_popout_shows_the_guide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = self._open(Path(tmp))
            panel.settings_button.click()
            self._app.processEvents()
            settings = panel._settings
            self.assertIsNotNone(settings)
            self.assertEqual(settings.help_button.text(), "Help / Guide")
            self.assertEqual(settings.windowTitle(), "Settings")
            settings.help_button.click()
            self._app.processEvents()
            help_dialog = settings._help
            self.assertIsNotNone(help_dialog)
            self.assertTrue(help_dialog.isVisible())
            self.assertFalse(help_dialog.windowIcon().isNull())
            self.assertEqual(help_dialog.windowTitle(), "Help / Guide")
            self.assertEqual(help_dialog.close_button.text(), "Close")
            self.assertTrue(help_dialog.heading_rule.isVisible())
            self.assertGreaterEqual(help_dialog.width(), 400)
            self.assertGreaterEqual(help_dialog.height(), 380)
            self.assertGreater(help_dialog._body_layout.spacing(), 10)
            text = help_dialog.guide_text()
            self.assertIn(HELP_TITLE, text)
            for heading, body in HELP_SECTIONS:
                self.assertIn(heading, text)
                plain = body.replace("<b>", "").replace("</b>", "")
                self.assertIn(plain, text.replace("<b>", "").replace("</b>", ""))
            self.assertIn("Turning it on and off", text)
            self.assertIn("Saving your changes", text)
            self.assertIn("Closing vs Quitting", text)
            self.assertTrue(help_dialog.scroll.widgetResizable())
            before = (help_dialog.width(), help_dialog.height())
            panel.bigger.click()
            self._app.processEvents()
            self.assertEqual(help_dialog.font().pixelSize(), panel.font_px())
            self.assertGreater(help_dialog.width(), before[0])
            self.assertGreater(help_dialog.height(), before[1])
            panel._set_scale(1.0)
            self._app.processEvents()
            self.assertEqual(help_dialog.width(), 580)
            self.assertEqual(help_dialog.height(), 560)
            self.assertIn("QScrollBar::handle:vertical", help_dialog.styleSheet())
            panel.theme.click()
            self._app.processEvents()
            self.assertFalse(panel._dark)
            help_dialog.close_button.click()
            self._app.processEvents()
            self.assertFalse(help_dialog.isVisible())
            settings.close()


if __name__ == "__main__":
    unittest.main()
