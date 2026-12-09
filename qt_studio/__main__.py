"""Запуск Qt Studio: ``python -m qt_studio``."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication

from qt_studio.ui.app import MainWindow
from qt_studio.ui.theme import apply_theme, clamp_ui_scale

#: Разрешение, относительно которого рассчитывается базовый масштаб.
BASE_SCREEN_SIZE = (1920, 1080)


def compute_screen_scale(screen) -> float:
    """Считает масштаб интерфейса по доступной области активного монитора."""
    if screen is None:
        return 1.0
    geometry = screen.availableGeometry()
    width_ratio = geometry.width() / BASE_SCREEN_SIZE[0]
    height_ratio = geometry.height() / BASE_SCREEN_SIZE[1]
    return clamp_ui_scale(min(width_ratio, height_ratio))


def main() -> int:
    """Создаёт приложение и открывает окно во весь экран."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Qt Studio")
    app.setOrganizationName("Anomaly Quest Maker")

    screen = QGuiApplication.screenAt(QCursor.pos()) or app.primaryScreen()
    scale = compute_screen_scale(screen)
    apply_theme(app, scale)

    window = MainWindow()
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
