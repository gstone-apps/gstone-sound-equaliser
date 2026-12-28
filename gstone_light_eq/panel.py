"""gStone Sound Equaliser panel: curve, band sliders, presets, and on/off."""

from __future__ import annotations

import ctypes
import json
import math
import subprocess
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from gstone_light_eq import APP_NAME
from gstone_light_eq.biquad import cascade_db
from gstone_light_eq.chain import eq_sections
from gstone_light_eq.engine import (
    EngineError,
    RouteState,
    apply_sliders,
    default_sink,
    follow_once,
    pactl_available,
    recover_if_stuck,
    switch_off,
    switch_on,
)
from gstone_light_eq.follow import should_take_sound_at_login
from gstone_light_eq.host import host_env
from gstone_light_eq.preset import (
    BUILTIN_NAMES,
    GAIN_BANDS,
    Preset,
    copy_preset,
    copy_presets,
    default_presets,
    load_user_presets,
    presets_match,
    remembered_preset_name,
    reset_user_presets,
    save_user_presets,
    user_data_dir,
    user_settings_path,
)
from gstone_light_eq.icons import apply_window_icon
from gstone_light_eq.settings import DEFAULT_ACCENT, SettingsWindow, accent_pair, nearest_accent


DARK = {
    "bg": "#12161c",
    "text": "#f3f5f7",
    "muted": "#b7c0ca",
    "accent": "#2ad4bf",
    "accent_text": "#04241f",
    "chip": "#222831",
    "chip_border": "#3a4350",
    "groove": "#2a313b",
    "power_off": "#3c4450",
    "power_border": "#8b95a3",
    "glow": "#c8fff6",
    "card": "#1a2028",
    "grid": "#313a46",
}
LIGHT = {
    "bg": "#f6f3ec",
    "text": "#1b1916",
    "muted": "#5e584e",
    "accent": "#0e8f78",
    "accent_text": "#f4fffc",
    "chip": "#fffdf8",
    "chip_border": "#d9d0c3",
    "groove": "#e3dacd",
    "power_off": "#d5d0c8",
    "power_border": "#8a847a",
    "glow": "#e7fff9",
    "card": "#fffdf8",
    "grid": "#e6dfd4",
}

PRESET_COLUMNS = 5
# 100% is the previous panel. The window opens on a smaller step.
# Below COMPACT_BELOW the curve and the hi-pass note are hidden.
# 150% is 1035 px tall, and with a title bar that is taller than a 1080 screen
# once the desktop panel is included. The top step is 140%.
SIZE_STEPS = (0.50, 0.60, 0.75, 0.85, 1.0, 1.15, 1.30, 1.40)
DEFAULT_SCALE = 0.85
COMPACT_BELOW = 0.75
BASE_FONT_PX = 18
SAVE_FEEDBACK_MS = 7_000


def scaled_px(scale: float, value: int) -> int:
    return max(1, round(value * scale))


def font_px(scale: float) -> int:
    """Body text. The smallest step stays at about 13 px."""
    return max(13, round(BASE_FONT_PX * scale))


def nearest_scale(value: object) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_SCALE
    return min(SIZE_STEPS, key=lambda step: abs(step - number))


def is_compact(scale: float) -> bool:
    """Small steps hide the curve so the panel can sit beside other windows."""
    return scale < COMPACT_BELOW


def balance_readout_text(balance: float) -> str:
    """Live balance line. Centre is UK spelling."""
    if balance == 0:
        return "Balance: Centre"
    if balance > 0:
        return f"Balance: R {balance * 100:.0f}%"
    return f"Balance: L {-balance * 100:.0f}%"


POWER_ON_LABEL = "EQ\nON"
POWER_OFF_LABEL = "EQ\nOFF"


def power_label(on: bool) -> str:
    """Two-line power label so EQ: ON / EQ: OFF fits inside the round button."""
    return POWER_ON_LABEL if on else POWER_OFF_LABEL


def power_accessible_name(on: bool) -> str:
    return "EQ: ON" if on else "EQ: OFF"


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("pad", ctypes.c_int),
        ("data", ctypes.c_long * 5),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xclient", _XClientMessageEvent),
        ("pad", ctypes.c_long * 24),
    ]


def keep_off_taskbar(window: QWidget) -> str:
    """Keep the panel off the taskbar when the session allows Alt+Tab to remain.

    On X11 this sets _NET_WM_STATE_SKIP_TASKBAR and leaves the window as a
    normal window, so Alt+Tab still lists it. Qt.Tool is not used.

    Native Wayland has no Qt setting that skips the taskbar and still lists
    the window in Alt+Tab. The panel stays a normal window so Alt+Tab works.
    """
    app = QGuiApplication.instance()
    platform = "" if app is None else app.platformName()
    if platform != "xcb":
        return "wayland-alt-tab" if platform == "wayland" else "unchanged"
    window_id = int(window.winId())
    if window_id == 0:
        return "unchanged"
    try:
        x11 = ctypes.CDLL("libX11.so.6")
    except OSError:
        return "unchanged"
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XChangeProperty.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
    ]
    x11.XSendEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_long,
        ctypes.POINTER(_XEvent),
    ]
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        return "unchanged"
    try:
        root = x11.XDefaultRootWindow(display)
        net_wm_state = x11.XInternAtom(display, b"_NET_WM_STATE", 0)
        skip_taskbar = x11.XInternAtom(display, b"_NET_WM_STATE_SKIP_TASKBAR", 0)
        atom_type = x11.XInternAtom(display, b"ATOM", 0)
        atoms = (ctypes.c_ulong * 1)(skip_taskbar)
        # XA_ATOM is 4. PropModeReplace is 0.
        x11.XChangeProperty(
            display,
            window_id,
            net_wm_state,
            atom_type,
            32,
            0,
            ctypes.cast(atoms, ctypes.c_void_p),
            1,
        )
        event = _XEvent()
        event.xclient.type = 33  # ClientMessage
        event.xclient.serial = 0
        event.xclient.send_event = 1
        event.xclient.display = display
        event.xclient.window = window_id
        event.xclient.message_type = net_wm_state
        event.xclient.format = 32
        event.xclient.data[0] = 1  # _NET_WM_STATE_ADD
        event.xclient.data[1] = skip_taskbar
        event.xclient.data[2] = 0
        event.xclient.data[3] = 1  # normal application
        event.xclient.data[4] = 0
        mask = (1 << 19) | (1 << 20)  # SubstructureNotify | SubstructureRedirect
        x11.XSendEvent(display, root, 0, mask, ctypes.byref(event))
        x11.XFlush(display)
    finally:
        x11.XCloseDisplay(display)
    return "x11-skip-taskbar"


