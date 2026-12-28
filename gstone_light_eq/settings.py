"""Settings window: about, support, login start and accent colour."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gstone_light_eq import APP_NAME, __version__
from gstone_light_eq.host import appimage_path, running_from_appimage
from gstone_light_eq.icons import apply_window_icon, desktop_icon_value, install_user_icons
from gstone_light_eq.preset import APP_DIR

SUPPORT_URL = "https://ko-fi.com/fletchgstoneapps"
FEEDBACK_EMAIL = "gstoneapps@protonmail.com"
FEEDBACK_MAILTO = f"mailto:{FEEDBACK_EMAIL}"
COFFEE_LABEL = "Buy me a coffee"
LICENCE_LINE = "Licence: GPL-3.0-or-later"
CREDIT_LINE = "Wayne Fletcher (gStone)"
SETTINGS_TITLE = "Settings"
# Wide enough for the KDE title "Settings — gStone Sound Equaliser" at the default size step.
SETTINGS_MIN_WIDTH = 400
SETTINGS_BASE_SCALE = 0.85
HELP_WINDOW_TITLE = "Help / Guide"
HELP_WIDTH = 580
HELP_HEIGHT = 560
ABOUT_LINE = "A light equaliser for Linux that follows the headphones or speakers in use."
AUTOSTART_NAME = "gstone-light-eq.desktop"
DEFAULT_ACCENT = "teal"
HELP_TITLE = "Using gStone Sound Equaliser"
HELP_SECTIONS: tuple[tuple[str, str], ...] = (
    (
        "Turning it on and off",
        "Click the big round <b>EQ: ON / EQ: OFF</b> button at the top (or right-click the icon in your system tray). When it is <b>EQ: OFF</b>, your normal sound is completely untouched.",
    ),
    (
        "Presets",
        "Pick any of the nine preset buttons to change the sound straight away. Use the five sliders to fine-tune bass, mid, and treble, and the <b>Balance</b> slider to shift sound left or right.",
    ),
    (
        "Saving your changes",
        "If you tweak any preset (or several of them), click <b>Save</b>. This saves all nine presets and their balance settings so they load automatically next time you open the app.",
    ),
    (
        "Resetting to defaults",
        "Click <b>Reset</b> to put all nine presets back to their original settings with Balance centred. It will ask you to confirm first so you cannot wipe your setup by accident.",
    ),
    (
        "Settings",
        "Use <b>Settings</b> to turn <b>Auto Start</b> on or off, pick a subtle highlight colour, check the licence, or get in touch for support and feedback. Use <b>A− / A+</b> and <b>Light/Dark</b> on the main panel to adjust text size and theme.",
    ),
    (
        "Closing vs Quitting",
        "Clicking the <b>X</b> hides the window to the right-hand system tray while keeping your sound settings active. Clicking <b>Quit</b> switches the equaliser off, returns your sound to normal, and closes the app completely.",
    ),
)

# Each accent is muted, with a dark-theme and a light-theme pair that stays readable.
ACCENTS: dict[str, dict[str, dict[str, str]]] = {
    "teal": {
        "label": "Teal",
        "dark": {"accent": "#2ad4bf", "accent_text": "#04241f"},
        "light": {"accent": "#0e8f78", "accent_text": "#f4fffc"},
    },
    "blue": {
        "label": "Blue",
        "dark": {"accent": "#7eafd6", "accent_text": "#0b1c2b"},
        "light": {"accent": "#2f6494", "accent_text": "#f4f8fc"},
    },
    "red": {
        "label": "Red",
        "dark": {"accent": "#d49292", "accent_text": "#2b1010"},
        "light": {"accent": "#9a4545", "accent_text": "#fff6f6"},
    },
    "orange": {
        "label": "Orange",
        "dark": {"accent": "#d4a574", "accent_text": "#2b1808"},
        "light": {"accent": "#9a5a22", "accent_text": "#fff8f1"},
    },
    "yellow": {
        "label": "Yellow",
        "dark": {"accent": "#cfc07a", "accent_text": "#24200a"},
        "light": {"accent": "#7a6a1e", "accent_text": "#fffdf2"},
    },
    "purple": {
        "label": "Purple",
        "dark": {"accent": "#b59ad0", "accent_text": "#1c1228"},
        "light": {"accent": "#6a4d8c", "accent_text": "#faf6ff"},
    },
}
ACCENT_ORDER: tuple[str, ...] = ("teal", "blue", "red", "orange", "yellow", "purple")


def nearest_accent(value: object) -> str:
    if isinstance(value, str) and value.strip().casefold() in ACCENTS:
        return value.strip().casefold()
    return DEFAULT_ACCENT


def accent_pair(name: str, dark: bool) -> dict[str, str]:
    chosen = ACCENTS[nearest_accent(name)]
    return chosen["dark" if dark else "light"]


def autostart_path() -> Path:
    return Path.home() / ".config" / "autostart" / AUTOSTART_NAME


def autostart_enabled() -> bool:
    return autostart_path().is_file()


def project_folder() -> Path:
    """Keep the Path already used by the launcher or autostart entry."""
    for candidate in (
        autostart_path(),
        Path.home() / ".local" / "share" / "applications" / "gstone-light-eq.desktop",
    ):
        if not candidate.is_file():
            continue
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith("Path="):
                folder = Path(line.split("=", 1)[1].strip())
                if folder.is_dir():
                    return folder
    return APP_DIR


def _desktop_quote(path: str) -> str:
    escaped = path.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def autostart_exec_line() -> str:
    """Login start command. AppImage uses the saved AppImage path, never the mount."""
    if running_from_appimage():
        image = appimage_path()
        if image:
            return f"Exec={_desktop_quote(image)} --background"
    return "Exec=/usr/bin/python3 -m gstone_light_eq --background"


def autostart_text(project: Path | None = None) -> str:
    folder = project if project is not None else project_folder()
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        f"Name={APP_NAME}",
        f"Comment=Start {APP_NAME} at login",
        autostart_exec_line(),
    ]
    if not running_from_appimage():
        lines.append(f"Path={folder}")
    lines += [
        "Terminal=false",
        f"Icon={desktop_icon_value()}",
        "StartupNotify=false",
        "X-GNOME-Autostart-enabled=true",
        "",
    ]
    return "\n".join(lines)


def set_autostart(enabled: bool, project: Path | None = None) -> None:
    path = autostart_path()
    if enabled:
        if running_from_appimage():
            install_user_icons()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(autostart_text(project), encoding="utf-8")
        return
    path.unlink(missing_ok=True)


def settings_minimum_width(scale: float, default_scale: float = SETTINGS_BASE_SCALE) -> int:
    """Settings width that stays wide enough for the title bar and scales with A− / A+."""
    try:
        factor = float(scale) / float(default_scale)
    except (TypeError, ValueError, ZeroDivisionError):
        factor = 1.0
    return max(240, round(SETTINGS_MIN_WIDTH * factor))


def help_guide_text() -> str:
    """Plain-English guide shown in the Settings Help pop-out."""
    lines = [HELP_TITLE]
    for heading, body in HELP_SECTIONS:
        plain = body.replace("<b>", "").replace("</b>", "")
        lines.append(f"{heading}: {plain}")
    return "\n".join(lines)


class HelpDialog(QDialog):
    """Scrollable Help pop-out that follows the panel theme, accent and text size."""

    def __init__(self, settings: QWidget) -> None:
        super().__init__(settings)
        self._settings = settings
        self.setWindowTitle(HELP_WINDOW_TITLE)
        self.setObjectName("helpDialog")
        self.setModal(False)
        apply_window_icon(self)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("helpScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("helpBody")
        self._body_layout = QVBoxLayout(body)
        self._body_layout.setContentsMargins(8, 4, 12, 8)
        self._body_layout.setSpacing(16)

        self.heading = QLabel(HELP_TITLE)
        self.heading.setObjectName("helpHeading")
        self.heading.setWordWrap(True)
        self._body_layout.addWidget(self.heading)

        self.heading_rule = QFrame()
        self.heading_rule.setObjectName("helpRule")
        self.heading_rule.setFrameShape(QFrame.Shape.HLine)
        self.heading_rule.setFrameShadow(QFrame.Shadow.Plain)
        self.heading_rule.setFixedHeight(1)
        self._body_layout.addWidget(self.heading_rule)

        self.bullets: list[QLabel] = []
        for title, text in HELP_SECTIONS:
            label = QLabel(f"• <b>{title}:</b> {text}")
            label.setObjectName("helpBullet")
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._body_layout.addWidget(label)
            self.bullets.append(label)
        self._body_layout.addStretch(1)
        self.scroll.setWidget(body)
        root.addWidget(self.scroll, stretch=1)

        self.close_button = QPushButton("Close")
        self.close_button.setObjectName("helpClose")
        self.close_button.clicked.connect(self.close)
        root.addWidget(self.close_button)

    def guide_text(self) -> str:
        parts = [self.heading.text()]
        parts.extend(label.text() for label in self.bullets)
        return "\n".join(parts)

    def refresh(self) -> None:
        self.setWindowTitle(HELP_WINDOW_TITLE)
        apply = getattr(getattr(self._settings, "_panel", None), "apply_settings_look", None)
        if callable(apply):
            apply(self)
        scale = getattr(getattr(self._settings, "_panel", None), "_scale", 1.0)
        try:
            factor = float(scale)
        except (TypeError, ValueError):
            factor = 1.0
        pad = max(12, round(20 * factor))
        gap = max(10, round(16 * factor))
        root = self.layout()
        if root is not None:
            root.setContentsMargins(pad, max(10, round(16 * factor)), pad, max(10, round(16 * factor)))
            root.setSpacing(max(8, round(12 * factor)))
        self._body_layout.setContentsMargins(
            max(6, round(8 * factor)),
            max(4, round(6 * factor)),
            max(8, round(12 * factor)),
            max(6, round(8 * factor)),
        )
        self._body_layout.setSpacing(gap)
        width = max(400, round(HELP_WIDTH * factor))
        height = max(380, round(HELP_HEIGHT * factor))
        self.resize(width, height)
        self.setMinimumSize(max(360, round(420 * factor)), max(320, round(400 * factor)))


class SettingsWindow(QWidget):
    """A simple Settings window that follows the panel size step and theme."""

    def __init__(self, panel: QWidget) -> None:
        super().__init__(None)
        self._panel = panel
        self._help: HelpDialog | None = None
        self.setWindowTitle(SETTINGS_TITLE)
        self.setObjectName("settingsWindow")
        apply_window_icon(self)
        self._build()
        self._apply_minimum_width()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(8)

        heading = QLabel("About and Licensing")
        heading.setObjectName("settingsHeading")
        root.addWidget(heading)

        self.name_label = QLabel(APP_NAME)
        self.name_label.setObjectName("settingsName")
        root.addWidget(self.name_label)

        self.version_label = QLabel(f"Version: {__version__}")
        self.version_label.setObjectName("settingsVersion")
        root.addWidget(self.version_label)

        self.about_label = QLabel(ABOUT_LINE)
        self.about_label.setWordWrap(True)
        self.about_label.setObjectName("settingsAbout")
        root.addWidget(self.about_label)

        self.licence_label = QLabel(LICENCE_LINE)
        self.licence_label.setObjectName("settingsLicence")
        root.addWidget(self.licence_label)

        self.credit_label = QLabel(CREDIT_LINE)
        self.credit_label.setObjectName("settingsCredit")
        root.addWidget(self.credit_label)

        self.feedback_heading = QLabel("Support / feedback")
        self.feedback_heading.setObjectName("settingsHeading")
        root.addWidget(self.feedback_heading)

        self.feedback_link = QLabel()
        self.feedback_link.setObjectName("settingsFeedback")
        self.feedback_link.setTextFormat(Qt.TextFormat.RichText)
        self.feedback_link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.feedback_link.setOpenExternalLinks(True)
        self.feedback_link.setWordWrap(True)
        self._set_feedback_link("#2ad4bf")
        root.addWidget(self.feedback_link)

        self.support_link = QLabel()
        self.support_link.setObjectName("settingsSupport")
        self.support_link.setTextFormat(Qt.TextFormat.RichText)
        self.support_link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.support_link.setOpenExternalLinks(True)
        self.support_link.setWordWrap(True)
        self.support_link.setText(
            f'<a href="{SUPPORT_URL}" style="color: #2ad4bf;">{COFFEE_LABEL}</a>'
        )
        root.addWidget(self.support_link)

        self.autostart = QCheckBox("Auto Start")
        self.autostart.setObjectName("autostart")
        self.autostart.setChecked(autostart_enabled())
        self.autostart.toggled.connect(self._autostart_toggled)
        root.addWidget(self.autostart)

        accent_heading = QLabel("Accent colour")
        accent_heading.setObjectName("settingsHeading")
        root.addWidget(accent_heading)

        self._accents = QButtonGroup(self)
        self._accents.setExclusive(True)
        row: QHBoxLayout | None = None
        for index, key in enumerate(ACCENT_ORDER):
            if index % 3 == 0:
                row = QHBoxLayout()
                row.setSpacing(8)
                root.addLayout(row)
            button = QPushButton(ACCENTS[key]["label"])
            button.setObjectName("chip")
            button.setCheckable(True)
            button.setProperty("accentKey", key)
            self._accents.addButton(button)
            button.clicked.connect(lambda _checked=False, accent=key: self._accent_chosen(accent))
            if row is not None:
                row.addWidget(button)
        self._sync_accent_buttons()

        self.help_button = QPushButton("Help / Guide")
        self.help_button.setObjectName("settingsHelp")
        self.help_button.setToolTip("How to use gStone Sound Equaliser")
        self.help_button.setAccessibleName("Help / Guide")
        self.help_button.clicked.connect(self._open_help)
        root.addWidget(self.help_button)

        close = QPushButton("Close")
        close.setObjectName("settingsClose")
        close.clicked.connect(self.close)
        root.addWidget(close)

    def _set_support_link(self, colour: str) -> None:
        self.support_link.setText(
            f'<a href="{SUPPORT_URL}" style="color: {colour};">{COFFEE_LABEL}</a>'
        )
        self._set_feedback_link(colour)

    def _apply_minimum_width(self) -> None:
        scale = getattr(self._panel, "_scale", SETTINGS_BASE_SCALE)
        width = settings_minimum_width(scale)
        self.setMinimumWidth(width)
        if self.width() < width:
            self.resize(width, self.height())

    def _set_feedback_link(self, colour: str) -> None:
        self.feedback_link.setText(
            f'<a href="{FEEDBACK_MAILTO}" style="color: {colour};">{FEEDBACK_EMAIL}</a>'
        )

    def refresh(self) -> None:
        self.autostart.blockSignals(True)
        self.autostart.setChecked(autostart_enabled())
        self.autostart.blockSignals(False)
        self._sync_accent_buttons()
        colours = getattr(self._panel, "_colors", None)
        if callable(colours):
            self._set_support_link(colours()["accent"])
        self.setWindowTitle(SETTINGS_TITLE)
        apply = getattr(self._panel, "apply_settings_look", None)
        if callable(apply):
            apply(self)
        self._apply_minimum_width()
        if self._help is not None and self._help.isVisible():
            self._help.refresh()

    def _open_help(self) -> None:
        if self._help is None:
            self._help = HelpDialog(self)
        self._help.refresh()
        self._help.show()
        self._help.raise_()
        self._help.activateWindow()

    def _sync_accent_buttons(self) -> None:
        current = getattr(self._panel, "_accent", DEFAULT_ACCENT)
        for button in self._accents.buttons():
            button.setChecked(button.property("accentKey") == current)

    def _accent_chosen(self, name: str) -> None:
        setter = getattr(self._panel, "set_accent", None)
        if callable(setter):
            setter(name)
        self._sync_accent_buttons()

    def _autostart_toggled(self, enabled: bool) -> None:
        try:
            set_autostart(enabled)
        except OSError:
            self.autostart.blockSignals(True)
            self.autostart.setChecked(autostart_enabled())
            self.autostart.blockSignals(False)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._help is not None:
            self._help.close()
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        self.refresh()
        super().showEvent(event)
