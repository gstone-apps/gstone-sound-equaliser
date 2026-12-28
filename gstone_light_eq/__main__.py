"""Start the gStone Sound Equaliser panel. A second start raises the window that is already open.

`--background` is the login start: no window, sound on, unless Easy Effects
already has it. A normal start shows the panel. If one is already running,
that panel is brought up.
"""

from __future__ import annotations

import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from gstone_light_eq import APP_NAME
from gstone_light_eq.appimage import prepare_appimage
from gstone_light_eq.icons import colour_icon
from gstone_light_eq.panel import Panel
from gstone_light_eq.tray import attach_tray


SERVER_NAME = "gstone-light-eq"


def quiet_start(argv: list[str]) -> bool:
    """True when this launch is the login start and must not show the panel."""
    return "--background" in argv


def should_raise_window(payload: bytes) -> bool:
    """A login start pings the running app and leaves the panel hidden."""
    return b"quiet" not in payload


def _another_instance_is_running(raise_window: bool = True) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(250):
        return False
    sock.write(b"raise\n" if raise_window else b"quiet\n")
    sock.flush()
    sock.waitForBytesWritten(250)
    sock.disconnectFromServer()
    return True


def _listen(on_raise) -> QLocalServer | None:
    server = QLocalServer()
    if not server.listen(SERVER_NAME):
        QLocalServer.removeServer(SERVER_NAME)
        if not server.listen(SERVER_NAME):
            return None
    server.newConnection.connect(lambda: _accept(server, on_raise))
    return server


def _accept(server: QLocalServer, on_raise) -> None:
    client = server.nextPendingConnection()
    if client is None:
        return
    if client.bytesAvailable() == 0:
        client.waitForReadyRead(300)
    payload = bytes(client.readAll())
    client.disconnectFromServer()
    if should_raise_window(payload):
        on_raise()


def _watch_stop_signals(app: QApplication, window: Panel) -> None:
    """Let Ctrl+C and logout run the same shutdown as Quit.

    Closing the panel hides it and leaves the sound as it is.

    Python only handles signals when the interpreter is running. A short
    timer keeps it running. The handler sets a flag; the timer does the
    Qt work on the next tick.
    """
    pending = {"stop": False}

    def handle(_signum, _frame) -> None:
        pending["stop"] = True

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGHUP, handle)
    timer = QTimer(app)
    timer.setInterval(200)

    def poll() -> None:
        if not pending["stop"]:
            return
        timer.stop()
        window.shutdown()
        app.quit()

    timer.timeout.connect(poll)
    timer.start()


def main() -> None:
    quiet = quiet_start(sys.argv[1:])
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("gstone-light-eq")
    app.setWindowIcon(colour_icon())
    # Closing the panel hides it. The process keeps the sound running.
    app.setQuitOnLastWindowClosed(False)
    if _another_instance_is_running(raise_window=not quiet):
        return
    prepare_appimage()
    window = Panel()
    server = _listen(window.raise_panel)
    app._light_eq_server = server  # keep the socket alive for the life of the app
    app._light_eq_tray = attach_tray(window)
    app.aboutToQuit.connect(window.shutdown)
    _watch_stop_signals(app, window)
    if quiet:
        # Let the session settle. If Easy Effects takes the sound first, it is left alone.
        QTimer.singleShot(5000, window.start_quietly)
    else:
        window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