def _stylesheet(colors: dict[str, str], scale: float) -> str:
    font = font_px(scale)
    power = scaled_px(scale, 96)
    power_font = max(13, round(22 * scale))
    return f"""
    QWidget {{
        background: {colors["bg"]};
        color: {colors["text"]};
        font-size: {font}px;
    }}
    QLabel {{ background: transparent; }}
    QMessageBox, QInputDialog, QFileDialog, QDialog {{ font-size: {font}px; }}
    QDialog, QScrollArea, QScrollArea > QWidget > QWidget {{
        background: {colors["bg"]};
        color: {colors["text"]};
    }}
    QScrollArea {{ border: none; }}
    QLineEdit {{ font-size: {font}px; min-height: {scaled_px(scale, 40)}px; }}
    QPushButton {{
        font-size: {font}px;
        min-height: {scaled_px(scale, 48)}px;
        padding: 0 {scaled_px(scale, 16)}px;
        border-radius: {scaled_px(scale, 16)}px;
        background: {colors["chip"]};
        color: {colors["text"]};
        border: {scaled_px(scale, 2)}px solid {colors["chip_border"]};
    }}
    QPushButton#chip {{
        padding: 0 {scaled_px(scale, 12)}px;
        min-height: {scaled_px(scale, 48)}px;
    }}
    QPushButton#chip:checked, QPushButton#settings:checked {{
        background: {colors["accent"]};
        color: {colors["accent_text"]};
        border: {scaled_px(scale, 2)}px solid {colors["accent"]};
        font-weight: 700;
    }}
    QPushButton#reset:disabled, QPushButton#smaller:disabled, QPushButton#bigger:disabled {{
        color: {colors["muted"]};
        background: {colors["groove"]};
        border: {scaled_px(scale, 2)}px solid {colors["chip_border"]};
    }}
    QPushButton#save[saveState="dirty"] {{
        background: {colors["accent"]};
        color: {colors["accent_text"]};
        border: {scaled_px(scale, 2)}px solid {colors["accent"]};
        font-weight: 700;
    }}
    QPushButton#save[saveState="saved"] {{
        color: {colors["muted"]};
        background: {colors["groove"]};
        border: {scaled_px(scale, 2)}px solid {colors["chip_border"]};
    }}
    QLabel#helpHeading {{
        font-weight: 700;
        color: {colors["text"]};
    }}
    QLabel#helpBullet {{
        color: {colors["text"]};
        padding: {scaled_px(scale, 2)}px 0 {scaled_px(scale, 4)}px 0;
    }}
    QFrame#helpRule {{
        color: {colors["chip_border"]};
        background: {colors["chip_border"]};
        border: none;
        max-height: 1px;
        margin: {scaled_px(scale, 4)}px 0 {scaled_px(scale, 6)}px 0;
    }}
    QScrollArea#helpScroll {{
        background: {colors["bg"]};
        border: none;
    }}
    QScrollBar:vertical {{
        background: {colors["groove"]};
        width: {scaled_px(scale, 12)}px;
        margin: {scaled_px(scale, 2)}px;
        border: none;
        border-radius: {scaled_px(scale, 6)}px;
    }}
    QScrollBar::handle:vertical {{
        background: {colors["chip_border"]};
        min-height: {scaled_px(scale, 28)}px;
        border-radius: {scaled_px(scale, 5)}px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {colors["accent"]};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
        width: 0px;
        background: none;
        border: none;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
    }}
    QPushButton#power {{
        padding: 0;
        min-width: {power}px;
        max-width: {power}px;
        min-height: {power}px;
        max-height: {power}px;
        border-radius: {power // 2}px;
        font-size: {power_font}px;
        font-weight: 700;
        background: {colors["power_off"]};
        color: {colors["text"]};
        border: {scaled_px(scale, 3)}px solid {colors["power_border"]};
    }}
    QPushButton#power:checked {{
        background: {colors["accent"]};
        color: {colors["accent_text"]};
        border: {scaled_px(scale, 5)}px solid {colors["glow"]};
    }}
    QSlider#balance::groove:horizontal {{
        height: {scaled_px(scale, 10)}px;
        background: {colors["groove"]};
        border-radius: {scaled_px(scale, 5)}px;
    }}
    QSlider#balance::handle:horizontal {{
        width: {scaled_px(scale, 26)}px;
        height: {scaled_px(scale, 26)}px;
        margin: -{scaled_px(scale, 8)}px 0;
        border-radius: {scaled_px(scale, 13)}px;
        background: {colors["accent"]};
    }}
    QCheckBox {{
        background: transparent;
        spacing: {scaled_px(scale, 8)}px;
    }}
    QLabel#settingsSupport, QLabel#settingsFeedback {{
        color: {colors["accent"]};
    }}
    """


