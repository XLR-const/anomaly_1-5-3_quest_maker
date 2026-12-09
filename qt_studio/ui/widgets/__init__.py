"""Виджеты Qt Studio.

Пакет реэкспортирует основные панели: ``BuildPanel``, ``DatabaseSearchWidget``,
``PalettePanel``, ``PhraseTreeWidget``, ``RightStudioPanel`` и строки правил.
"""

from qt_studio.ui.widgets.build_panel import BuildPanel
from qt_studio.ui.widgets.completion import (
    CompletionHub,
    attach_line_completer,
    get_completion_hub,
)
from qt_studio.ui.widgets.db_search import DatabaseSearchWidget
from qt_studio.ui.widgets.palette_panel import PalettePanel
from qt_studio.ui.widgets.phrase_tree import PhraseTreeWidget
from qt_studio.ui.widgets.right_panel import RightStudioPanel
from qt_studio.ui.widgets.rule_rows import (
    ActionListWidget,
    ActionRuleRow,
    ConditionListWidget,
    ConditionRuleRow,
    PaletteComboBox,
)

__all__ = [
    "ActionListWidget",
    "ActionRuleRow",
    "BuildPanel",
    "CompletionHub",
    "ConditionListWidget",
    "ConditionRuleRow",
    "DatabaseSearchWidget",
    "PaletteComboBox",
    "PalettePanel",
    "PhraseTreeWidget",
    "RightStudioPanel",
    "attach_line_completer",
    "get_completion_hub",
]
