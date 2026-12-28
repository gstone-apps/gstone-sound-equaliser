"""App icon from the package assets. Colour when the EQ is on, grey when it is off."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICON_NAME = "gstone-sound-equaliser"
FALLBACK_THEME = "audio-equalizer"
SVG_NAME = "gstone-sound-equaliser.svg"
PNG_NAMES = ("gstone-sound-equaliser-512.png", "gstone-sound-equaliser-256.png")
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256)
# Dim the grey tray icon so off is easy to tell from on at a glance.
OFF_BRIGHTNESS = 0.72


def asset_dir() -> Path:
    return Path(__file__).resolve().parent / "assets"


def icon_file() -> Path | None:
    """Packaged colour icon. SVG first, then the PNG sizes."""
    folder = asset_dir()
    svg = folder / SVG_NAME
    if svg.is_file():
        return svg
    for name in PNG_NAMES:
        path = folder / name
        if path.is_file():
            return path
    return None


def desktop_icon_value() -> str:
    """Theme name for desktop files, or the old fallback if the artwork is missing."""
    return ICON_NAME if icon_file() is not None else FALLBACK_THEME


def user_icon_dirs() -> tuple[Path, Path]:
    root = Path.home() / ".local" / "share" / "icons" / "hicolor"
    return (
        root / "scalable" / "apps",
        root / "256x256" / "apps",
    )


def install_user_icons() -> bool:
    """Copy the packaged SVG and 256 px PNG into the user hicolor theme."""
    folder = asset_dir()
    svg = folder / SVG_NAME
    png = folder / "gstone-sound-equaliser-256.png"
    if not svg.is_file() and not png.is_file():
        return False
    scalable, pixels = user_icon_dirs()
    try:
        if svg.is_file():
            scalable.mkdir(parents=True, exist_ok=True)
            shutil.copy2(svg, scalable / f"{ICON_NAME}.svg")
        if png.is_file():
            pixels.mkdir(parents=True, exist_ok=True)
            shutil.copy2(png, pixels / f"{ICON_NAME}.png")
    except OSError:
        return False
    return True


def _blank(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    return image


def _render_colour(size: int) -> QImage | None:
    path = icon_file()
    if path is None:
        return None
    image = _blank(size)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if path.suffix.lower() == ".svg":
        renderer = QSvgRenderer(str(path))
        if not renderer.isValid():
            painter.end()
            return None
        renderer.render(painter, QRectF(0, 0, size, size))
    else:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            painter.end()
            return None
        painter.drawPixmap(0, 0, size, size, pixmap)
    painter.end()
    return image


def desaturate(image: QImage, brightness: float = OFF_BRIGHTNESS) -> QImage:
    """Grey, slightly dimmed copy. Alpha is kept. The colour original is not changed."""
    source = image.convertToFormat(QImage.Format.Format_ARGB32)
    out = QImage(source.size(), QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    scale = max(0.0, min(1.0, brightness))
    for y in range(source.height()):
        for x in range(source.width()):
            colour = source.pixelColor(x, y)
            grey = int(
                round(
                    (0.2126 * colour.red() + 0.7152 * colour.green() + 0.0722 * colour.blue())
                    * scale
                )
            )
            grey = max(0, min(255, grey))
            out.setPixelColor(x, y, QColor(grey, grey, grey, colour.alpha()))
    return out


def _theme_image(size: int) -> QImage | None:
    pixmap = QIcon.fromTheme(FALLBACK_THEME).pixmap(size, size)
    if pixmap.isNull():
        return None
    return pixmap.toImage()


def render_image(size: int, *, dimmed: bool = False) -> QImage | None:
    """One square of the app icon. Dimmed is the EQ-off tray look."""
    image = _render_colour(size)
    if image is None:
        image = _theme_image(size)
    if image is None:
        return None
    if dimmed:
        return desaturate(image)
    return image


def _icon_from_images(dimmed: bool) -> QIcon:
    icon = QIcon()
    for size in ICON_SIZES:
        image = render_image(size, dimmed=dimmed)
        if image is None:
            continue
        icon.addPixmap(QPixmap.fromImage(image))
    if icon.isNull():
        fallback = QIcon.fromTheme(FALLBACK_THEME)
        if dimmed and not fallback.isNull():
            grey = QIcon()
            for size in ICON_SIZES:
                pixmap = fallback.pixmap(size, size)
                if pixmap.isNull():
                    continue
                grey.addPixmap(QPixmap.fromImage(desaturate(pixmap.toImage())))
            return grey if not grey.isNull() else fallback
        return fallback
    return icon


def colour_icon() -> QIcon:
    """Full-colour icon for windows, Alt+Tab, and the tray when the EQ is on."""
    return _icon_from_images(False)


def dimmed_icon() -> QIcon:
    """Grey tray icon for EQ off or bypassed."""
    return _icon_from_images(True)


def tray_icon(on: bool) -> QIcon:
    return colour_icon() if on else dimmed_icon()


def apply_window_icon(widget) -> None:
    icon = colour_icon()
    if not icon.isNull():
        widget.setWindowIcon(icon)