class SinkWatch(QThread):
    """Blocked read of pactl events. Idle until a sink or server line arrives."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._proc: subprocess.Popen[str] | None = None

    def run(self) -> None:
        if not pactl_available():
            return
        try:
            self._proc = subprocess.Popen(
                ["pactl", "subscribe"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                env=host_env(),
            )
        except FileNotFoundError:
            return
        if self._proc.stdout is None:
            return
        for line in self._proc.stdout:
            if "sink" in line or "server" in line:
                self.changed.emit()

    def halt(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
        self.wait(1500)


class BandSlider(QWidget):
    """Vertical gain slider. The fill runs from 0 dB to the handle."""

    valueChanged = Signal(int)

    def __init__(self, caption: str, low: int = -120, high: int = 60) -> None:
        super().__init__()
        self._caption = caption
        self._low = low
        self._high = high
        self._value = 0
        self._drag = False
        self._accent = DARK["accent"]
        self._groove = DARK["groove"]
        self._text = DARK["text"]
        self._muted = DARK["muted"]
        self._scale = 1.0
        self._font_px = BASE_FONT_PX
        self._radius = 13
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(caption)
        self._apply_metrics()

    def _px(self, value: int) -> int:
        return scaled_px(self._scale, value)

    def set_scale(self, scale: float) -> None:
        self._scale = scale
        self._apply_metrics()
        self.update()

    def _apply_metrics(self) -> None:
        self._font_px = font_px(self._scale)
        self._radius = self._px(13)
        self.setMinimumSize(self._px(88), self._px(164))
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._px(96), self._px(164))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._px(88), self._px(164))

    def set_palette(self, colors: dict[str, str]) -> None:
        self._accent = colors["accent"]
        self._groove = colors["groove"]
        self._text = colors["text"]
        self._muted = colors["muted"]
        self.update()

    def value(self) -> int:
        return self._value

    def setValue(self, value: int, emit: bool = True) -> None:  # noqa: N802
        clipped = max(self._low, min(self._high, int(value)))
        if clipped == self._value:
            return
        self._value = clipped
        self.update()
        if emit:
            self.valueChanged.emit(clipped)

    def _track(self) -> tuple[int, int, int]:
        """Keep the handle clear of the dB value above and the frequency below."""
        radius = self._radius
        text_bottom = self._px(2) + self._px(26)
        gap = max(2, self._px(4))
        top = text_bottom + gap + radius
        label_top = self.height() - self._px(30)
        bottom = label_top - gap - radius
        return self.width() // 2, top, max(top + self._px(8), bottom)

    def _y_for(self, value: int) -> int:
        _center, top, bottom = self._track()
        span = bottom - top
        frac = (value - self._low) / (self._high - self._low)
        return int(bottom - frac * span)

    def _value_for_y(self, y: int) -> int:
        _center, top, bottom = self._track()
        frac = (bottom - y) / (bottom - top)
        frac = max(0.0, min(1.0, frac))
        return int(round(self._low + frac * (self._high - self._low)))

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center, top, bottom = self._track()
        handle_y = self._y_for(self._value)
        zero_y = self._y_for(0)
        font = QFont(self.font())
        font.setPixelSize(self._font_px)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(self._text))
        db = self._value / 10.0
        painter.drawText(
            0,
            self._px(2),
            self.width(),
            self._px(26),
            int(Qt.AlignmentFlag.AlignHCenter),
            f"{db:+.1f}",
        )
        painter.setPen(Qt.PenStyle.NoPen)
        half_groove = max(1, self._px(5))
        radius = self._radius
        painter.setBrush(QColor(self._groove))
        painter.drawRoundedRect(center - half_groove, top, half_groove * 2, bottom - top, half_groove, half_groove)
        fill_top = min(handle_y, zero_y)
        fill_height = abs(handle_y - zero_y)
        if fill_height > 0:
            painter.setBrush(QColor(self._accent))
            painter.drawRoundedRect(center - half_groove, fill_top, half_groove * 2, fill_height, half_groove, half_groove)
        painter.setBrush(QColor(self._accent))
        painter.drawEllipse(center - radius, handle_y - radius, radius * 2, radius * 2)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(self._text))
        painter.drawText(
            0,
            self.height() - self._px(30),
            self.width(),
            self._px(26),
            int(Qt.AlignmentFlag.AlignHCenter),
            self._caption,
        )
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = True
            self.setValue(self._value_for_y(int(event.position().y())))
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.setValue(self._value_for_y(int(event.position().y())))

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag = False

    def wheelEvent(self, event) -> None:  # noqa: N802
        steps = event.angleDelta().y() // 120
        if steps:
            self.setValue(self._value + steps * 5)
            event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Right):
            self.setValue(self._value + 1)
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Left):
            self.setValue(self._value - 1)
        elif key == Qt.Key.Key_PageUp:
            self.setValue(self._value + 10)
        elif key == Qt.Key.Key_PageDown:
            self.setValue(self._value - 10)
        else:
            super().keyPressEvent(event)


class BalanceSlider(QSlider):
    """Horizontal balance slider with a centre tick on the track."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._scale = 1.0
        self._tick = DARK["muted"]
        self.setObjectName("balance")

    def set_scale(self, scale: float) -> None:
        self._scale = scale
        self.update()

    def set_palette(self, colors: dict[str, str]) -> None:
        self._tick = colors["muted"]
        self.update()

    def centre_tick_rect(self) -> QRect:
        """Small vertical mark at the midpoint of the slider travel."""
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderGroove,
            self,
        )
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderHandle,
            self,
        )
        travel_left = groove.left() + handle.width() // 2
        travel_right = groove.right() - handle.width() // 2
        centre_x = (travel_left + travel_right) // 2
        tick_w = max(2, scaled_px(self._scale, 2))
        groove_h = max(groove.height(), scaled_px(self._scale, 10))
        tick_h = max(groove_h + scaled_px(self._scale, 6), scaled_px(self._scale, 16))
        top = groove.center().y() - tick_h // 2
        return QRect(centre_x - tick_w // 2, top, tick_w, tick_h)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.fillRect(self.centre_tick_rect(), QColor(self._tick))
        painter.end()


class CurveGraph(QWidget):
    """Equalizer response. Rebuilt only when the gains change."""

    def __init__(self) -> None:
        super().__init__()
        self._scale = 1.0
        self._font_px = BASE_FONT_PX
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._points: list[tuple[float, float]] = []
        self._colors = DARK
        self._apply_metrics()
        self.set_preset(Preset())

    def _px(self, value: int) -> int:
        return scaled_px(self._scale, value)

    def set_scale(self, scale: float) -> None:
        self._scale = scale
        self._apply_metrics()
        self.update()

    def _apply_metrics(self) -> None:
        self._font_px = font_px(self._scale)
        self.setMinimumHeight(self._px(104))
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._px(480), self._px(104))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._px(320), self._px(104))

    def set_palette(self, colors: dict[str, str]) -> None:
        self._colors = colors
        self.update()

    def set_preset(self, preset: Preset) -> None:
        sections = [section for _name, section in eq_sections(preset, 48000)]
        points: list[tuple[float, float]] = []
        steps = 128
        for index in range(steps):
            frac = index / (steps - 1)
            freq = 20.0 * ((20000.0 / 20.0) ** frac)
            points.append((freq, cascade_db(sections, freq, 48000)))
        self._points = points
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self._colors
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["card"]))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), self._px(12), self._px(12))
        left = self._px(54)
        right = self.width() - self._px(12)
        top = self._px(12)
        bottom = self.height() - self._px(34)
        if right <= left or bottom <= top or not self._points:
            painter.end()
            return
        plot_w = right - left
        plot_h = bottom - top
        low_db = -12.0
        high_db = 8.0

        def y_for(db: float) -> float:
            frac = (db - low_db) / (high_db - low_db)
            return top + (1.0 - frac) * plot_h

        def x_for(freq: float) -> float:
            frac = math.log(freq / 20.0) / math.log(20000.0 / 20.0)
            return left + frac * plot_w

        font = QFont(self.font())
        font.setPixelSize(self._font_px)
        painter.setFont(font)
        grid = QColor(colors["grid"])
        painter.setPen(QPen(grid, max(1, self._px(1))))
        for db, label in ((6.0, "+6"), (0.0, "0"), (-6.0, "-6")):
            y = y_for(db)
            painter.drawLine(int(left), int(y), int(right), int(y))
            painter.setPen(QColor(colors["muted"]))
            painter.drawText(
                self._px(4),
                int(y) - self._px(12),
                self._px(46),
                self._px(24),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                label,
            )
            painter.setPen(QPen(grid, max(1, self._px(1))))
        pen = QPen(QColor(colors["accent"]))
        pen.setWidth(max(2, self._px(3)))
        painter.setPen(pen)
        previous: tuple[float, float] | None = None
        for freq, db in self._points:
            point = (x_for(freq), y_for(max(low_db, min(high_db, db))))
            if previous is not None:
                painter.drawLine(int(previous[0]), int(previous[1]), int(point[0]), int(point[1]))
            previous = point
        painter.setPen(QColor(colors["muted"]))
        for freq, label in ((100.0, "100"), (1000.0, "1k"), (10000.0, "10k")):
            x = x_for(freq)
            painter.drawText(
                int(x) - self._px(28),
                self.height() - self._px(30),
                self._px(56),
                self._px(24),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                label,
            )
        painter.end()


