"""Запуск Qt Studio: ``python -m qt_studio``."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from qt_studio.app import MainWindow
from qt_studio.theme import apply_theme


def main() -> int:
    """Создаёт приложение и открывает окно во весь экран."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Qt Studio")
    app.setOrganizationName("Anomaly Quest Maker")
    apply_theme(app)
    window = MainWindow()
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
