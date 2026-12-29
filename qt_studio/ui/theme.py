"""Аккуратная тёмная тема Qt Studio.

``apply_theme`` масштабирует шрифты и отступы под монитор, ``WheelGuard``
защищает закрытые ``QComboBox``/``QSpinBox`` от случайной прокрутки.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox

from qt_studio.ui.styles import EXTRA_STYLESHEET

#: Базовый размер шрифта интерфейса в пунктах.
BASE_FONT_PT = 11.0

#: Допустимый диапазон адаптивного масштаба.
MIN_UI_SCALE = 1.0
MAX_UI_SCALE = 1.2

STYLESHEET = """
QWidget {
    background-color: #17191f;
    color: #e7eaf1;
    font-family: "Segoe UI";
    font-size: 11pt;
}
QMainWindow, QDialog { background-color: #13151a; }
QLabel { background: transparent; }
QLabel#barLabel {
    color: #c8ceda;
    font-weight: 600;
    padding-right: 4px;
}
QLabel#mutedLabel { color: #8d95a6; font-size: 9.5pt; }
QLabel#fieldCaption { color: #aab2c2; font-size: 9.5pt; }
QLabel#cardTitle {
    color: #f2f5fb;
    font-size: 12pt;
    font-weight: 600;
}
QLabel#sideTitle {
    color: #7ed6c8;
    font-weight: 600;
    font-size: 9.5pt;
    letter-spacing: 1px;
}
QFrame#topBar {
    background-color: #1c1f27;
    border: 1px solid #2b303c;
    border-radius: 8px;
}
QFrame#card {
    background-color: #1c1f27;
    border: 1px solid #2a2f3b;
    border-radius: 10px;
}
QFrame#innerCard, QFrame#ruleRow {
    background-color: #20242d;
    border: 1px solid #2d3340;
    border-radius: 7px;
}
QFrame#sidePanel {
    background-color: #1a1d24;
    border: 1px solid #272c37;
    border-radius: 10px;
}
QLineEdit, QPlainTextEdit, QSpinBox, QComboBox {
    background-color: #111319;
    border: 1px solid #333a48;
    border-radius: 6px;
    padding: 7px 9px;
    selection-background-color: #2c7a70;
    selection-color: #ffffff;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {
    border: 1px solid #55b7a7;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: #5c6372;
    background-color: #171a20;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background-color: #1d212a;
    border: 1px solid #343b49;
    selection-background-color: #2a6e66;
    outline: none;
}
QPlainTextEdit#codeEditor {
    background-color: #0f1116;
    border: 1px solid #2b3140;
    border-radius: 8px;
    padding: 10px;
    color: #d6e2f0;
}
QPushButton {
    background-color: #2a6e66;
    color: #f4fffd;
    border: 1px solid #3b8e82;
    border-radius: 6px;
    padding: 8px 14px;
    min-height: 24px;
    font-weight: 500;
}
QPushButton:hover { background-color: #33857a; }
QPushButton:pressed { background-color: #225c55; }
QPushButton:disabled {
    background-color: #232730;
    color: #666e7d;
    border-color: #2e3440;
}
QPushButton#secondaryButton {
    background-color: #232832;
    color: #c9d0dd;
    border: 1px solid #343b49;
}
QPushButton#secondaryButton:hover { background-color: #2c3340; }
QPushButton#modeButton {
    background-color: #1d2129;
    color: #aeb6c5;
    border: 1px solid #2c323e;
    border-radius: 7px;
    padding: 7px 12px;
    font-weight: 600;
}
QPushButton#modeButton:hover:!checked { background-color: #262c36; }
QPushButton#modeButton:checked {
    background-color: #2a6e66;
    color: #ffffff;
    border-color: #4aa093;
}
QListWidget#dbResultsList {
    background-color: #15181e;
    border: 1px solid #2b303c;
    border-radius: 8px;
    padding: 4px;
}
QListWidget#dbResultsList::item {
    background: transparent;
    padding: 0;
    margin: 2px 0;
    border-radius: 8px;
}
QListWidget#dbResultsList::item:hover { background: #232831; }
QWidget#dbResultCard {
    background-color: #1d212a;
    border: 1px solid #2d3340;
    border-radius: 8px;
}
QLabel#dbCardTitle {
    background: transparent;
    color: #f2f5fb;
    font-size: 11pt;
    font-weight: 700;
}
QLabel#dbCardId {
    background: transparent;
    color: #9ca3af;
    font-size: 9.5pt;
}
QPushButton#iconActionBtn {
    background-color: #232832;
    color: #c9d0dd;
    border: 1px solid #3b4352;
    border-radius: 6px;
    padding: 0px;
    margin: 0px;
    text-align: center;
    min-width: 44px;
    max-width: 44px;
    min-height: 32px;
    max-height: 32px;
    font-weight: 700;
}
QPushButton#iconActionBtn:hover { background-color: #2c3340; }
QPushButton#iconActionBtn:pressed { background-color: #1b2028; }
QPushButton#iconActionBtn:disabled {
    background-color: #22514c;
    color: #9fe3d6;
    border-color: #3b8e82;
}
QPushButton#dangerSmallBtn {
    background-color: #3a2228;
    color: #f0b9c2;
    border: 1px solid #5d303a;
    border-radius: 5px;
    padding: 0px;
    margin: 0px;
    text-align: center;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    font-weight: 700;
}
QPushButton#dangerSmallBtn:hover { background-color: #4a2a32; }
QPushButton#dangerSmallBtn:pressed { background-color: #331c22; }
QPushButton#dangerButton {
    background-color: #3a2228;
    color: #f0b9c2;
    border: 1px solid #5d303a;
    padding: 5px 9px;
}
QPushButton#dangerButton:hover { background-color: #4a2a32; }
QTabBar#mainTabBar {
    background: transparent;
    border: none;
}
QTabBar#mainTabBar::tab {
    background-color: #1d2129;
    color: #aeb6c5;
    border: 1px solid #2c323e;
    border-radius: 7px;
    padding: 7px 16px;
    margin-right: 5px;
}
QTabBar#mainTabBar::tab:selected {
    background-color: #2a6e66;
    color: #ffffff;
    border-color: #4aa093;
}
QTabBar#mainTabBar::tab:hover:!selected { background-color: #262c36; }
QTabWidget::pane {
    border: 1px solid #2d333f;
    border-radius: 8px;
    top: -1px;
}
QTabWidget#dialogTabs::tab-bar { alignment: left; }
QTabWidget QTabBar::tab {
    background-color: #222731;
    color: #b7bfce;
    border: 1px solid #303745;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 13px;
    margin-right: 3px;
}
QTabWidget QTabBar::tab:selected {
    background-color: #2a6e66;
    color: #ffffff;
}
QListWidget, QTreeWidget {
    background-color: #15181e;
    alternate-background-color: #171a21;
    border: 1px solid #2b303c;
    border-radius: 8px;
    outline: none;
    padding: 4px;
    selection-background-color: #2a6e66;
    selection-color: #ffffff;
}
QListWidget::item, QTreeWidget::item {
    padding: 8px 10px;
    border-radius: 5px;
    color: #e7eaf1;
}
QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: #2a6e66;
    color: #ffffff;
}
QListWidget::item:hover, QTreeWidget::item:hover {
    background-color: #232831;
    color: #f2f5fb;
}
QTreeWidget::item:hover {
    background-color: #232831;
    color: #f2f5fb;
}
QTreeWidget::item:selected {
    background-color: #2a6e66;
    color: #ffffff;
}
QTreeWidget::item:selected:hover {
    background-color: #317d73;
    color: #ffffff;
}
QTreeWidget::branch { background: transparent; }
QTableWidget, QTableView {
    background-color: #252526;
    alternate-background-color: #2d2d30;
    color: #e4e4e7;
    gridline-color: #3c3c3c;
    border: 1px solid #3c3c3c;
    border-radius: 8px;
    outline: none;
    selection-background-color: #2a6e66;
    selection-color: #ffffff;
}
QTableWidget::item, QTableView::item {
    background-color: #252526;
    color: #e4e4e7;
    padding: 6px 8px;
    border: none;
}
QTableWidget::item:alternate, QTableView::item:alternate {
    background-color: #2d2d30;
    color: #e4e4e7;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #2a6e66;
    color: #ffffff;
}
QHeaderView {
    background-color: #252526;
    color: #e4e4e7;
    border: none;
}
QHeaderView::section {
    background-color: #2d2d30;
    color: #e4e4e7;
    padding: 7px 9px;
    border: none;
    border-right: 1px solid #3c3c3c;
    border-bottom: 1px solid #3c3c3c;
    font-weight: 600;
}
QHeaderView::section:hover {
    background-color: #353538;
    color: #ffffff;
}
QTableCornerButton::section {
    background-color: #2d2d30;
    border: 1px solid #3c3c3c;
}
QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    background: #15181e;
    width: 12px;
    margin: 2px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #3a4250;
    min-height: 28px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover { background: #4a5465; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QSplitter::handle { background-color: #20242c; width: 4px; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #46505f;
    background: #111319;
}
QCheckBox::indicator:checked {
    background-color: #2f8b7e;
    border-color: #56b9aa;
}
QStatusBar {
    background: #13151a;
    color: #8790a0;
    border-top: 1px solid #252a34;
}
QToolTip {
    background-color: #242a34;
    color: #e7eaf1;
    border: 1px solid #3b4352;
    padding: 5px 7px;
}
""" + EXTRA_STYLESHEET


def clamp_ui_scale(scale: float) -> float:
    """Ограничивает масштаб интерфейса диапазоном ``0.85 .. 1.35``."""
    try:
        value = float(scale)
    except (TypeError, ValueError):
        value = 1.0
    return max(MIN_UI_SCALE, min(MAX_UI_SCALE, value))


def scaled_stylesheet(scale: float) -> str:
    """Пропорционально масштабирует шрифты и отступы базового QSS."""
    factor = clamp_ui_scale(scale)
    if abs(factor - 1.0) < 0.001:
        return STYLESHEET

    def replace_font(match: re.Match[str]) -> str:
        size = float(match.group(1)) * factor
        return f"font-size: {size:.1f}pt"

    def replace_spacing(match: re.Match[str]) -> str:
        prop = match.group(1)
        values = re.findall(r"([0-9.]+)px", match.group(2))
        scaled = " ".join(
            f"{max(1, round(float(value) * factor))}px" for value in values
        )
        return f"{prop}: {scaled};"

    css = re.sub(r"font-size:\s*([0-9.]+)pt", replace_font, STYLESHEET)
    css = re.sub(
        r"(padding|margin|border-radius|min-height):\s*([^;]+);",
        replace_spacing,
        css,
    )
    return css


def get_ui_scale(app: QApplication | None = None) -> float:
    """Возвращает текущий масштаб интерфейса приложения."""
    active = app or QApplication.instance()
    if active is None:
        return 1.0
    return clamp_ui_scale(getattr(active, "_qt_studio_scale", 1.0))


def apply_theme(app: QApplication, scale: float = 1.0) -> None:
    """Применяет адаптивный шрифт и тёмную палитру ко всему приложению."""
    factor = clamp_ui_scale(scale)
    font = QFont("Segoe UI")
    font.setPointSizeF(max(8.0, BASE_FONT_PT * factor))
    app.setFont(font)
    app.setStyleSheet(scaled_stylesheet(factor))
    app._qt_studio_scale = factor
    install_wheel_guard(app)


class WheelGuard(QObject):
    """Не даёт колесу мыши менять значения закрытых списков и чисел.

    Событие ``QEvent.Wheel`` над нераскрытым ``QComboBox`` или ``QSpinBox``
    игнорируется и не доходит до виджета, поэтому прокрутка ``QScrollArea``
    не меняет случайно выбранные действия, условия и числа.
    """

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Фильтрует колесо мыши для списков и числовых полей."""
        if event.type() == QEvent.Wheel:
            if isinstance(obj, QComboBox):
                view = obj.view()
                if view is None or not view.isVisible():
                    event.ignore()
                    return True
            elif isinstance(obj, QSpinBox):
                event.ignore()
                return True
        return super().eventFilter(obj, event)


def install_wheel_guard(app: QApplication) -> WheelGuard:
    """Устанавливает единственный глобальный ``WheelGuard`` на приложение."""
    existing = getattr(app, "_qt_studio_wheel_guard", None)
    if isinstance(existing, WheelGuard):
        return existing
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    app._qt_studio_wheel_guard = guard
    return guard


__all__ = [
    "BASE_FONT_PT",
    "MAX_UI_SCALE",
    "MIN_UI_SCALE",
    "STYLESHEET",
    "WheelGuard",
    "apply_theme",
    "clamp_ui_scale",
    "get_ui_scale",
    "install_wheel_guard",
    "scaled_stylesheet",
]