class Panel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        apply_window_icon(self)
        try:
            self._route = recover_if_stuck()
        except (EngineError, OSError):
            self._route = RouteState()
        self._preset = Preset()
        self._selected_name = self._preset.name
        self._comp_threshold = self._preset.comp_threshold_db
        self._saved = default_presets()
        self._working = copy_presets(self._saved)
        self._busy = False
        self._closed = False
        self._ready = False
        self._opened = False
        self._pending_message = ""
        self._settings: SettingsWindow | None = None
        self._syncing_wrap = False
        self._save_feedback_ms = SAVE_FEEDBACK_MS
        self._save_state = "clean"
        self._dark, self._scale, self._accent = self._load_preferences()
        self._apply_timer = QTimer(self)
        self._apply_timer.setSingleShot(True)
        self._apply_timer.setInterval(300)
        self._apply_timer.timeout.connect(self._push_if_on)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._clear_save_feedback)
        self._follow_timer = QTimer(self)
        self._follow_timer.setSingleShot(True)
        self._follow_timer.setInterval(180)
        self._follow_timer.timeout.connect(self._on_route_event)
        self._watch = SinkWatch()
        self._watch.changed.connect(self._schedule_follow)
        self._chips = QButtonGroup(self)
        self._chips.setExclusive(True)
        self._build()
        self._apply_theme()
        self._restore_sound()
        self._apply_metrics()
        if self._route.active:
            self.power.setChecked(True)
            self._sync_power_label()
            self._start_watch()
        self._refresh_status()
        self._apply_minimum_size()
        self._update_size_buttons()
        self._ready = True

    def _px(self, value: int) -> int:
        return scaled_px(self._scale, value)

    def font_px(self) -> int:
        return font_px(self._scale)

    def _step_index(self) -> int:
        step = nearest_scale(self._scale)
        return SIZE_STEPS.index(step)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Open at the fitted size so a 768 px screen can show the whole panel."""
        return self.minimumSize()

    def showEvent(self, event) -> None:  # noqa: N802
        self._sync_status_height()
        self._apply_minimum_size()
        if not self._opened:
            self._opened = True
            self._fit_window()
        super().showEvent(event)
        keep_off_taskbar(self)
        self._reveal_pending_message()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._ready and not self._syncing_wrap:
            self._sync_wrapped_layout(grow_only=True)

    def _status_wrap_width(self) -> int:
        width = self.status.width() if getattr(self, "status", None) is not None else 0
        if width > 1:
            return width
        margins = 0
        layout = self.layout()
        if layout is not None:
            left, _top, right, _bottom = layout.getContentsMargins()
            margins = left + right
        return max(1, self.width() - margins)

    def _sync_status_height(self) -> None:
        """Give the status line the height its wrapped text needs."""
        if getattr(self, "status", None) is None:
            return
        width = self._status_wrap_width()
        # Clear a previous wrap height first, otherwise heightForWidth stays large
        # after a bigger text step and the same size step no longer matches.
        self.status.setMinimumHeight(0)
        needed = self.status.heightForWidth(width)
        if needed <= 0:
            needed = self.font_px() + 2
        needed = max(self.font_px() + 2, needed)
        self.status.setMinimumHeight(needed)
        self.status.updateGeometry()
        if getattr(self, "note", None) is not None and self.note.isVisible():
            note_width = self.note.width() if self.note.width() > 1 else width
            self.note.setMinimumHeight(0)
            note_needed = self.note.heightForWidth(note_width)
            if note_needed <= 0:
                note_needed = self.font_px() + 2
            note_needed = max(self.font_px() + 2, note_needed)
            self.note.setMinimumHeight(note_needed)
            self.note.updateGeometry()

    def _lock_row_heights(self) -> None:
        """Keep the slider row and Balance block from collapsing into each other."""
        if not getattr(self, "_bands", None):
            return
        band_min = max(slider.minimumHeight() for slider in self._bands)
        if getattr(self, "_slider_host", None) is not None:
            self._slider_host.setMinimumHeight(band_min)
        self.balance_readout.setMinimumHeight(0)
        readout = max(self.font_px() + 4, self.balance_readout.sizeHint().height())
        self.balance_readout.setMinimumHeight(readout)
        gap = self._px(8)
        balance_min = readout + max(self.balance.minimumHeight(), self._px(36)) + gap
        if getattr(self, "_balance_host", None) is not None:
            host_layout = self._balance_host.layout()
            if host_layout is not None:
                host_layout.setContentsMargins(0, gap, 0, 0)
                host_layout.setSpacing(max(2, self._px(2)))
            self._balance_host.setMinimumHeight(balance_min)

    def _apply_minimum_size(self) -> None:
        """Lock the window to the real row heights so later rows cannot cover earlier ones."""
        layout = self.layout()
        if layout is None:
            return
        self.ensurePolished()
        self._sync_status_height()
        self._lock_row_heights()
        for slider in getattr(self, "_bands", ()):
            slider.updateGeometry()
        if getattr(self, "graph", None) is not None:
            self.graph.updateGeometry()
        layout.invalidate()
        layout.activate()
        hint = layout.minimumSize()
        self.setMinimumSize(max(self._px(760), hint.width()), hint.height())

    def _window_is_fitted(self) -> bool:
        return self.height() <= self.minimumHeight() + 2 and self.width() <= self.minimumWidth() + 2

    def _sync_wrapped_layout(self, *, grow_only: bool = False) -> None:
        """Grow the window when the status line wraps so rows cannot squash together."""
        if self._syncing_wrap or getattr(self, "status", None) is None:
            return
        self._syncing_wrap = True
        try:
            fitted = self._window_is_fitted()
            self._apply_minimum_size()
            if not self.isVisible():
                return
            too_small = self.height() < self.minimumHeight() or self.width() < self.minimumWidth()
            if too_small or (fitted and not grow_only):
                width = self.minimumWidth() if fitted and not grow_only else max(self.width(), self.minimumWidth())
                height = self.minimumHeight() if fitted and not grow_only else max(self.height(), self.minimumHeight())
                self.resize(width, height)
        finally:
            self._syncing_wrap = False

    def _fit_window(self) -> None:
        """Set the window to this step's own size. The same step always lands here."""
        for _ in range(3):
            self._sync_status_height()
            self._apply_minimum_size()
            fitted = self.minimumSize()
            if self.size() == fitted:
                return
            self.resize(fitted)

    def _colors(self) -> dict[str, str]:
        colors = dict(DARK if self._dark else LIGHT)
        pair = accent_pair(self._accent, self._dark)
        colors["accent"] = pair["accent"]
        colors["accent_text"] = pair["accent_text"]
        return colors

    def _ui_path(self) -> Path:
        return user_data_dir() / "ui.json"

    def _read_ui(self) -> dict:
        path = self._ui_path()
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _load_preferences(self) -> tuple[bool, float, str]:
        data = self._read_ui()
        dark = bool(data.get("dark", True))
        scale = nearest_scale(data.get("scale", DEFAULT_SCALE))
        accent = nearest_accent(data.get("accent", DEFAULT_ACCENT))
        return dark, scale, accent

    def _write_ui(self) -> None:
        """Save theme, size, accent and the last preset name. Slider values live in eq-user-settings.json."""
        data = self._read_ui()
        data["dark"] = self._dark
        data["scale"] = self._scale
        data["accent"] = self._accent
        data["preset"] = self._selected_name or "Warm Bass"
        data.pop("gains_db", None)
        data.pop("balance", None)
        data.pop("comp_threshold_db", None)
        folder = user_data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        self._ui_path().write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def _save_theme(self) -> None:
        self._write_ui()

    def _apply_theme(self) -> None:
        colors = self._colors()
        app = QApplication.instance()
        sheet = _stylesheet(colors, self._scale)
        if app is not None:
            app.setStyleSheet(sheet)
        self.setStyleSheet(sheet)
        for slider in self._bands:
            slider.set_scale(self._scale)
            slider.set_palette(colors)
        self.balance.set_scale(self._scale)
        self.balance.set_palette(colors)
        self.graph.set_scale(self._scale)
        self.graph.set_palette(colors)
        if self._settings is not None:
            self._settings.refresh()
        self._apply_save_look()

    def _row_height(self) -> int:
        """Keep buttons tall enough for the 13 px text floor."""
        return max(self._px(48), self.font_px() + 16)

    def _apply_metrics(self) -> None:
        """Resize every row with the current step. Dragging the edge does not change the step."""
        compact = is_compact(self._scale)
        self.graph.setVisible(not compact)
        self.note.setVisible(not compact)
        root = self.layout()
        if root is not None:
            root.setContentsMargins(self._px(16), self._px(6), self._px(16), self._px(6))
            root.setSpacing(self._px(5))
        self._top.setSpacing(self._px(8))
        self._controls.setSpacing(self._px(8))
        self._slider_row.setSpacing(self._px(8))
        self._chip_grid.setSpacing(self._px(8))
        for index in range(self._chip_grid.count()):
            holder = self._chip_grid.itemAt(index).widget()
            if holder is not None and holder.layout() is not None:
                holder.layout().setSpacing(self._px(8))
        chip_height = self._row_height()
        for button in self._chips.buttons():
            button.setMinimumHeight(chip_height)
            button.updateGeometry()
        button_side = max(self._px(52), self.font_px() + 22)
        self.smaller.setFixedSize(button_side, button_side)
        self.bigger.setFixedSize(button_side, button_side)
        self.theme.ensurePolished()
        theme_width = max(
            self._px(170),
            self.theme.fontMetrics().horizontalAdvance("Light/Dark") + self._px(28),
        )
        self.theme.setFixedWidth(theme_width)
        self.settings_button.setMinimumHeight(self._row_height())
        self.settings_button.ensurePolished()
        settings_width = max(
            self._px(120),
            self.settings_button.fontMetrics().horizontalAdvance("Settings") + self._px(28),
        )
        self.settings_button.setFixedWidth(settings_width)
        self.balance.setMinimumHeight(max(self._px(36), self.font_px() + 10))
        self.balance_left.setMinimumWidth(self.balance_left.fontMetrics().horizontalAdvance("L") + self._px(8))
        self.balance_right.setMinimumWidth(self.balance_right.fontMetrics().horizontalAdvance("R") + self._px(8))
        self._lock_row_heights()
        self._sync_status_height()
        self._top_left.setMinimumWidth(0)
        self._top_right.setMinimumWidth(0)
        self._top_left.ensurePolished()
        self._top_right.ensurePolished()
        side = max(self._top_left.sizeHint().width(), self._top_right.sizeHint().width(), 1)
        self._top_left.setMinimumWidth(side)
        self._top_right.setMinimumWidth(side)
        self._apply_minimum_size()
        self._update_size_buttons()

    def _update_size_buttons(self) -> None:
        index = self._step_index()
        self.smaller.setEnabled(index > 0)
        self.bigger.setEnabled(index < len(SIZE_STEPS) - 1)

    def _set_scale(self, scale: float, *, save: bool = True) -> None:
        self._scale = nearest_scale(scale)
        self._apply_theme()
        self._apply_metrics()
        self._fit_window()
        if save and self._ready:
            self._write_ui()

    def _make_smaller(self) -> None:
        index = self._step_index()
        if index <= 0:
            return
        self._set_scale(SIZE_STEPS[index - 1])

    def _make_bigger(self) -> None:
        index = self._step_index()
        if index >= len(SIZE_STEPS) - 1:
            return
        self._set_scale(SIZE_STEPS[index + 1])

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 6, 16, 6)
        root.setSpacing(5)

        self._top = QHBoxLayout()
        self.settings_button = QPushButton("Settings")
        self.settings_button.setObjectName("settings")
        self.settings_button.setToolTip("Settings")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.clicked.connect(self._open_settings)
        self.power = QPushButton(POWER_OFF_LABEL)
        self.power.setObjectName("power")
        self.power.setCheckable(True)
        self.power.setAccessibleName(power_accessible_name(False))
        self.power.setToolTip(power_accessible_name(False))
        self.power.toggled.connect(lambda _checked=False: self._sync_power_label())
        self.power.clicked.connect(self._toggle)
        self.smaller = QPushButton("A\u2212")
        self.smaller.setObjectName("smaller")
        self.smaller.setToolTip("Make smaller")
        self.smaller.setAccessibleName("Make smaller")
        self.smaller.clicked.connect(self._make_smaller)
        self.bigger = QPushButton("A+")
        self.bigger.setObjectName("bigger")
        self.bigger.setToolTip("Make bigger")
        self.bigger.setAccessibleName("Make bigger")
        self.bigger.clicked.connect(self._make_bigger)
        self.theme = QPushButton("Light/Dark")
        self.theme.setObjectName("theme")
        self.theme.setCheckable(True)
        self.theme.setFixedWidth(170)
        self.theme.setChecked(not self._dark)
        self.theme.toggled.connect(self._theme_toggled)
        self._controls = QHBoxLayout()
        self._controls.setContentsMargins(0, 0, 0, 0)
        self._controls.setSpacing(8)
        self._controls.addWidget(self.smaller)
        self._controls.addWidget(self.bigger)
        self._controls.addWidget(self.theme)
        self._top_left = QWidget()
        left_row = QHBoxLayout(self._top_left)
        left_row.setContentsMargins(0, 0, 0, 0)
        left_row.setSpacing(0)
        left_row.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        left_row.addStretch(1)
        self._top_right = QWidget()
        right_row = QHBoxLayout(self._top_right)
        right_row.setContentsMargins(0, 0, 0, 0)
        right_row.setSpacing(0)
        right_row.addStretch(1)
        right_row.addLayout(self._controls)
        self._top_left.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._top_right.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._top.addWidget(self._top_left, 1)
        self._top.addWidget(self.power, 0, Qt.AlignmentFlag.AlignCenter)
        self._top.addWidget(self._top_right, 1)
        root.addLayout(self._top)

        self.graph = CurveGraph()
        root.addWidget(self.graph, stretch=1)
        self.note = QLabel("30 Hz hi-pass stays on. Headroom is -6 dB.")
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        root.addWidget(self.note)

        self._slider_host = QWidget()
        self._slider_host.setObjectName("sliderHost")
        self._slider_host.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding)
        slider_holder = QVBoxLayout(self._slider_host)
        slider_holder.setContentsMargins(0, 0, 0, 0)
        slider_holder.setSpacing(0)
        self._slider_row = QHBoxLayout()
        self._slider_row.setSpacing(8)
        self._bands: list[BandSlider] = []
        for _freq, label in GAIN_BANDS:
            slider = BandSlider(label)
            slider.valueChanged.connect(self._on_slider)
            self._bands.append(slider)
            self._slider_row.addWidget(slider)
        slider_holder.addLayout(self._slider_row)
        root.addWidget(self._slider_host, stretch=2)

        self._balance_host = QWidget()
        self._balance_host.setObjectName("balanceHost")
        self._balance_host.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        balance_block = QVBoxLayout(self._balance_host)
        balance_block.setContentsMargins(0, 8, 0, 0)
        balance_block.setSpacing(2)
        self.balance_readout = QLabel("Balance: Centre")
        self.balance_readout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.balance_readout.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        balance_block.addWidget(self.balance_readout)
        balance_row = QHBoxLayout()
        self.balance_left = QLabel("L")
        self.balance_left.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.balance = BalanceSlider()
        self.balance.setRange(-100, 100)
        self.balance.setValue(0)
        self.balance.setSingleStep(1)
        self.balance.setPageStep(10)
        self.balance.setMinimumHeight(36)
        self.balance.valueChanged.connect(self._on_slider)
        self.balance_right = QLabel("R")
        self.balance_right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        balance_row.addWidget(self.balance_left)
        balance_row.addWidget(self.balance, stretch=1)
        balance_row.addWidget(self.balance_right)
        balance_block.addLayout(balance_row)
        root.addWidget(self._balance_host)

        self._chip_host = QWidget()
        self._chip_host.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._chip_grid = QVBoxLayout(self._chip_host)
        self._chip_grid.setContentsMargins(0, 0, 0, 0)
        self._chip_grid.setSpacing(8)
        root.addWidget(self._chip_host)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("save")
        self.save_button.setProperty("saveState", "clean")
        self.save_button.setToolTip("Save all preset settings")
        self.save_button.setAccessibleName("Save")
        self.save_button.clicked.connect(self._save)
        self.reset_button = QPushButton("Reset")
        self.reset_button.setObjectName("reset")
        self.reset_button.setToolTip("Reset all presets to their default settings")
        self.reset_button.setAccessibleName("Reset")
        self.reset_button.clicked.connect(self._reset)
        self.quit_button = QPushButton("Quit")
        self.quit_button.setObjectName("quit")
        self.quit_button.setToolTip("Switch gStone Sound Equaliser off and quit")
        self.quit_button.setAccessibleName("Quit")
        self.quit_button.clicked.connect(self._quit)
        for button in (self.save_button, self.reset_button, self.quit_button):
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        actions.addWidget(self.save_button)
        actions.addWidget(self.reset_button)
        actions.addWidget(self.quit_button)
        root.addLayout(actions)
        self._update_action_buttons()

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        root.addWidget(self.status)

    def _theme_toggled(self, light: bool) -> None:
        self._dark = not light
        self._apply_theme()
        self._save_theme()

    def apply_settings_look(self, window: QWidget) -> None:
        colors = self._colors()
        sheet = _stylesheet(colors, self._scale)
        window.setStyleSheet(sheet)
        if window is self._settings:
            window.setWindowTitle("Settings")
        apply_window_icon(window)
        font = window.font()
        font.setPixelSize(self.font_px())
        window.setFont(font)
        window.adjustSize()

    def set_accent(self, name: str) -> None:
        self._accent = nearest_accent(name)
        self._apply_theme()
        if self._ready:
            self._write_ui()

    def _open_settings(self) -> None:
        if self._settings is None:
            self._settings = SettingsWindow(self)
        self.apply_settings_look(self._settings)
        self._settings.refresh()
        self._settings.show()
        self._settings.raise_()
        self._settings.activateWindow()

    def toggle_from_tray(self) -> None:
        """Use the same On/Off path as the power button."""
        if self._busy or self._closed:
            return
        self.power.setChecked(not self.power.isChecked())
        self._toggle()

    def quit_from_tray(self) -> None:
        self._quit()

    def _clear_chips(self) -> None:
        while self._chip_grid.count():
            item = self._chip_grid.takeAt(0)
            widget = item.widget()
            if widget is None:
                continue
            for button in widget.findChildren(QPushButton):
                self._chips.removeButton(button)
            widget.setParent(None)
            widget.deleteLater()

    def _rebuild_chips(self, select: str | None = None) -> None:
        self._clear_chips()
        row: QHBoxLayout | None = None
        column = 0
        for name in BUILTIN_NAMES:
            if column == 0:
                row = QHBoxLayout()
                row.setSpacing(self._px(8))
                holder = QWidget()
                holder.setLayout(row)
                row.setContentsMargins(0, 0, 0, 0)
                self._chip_grid.addWidget(holder)
            if row is None:
                continue
            button = QPushButton(name)
            button.setObjectName("chip")
            button.setCheckable(True)
            button.setMinimumHeight(self._row_height())
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            button.setChecked(name == select)
            self._chips.addButton(button)
            button.clicked.connect(lambda _checked=False, preset_name=name: self._choose_preset(preset_name))
            row.addWidget(button)
            column += 1
            if column == PRESET_COLUMNS:
                column = 0
        if row is not None and column != 0:
            row.addStretch(1)
        self._apply_minimum_size()

    def _check_chip(self, name: str) -> None:
        matched = False
        for button in self._chips.buttons():
            match = button.text() == name
            button.setChecked(match)
            matched = matched or match
        if matched:
            return
        self._chips.setExclusive(False)
        for button in self._chips.buttons():
            button.setChecked(False)
        self._chips.setExclusive(True)

    def _settings_folder(self) -> Path:
        return user_data_dir()

    def _restore_sound(self) -> None:
        """Open on the last preset. Slider values come from the saved file or the built-in defaults."""
        loaded = load_user_presets(self._settings_folder())
        self._saved = copy_presets(loaded)
        self._working = copy_presets(loaded)
        data = self._read_ui()
        name = data.get("preset")
        if isinstance(name, str) and name.strip():
            name = remembered_preset_name(name)
        else:
            name = "Warm Bass"
        if name not in self._working:
            name = "Warm Bass"
        self._rebuild_chips(name)
        self._apply_preset(copy_preset(self._working[name]))
        self._update_action_buttons()

    def _choose_preset(self, name: str) -> None:
        self._remember_working()
        preset = self._working.get(name)
        if preset is None:
            return
        self._apply_preset(copy_preset(preset))
        self._update_action_buttons()

    def _remember_working(self) -> None:
        preset = self._read_preset()
        if preset.name in self._working:
            self._working[preset.name] = preset

    def _has_unsaved_changes(self) -> bool:
        return not presets_match(self._working, self._saved)

    def _user_settings_exist(self) -> bool:
        return user_settings_path(self._settings_folder()).is_file()

    def _save_look(self) -> str:
        if self._has_unsaved_changes():
            return "dirty"
        if getattr(self, "_save_timer", None) is not None and self._save_timer.isActive():
            return "saved"
        return "clean"

    def _apply_save_look(self) -> None:
        if getattr(self, "save_button", None) is None:
            return
        state = self._save_look()
        self._save_state = state
        self.save_button.setEnabled(True)
        self.save_button.setProperty("saveState", state)
        style = self.save_button.style()
        if style is not None:
            style.unpolish(self.save_button)
            style.polish(self.save_button)
        self.save_button.update()

    def _clear_save_feedback(self) -> None:
        self._save_timer.stop()
        self._apply_save_look()

    def _update_action_buttons(self) -> None:
        dirty = self._has_unsaved_changes()
        if dirty and getattr(self, "_save_timer", None) is not None and self._save_timer.isActive():
            self._save_timer.stop()
        self._apply_save_look()
        if getattr(self, "reset_button", None) is not None:
            self.reset_button.setEnabled(self._user_settings_exist() or dirty)

    def _apply_preset(self, preset: Preset) -> None:
        self._preset = preset
        self._selected_name = preset.name
        self._comp_threshold = preset.comp_threshold_db
        for slider, gain in zip(self._bands, preset.gains_db):
            slider.setValue(round(gain * 10), emit=False)
        self.balance.blockSignals(True)
        self.balance.setValue(round(max(-1.0, min(1.0, preset.balance)) * 100))
        self.balance.blockSignals(False)
        self._check_chip(preset.name)
        self._show_values()
        self._remember_working()
        self._push_if_on()
        self._update_action_buttons()
        if self._ready:
            self._write_ui()

    def _read_preset(self) -> Preset:
        gains = tuple(slider.value() / 10.0 for slider in self._bands)
        return Preset(
            name=self._selected_name or "Warm Bass",
            gains_db=gains,  # type: ignore[arg-type]
            balance=self.balance.value() / 100.0,
            comp_threshold_db=self._comp_threshold,
        )

    def _on_slider(self) -> None:
        self._show_values()
        self._remember_working()
        self._update_action_buttons()
        self._apply_timer.start()
        if self._ready:
            self._write_ui()

    def _show_values(self) -> None:
        preset = self._read_preset()
        self._preset = preset
        self.balance_readout.setText(balance_readout_text(preset.balance))
        self.graph.set_preset(preset)

    def _push_if_on(self) -> None:
        if not self._ready or not self.power.isChecked() or self._busy or self._closed:
            return
        try:
            apply_sliders(self._read_preset())
        except EngineError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))

    def _start_watch(self) -> None:
        if not pactl_available():
            return
        if not self._watch.isRunning():
            self._watch.start()

    def _stop_watch(self) -> None:
        self._follow_timer.stop()
        if self._watch.isRunning():
            self._watch.halt()

    def _schedule_follow(self) -> None:
        if self.power.isChecked() and not self._busy and not self._closed:
            self._follow_timer.start()

    def _on_route_event(self) -> None:
        if not self.power.isChecked() or self._busy or self._closed:
            return
        self._busy = True
        try:
            self._route = follow_once()
        except EngineError as exc:
            self.status.setText(str(exc))
            self._sync_wrapped_layout()
            return
        finally:
            self._busy = False
        self._refresh_status()

    def raise_panel(self) -> None:
        self.showNormal()
        keep_off_taskbar(self)
        self.raise_()
        self.activateWindow()

    def start_quietly(self) -> None:
        """Login start. The window stays hidden. Sound comes on unless Easy Effects has it."""
        if self._route.active:
            self._start_watch()
            return
        try:
            current = default_sink()
        except Exception:
            current = ""
        if not should_take_sound_at_login(current):
            return
        self._busy = True
        try:
            self._route = switch_on(self._read_preset())
        except EngineError as exc:
            self._pending_message = str(exc)
            if self.isVisible():
                self._reveal_pending_message()
            return
        finally:
            self._busy = False
        self.power.setChecked(True)
        self._sync_power_label()
        self._start_watch()
        self._refresh_status()

    def _reveal_pending_message(self) -> None:
        message = self._pending_message
        if not message:
            return
        self._pending_message = ""
        QMessageBox.warning(self, APP_NAME, message)

    def shutdown(self) -> None:
        """Switch the equaliser off once. Quit, Ctrl+C and logout call this. Closing the panel does not."""
        if self._closed:
            return
        self._closed = True
        if self._settings is not None:
            self._settings.close()
        self._apply_timer.stop()
        self._save_timer.stop()
        self._stop_watch()
        if self.power.isChecked():
            self.power.setChecked(False)
            self._sync_power_label()
            try:
                self._route = switch_off()
            except EngineError:
                pass

    def _quit(self) -> None:
        """Switch the sound back and leave. Closing the window does not do this."""
        self.shutdown()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.hide()
        event.ignore()

    def _sync_power_label(self) -> None:
        on = self.power.isChecked()
        self.power.setText(power_label(on))
        name = power_accessible_name(on)
        self.power.setAccessibleName(name)
        self.power.setToolTip(name)

    def _toggle(self) -> None:
        self._busy = True
        self.power.setEnabled(False)
        try:
            if self.power.isChecked():
                self._sync_power_label()
                try:
                    self._route = switch_on(self._read_preset())
                except EngineError as exc:
                    self.power.setChecked(False)
                    self._sync_power_label()
                    QMessageBox.warning(self, APP_NAME, str(exc))
                else:
                    self._start_watch()
            else:
                self._sync_power_label()
                self._stop_watch()
                try:
                    self._route = switch_off()
                except EngineError as exc:
                    QMessageBox.warning(self, APP_NAME, str(exc))
        finally:
            self._busy = False
            self.power.setEnabled(True)
            self._refresh_status()

    def _refresh_status(self) -> None:
        on = self.power.isChecked()
        if on:
            if self._route.note:
                self.status.setText(self._route.note)
            elif self._route.previous_sink:
                self.status.setText(f"On. Following {self._route.previous_sink}.")
            else:
                self.status.setText("On. Sound goes through gStone Sound Equaliser.")
        else:
            self.status.setText("Off. The current sound path is unchanged.")
        self._sync_wrapped_layout()

    def _save(self) -> None:
        self._remember_working()
        if not self._has_unsaved_changes():
            return
        try:
            save_user_presets(self._working, self._settings_folder())
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"Could not save the preset settings.\n{exc}")
            return
        self._saved = copy_presets(self._working)
        self._save_timer.start(self._save_feedback_ms)
        self._update_action_buttons()

    def _reset(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText(
            "Reset all presets to their default settings?\n\n"
            "This will delete your saved eq-user-settings.json file."
        )
        box.setIcon(QMessageBox.Icon.Question)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        confirm = box.addButton("Reset", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is not confirm:
            return
        defaults = reset_user_presets(self._settings_folder())
        self._save_timer.stop()
        self._saved = copy_presets(defaults)
        self._working = copy_presets(defaults)
        name = self._selected_name if self._selected_name in self._working else "Warm Bass"
        self._apply_preset(copy_preset(self._working[name]))
        self._update_action_buttons()
