"""Аккуратная тёмная тема Qt Studio."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox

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
    padding: 6px 8px;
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
    padding: 6px 12px;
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
    padding: 6px 8px;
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
"""


def apply_theme(app: QApplication) -> None:
    """Применяет шрифт и тёмную палитру ко всему приложению."""
    app.setFont(QFont("Segoe UI", 11))
    app.setStyleSheet(STYLESHEET)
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


__all__ = ["STYLESHEET", "apply_theme", "install_wheel_guard", "WheelGuard"]
