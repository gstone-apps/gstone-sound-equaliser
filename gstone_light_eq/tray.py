"""System tray icon. Hidden panels stay reachable after a login start."""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from gstone_light_eq import APP_NAME
from gstone_light_eq.icons import tray_icon


class AppTray:
    """Tray icon with Open, Switch EQ on / Switch EQ off, and Quit."""

    def __init__(self, window: QWidget) -> None:
        self._window = window
        self.icon = QSystemTrayIcon(tray_icon(False), window)
        self.icon.setToolTip(APP_NAME)
        self.menu = QMenu()
        self.open_action = QAction("Open", self.menu)
        self.open_action.triggered.connect(self._open)
        self.eq_action = QAction("Switch EQ on", self.menu)
        self.eq_action.triggered.connect(self._toggle_eq)
        self.quit_action = QAction("Quit", self.menu)
        self.quit_action.triggered.connect(self._quit)
        self.menu.addAction(self.open_action)
        self.menu.addAction(self.eq_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        power = getattr(window, "power", None)
        if power is not None:
            power.toggled.connect(lambda _checked=False: self.refresh())
        self.refresh()

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()

    def refresh(self) -> None:
        on = bool(getattr(getattr(self._window, "power", None), "isChecked", lambda: False)())
        self.eq_action.setText("Switch EQ off" if on else "Switch EQ on")
        self.icon.setIcon(tray_icon(on))

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason != QSystemTrayIcon.ActivationReason.Trigger:
            return
        if self._window.isVisible():
            self._window.hide()
            return
        self._open()

    def _open(self) -> None:
        raiser = getattr(self._window, "raise_panel", None)
        if callable(raiser):
            raiser()
            return
        self._window.show()
        self._window.raise_()
        self._window.activateWindow()

    def _toggle_eq(self) -> None:
        toggle = getattr(self._window, "toggle_from_tray", None)
        if callable(toggle):
            toggle()
        self.refresh()

    def _quit(self) -> None:
        quit_app = getattr(self._window, "quit_from_tray", None)
        if callable(quit_app):
            quit_app()
            return
        app = QApplication.instance()
        if app is not None:
            app.quit()


def attach_tray(window: QWidget) -> AppTray | None:
    """Show a tray icon when the desktop has a tray. Otherwise leave the app as it is."""
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = AppTray(window)
    tray.show()
    return tray
