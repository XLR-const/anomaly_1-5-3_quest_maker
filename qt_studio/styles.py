"""Дополнительные QSS-правила Qt Studio: меню, вкладки и консоль сборки."""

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
"""

TAB_STYLESHEET = """
QPushButton#tabCloseButton {
    background: transparent;
    color: #aeb6c5;
    border: none;
    border-radius: 9px;
    padding: 0px;
    margin: 0px;
    font-weight: 700;
    min-width: 18px;
    max-width: 18px;
    min-height: 18px;
    max-height: 18px;
}
QPushButton#tabCloseButton:hover {
    background-color: #3f3f46;
    color: #ffffff;
}
QPushButton#tabCloseButton:pressed { background-color: #27272a; }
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

EXTRA_STYLESHEET = MENU_STYLESHEET + TAB_STYLESHEET + BUILD_LOG_STYLESHEET

__all__ = [
    "BUILD_LOG_STYLESHEET",
    "EXTRA_STYLESHEET",
    "MENU_STYLESHEET",
    "TAB_STYLESHEET",
]
