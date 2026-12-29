"""Дополнительные QSS-правила Qt Studio: меню, вкладки и консоль сборки.

Константы ``WELCOME_STYLESHEET``, ``EXTRA_STYLESHEET`` и
``BUSY_OVERLAY_STYLESHEET`` дополняют базовую тему из
:mod:`qt_studio.ui.theme`.
"""

from __future__ import annotations

MENU_STYLESHEET = """
QMenuBar {
    background-color: #13151a;
    color: #e7eaf1;
    border: none;
}
QMenuBar::item {
    background: transparent;
    color: #d7dce5;
    padding: 6px 12px;
    border-radius: 6px;
}
QMenuBar::item:selected {
    background-color: #27272a;
    color: #f8fafc;
}
QMenuBar::item:pressed {
    background-color: #3f3f46;
    color: #f8fafc;
}
QMenu {
    background-color: #18181b;
    color: #e7eaf1;
    border: 1px solid #343b49;
    padding: 4px;
}
QMenu::item {
    background: transparent;
    color: #e7eaf1;
    padding: 7px 26px 7px 22px;
    border-left: 3px solid transparent;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #0f766e;
    color: #f8fafc;
    border-left: 3px solid #2dd4bf;
}
QMenu::item:disabled { color: #6b7280; }
QMenu::separator {
    height: 1px;
    background: #2b303c;
    margin: 5px 8px;
}
QComboBox QAbstractItemView {
    background-color: #18181b;
    color: #e7eaf1;
    border: 1px solid #343b49;
    padding: 4px;
    outline: none;
}
QComboBox QAbstractItemView::item {
    min-height: 24px;
    padding: 4px 8px;
}
QComboBox QAbstractItemView::item:selected {
    background-color: #0f766e;
    color: #f8fafc;
}
"""

TAB_STYLESHEET = """
QTabBar::tab {
    padding: 7px 14px 7px 14px;
    margin-right: 2px;
}
QTabBar::close-button {
    margin-right: 6px;
    padding: 2px;
    border-radius: 8px;
}
QTabBar::close-button:hover {
    background-color: #3f3f46;
}
QToolButton#tabCloseButton {
    background: transparent;
    border: none;
    border-radius: 9px;
    color: #94a3b8;
    font-size: 11px;
    padding: 0px;
    margin: 0px;
}
QToolButton#tabCloseButton:hover {
    background-color: rgba(239, 68, 68, 0.22);
    color: #f87171;
}
QToolButton#tabCloseButton:pressed {
    background-color: rgba(239, 68, 68, 0.32);
}
"""

SCROLLBAR_STYLESHEET = """
QScrollBar:vertical {
    background: #121215;
    width: 10px;
    margin: 0px;
    border: none;
}
QScrollBar:horizontal {
    background: #121215;
    height: 10px;
    margin: 0px;
    border: none;
}
QScrollBar::handle:vertical {
    background: #52525b;
    min-height: 28px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background: #52525b;
    min-width: 28px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover,
QScrollBar::handle:horizontal:hover {
    background: #71717a;
}
QScrollBar::handle:vertical:pressed,
QScrollBar::handle:horizontal:pressed {
    background: #d97706;
}
QScrollBar::sub-line:vertical,
QScrollBar::add-line:vertical,
QScrollBar::sub-line:horizontal,
QScrollBar::add-line:horizontal {
    height: 0px;
    width: 0px;
    border: none;
    background: none;
}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical,
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {
    background: transparent;
}
"""

BUILD_LOG_STYLESHEET = """
QPlainTextEdit#buildLog, QTextEdit#buildLog {
    background-color: #09090b;
    color: #d4d4d4;
    border: 1px solid #2b2b31;
    border-radius: 6px;
    padding: 8px;
    selection-background-color: #264f78;
    selection-color: #ffffff;
    font-family: "Cascadia Code", "Consolas", "Courier New", monospace;
    font-size: 10pt;
}
"""

BUSY_OVERLAY_STYLESHEET = """
QFrame#busyOverlay {
    background-color: rgba(9, 9, 11, 0.78);
}
QFrame#busyCard {
    background-color: #18181b;
    border: 1px solid #3f3f46;
    border-radius: 12px;
}
QLabel#busyTitle {
    color: #f8fafc;
    font-size: 15pt;
    font-weight: 700;
}
QLabel#busyHint {
    color: #a1a1aa;
    font-size: 9pt;
}
QProgressBar#busyProgress {
    background-color: #09090b;
    border: 1px solid #3f3f46;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}
QProgressBar#busyProgress::chunk {
    background-color: #f59e0b;
    border-radius: 3px;
}
"""

RULE_ROWS_STYLESHEET = """
QComboBox#paletteCombo,
QComboBox#questCombo {
    padding-left: 6px;
}
"""

WELCOME_STYLESHEET = """
QWidget#welcomeScreen {
    background-color: #0f0f12;
}
QLabel#welcomeTitle {
    color: #f8fafc;
    font-size: 26pt;
    font-weight: 800;
}
QLabel#welcomeSubtitle {
    color: #a1a1aa;
    font-size: 11pt;
}
QLabel#welcomeSectionTitle {
    color: #f59e0b;
    font-size: 11pt;
    font-weight: 700;
}
QFrame#welcomeRecentPanel {
    background-color: #18181b;
    border: 1px solid #27272a;
    border-radius: 14px;
}
QPushButton#welcomeCard {
    background-color: #18181b;
    color: #e7eaf1;
    border: 1px solid #2b2b31;
    border-radius: 12px;
    text-align: left;
    padding: 14px 18px;
    font-size: 11pt;
}
QPushButton#welcomeCard:hover {
    background-color: #1f1f23;
    border: 1px solid #f59e0b;
    color: #ffffff;
}
QPushButton#welcomeCard:pressed {
    background-color: #27272a;
}
QPushButton#recentRow {
    background-color: #111114;
    color: #e7eaf1;
    border: 1px solid #27272a;
    border-radius: 9px;
    text-align: left;
    padding: 8px 12px;
    font-size: 10pt;
}
QPushButton#recentRow:hover {
    background-color: #27272a;
    border: 1px solid #f59e0b;
    color: #ffffff;
}
QPushButton#recentRow:pressed {
    background-color: #3f3f46;
}
QPushButton#welcomeClearButton {
    background: transparent;
    color: #a1a1aa;
    border: 1px solid #3f3f46;
    border-radius: 6px;
    padding: 4px 9px;
}
QPushButton#welcomeClearButton:hover {
    color: #f59e0b;
    border: 1px solid #f59e0b;
}
QScrollArea#welcomeRecentScroll,
QWidget#welcomeRecentContainer {
    background: transparent;
    border: none;
}
QLabel#welcomeEmpty {
    color: #71717a;
    font-size: 10pt;
    padding: 18px;
}
"""

EXTRA_STYLESHEET = (
    MENU_STYLESHEET
    + TAB_STYLESHEET
    + SCROLLBAR_STYLESHEET
    + BUILD_LOG_STYLESHEET
    + BUSY_OVERLAY_STYLESHEET
    + WELCOME_STYLESHEET
    + RULE_ROWS_STYLESHEET
)

__all__ = [
    "BUILD_LOG_STYLESHEET",
    "BUSY_OVERLAY_STYLESHEET",
    "EXTRA_STYLESHEET",
    "MENU_STYLESHEET",
    "RULE_ROWS_STYLESHEET",
    "SCROLLBAR_STYLESHEET",
    "TAB_STYLESHEET",
    "WELCOME_STYLESHEET",
]
