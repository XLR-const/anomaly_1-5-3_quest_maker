"""Ветвящееся дерево реплик диалога.

``PhraseTreeWidget`` строит дерево ``PhraseNode``, редактирует выбранную
реплику, её условия и действия, добавляет ветки игрока/NPC и удаляет узлы.
"""

from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import DialogDraft, PhraseNode, WorkspaceProject
from qt_studio.ui.widgets.eng_text import EngTextField
from qt_studio.ui.widgets.rule_rows import ActionListWidget, ConditionListWidget


def _label_for(node: PhraseNode) -> str:
    """Короткая подпись реплики в дереве."""
    speaker = "Игрок" if node.speaker == "actor" else "NPC"
    text = " ".join((node.text_ru or "").split()) or "(без текста)"
    if len(text) > 70:
        text = text[:67] + "..."
    return f"[{speaker}] {text}"


class PhraseTreeWidget(QWidget):
    """Дерево реплик с редактированием выбранного узла."""

    changed = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(parent)
        self._workspace = workspace
        self._task_id = str(task_id or "")
        self._phrases: list[PhraseNode] = []
        self._loading = False
        self._selected: PhraseNode | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.player_button = QPushButton("+ Игрок", self)
        self.npc_button = QPushButton("+ NPC", self)
        self.branch_button = QPushButton("+ Ветка", self)
        self.delete_button = QPushButton("Удалить", self)
        self.delete_button.setObjectName("dangerButton")
        for button in (
            self.player_button,
            self.npc_button,
            self.branch_button,
            self.delete_button,
        ):
            button.setObjectName(
                "dangerButton" if button is self.delete_button else "secondaryButton"
            )
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            buttons.addWidget(button, 1)
        buttons.addStretch(1)
        root.addLayout(buttons)

        self.tree = QTreeWidget(self)
        self.tree.setObjectName("phraseTree")
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(22)
        self.tree.setMinimumHeight(200)
        self.tree.setSizePolicy(
            QSizePolicy.MinimumExpanding, QSizePolicy.MinimumExpanding
        )
        self.tree.setAlternatingRowColors(False)
        root.addWidget(self.tree, 2)

        editor_card = QFrame(self)
        editor_card.setObjectName("innerCard")
        editor_layout = QVBoxLayout(editor_card)
        editor_layout.setContentsMargins(10, 9, 10, 24)
        editor_layout.setSpacing(6)
        editor_layout.setSizeConstraint(QLayout.SetMinimumSize)
        editor_card.setMinimumHeight(300)
        editor_card.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.MinimumExpanding
        )
        self.editor_card = editor_card

        speaker_row = QHBoxLayout()
        speaker_row.setSpacing(6)
        speaker_caption = QLabel("Говорящий:", editor_card)
        speaker_caption.setObjectName("fieldCaption")
        self.speaker_combo = QComboBox(editor_card)
        self.speaker_combo.addItem("Игрок (actor)", "actor")
        self.speaker_combo.addItem("NPC", "npc")
        self.speaker_combo.setToolTip(
            "В X-Ray условия и действия задаются только на репликах игрока."
        )
        speaker_row.addWidget(speaker_caption)
        speaker_row.addWidget(self.speaker_combo, 1)
        editor_layout.addLayout(speaker_row)

        caption = QLabel("Текст реплики (RUS)", editor_card)
        caption.setObjectName("fieldCaption")
        editor_layout.addWidget(caption)
        self.text_edit = QPlainTextEdit(editor_card)
        self.text_edit.setPlaceholderText("Введите реплику...")
        self.text_edit.setMinimumHeight(110)
        self.text_edit.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.MinimumExpanding
        )
        editor_layout.addWidget(self.text_edit)

        self.text_en_field = EngTextField(
            "",
            editor_card,
            multiline=True,
            placeholder="English phrase text (optional)",
        )
        self.text_en_edit = self.text_en_field.edit
        editor_layout.addWidget(self.text_en_field)

        self.conditions = ConditionListWidget(
            editor_card, workspace=self._workspace, task_id=self._task_id
        )
        self.actions = ActionListWidget(
            editor_card, workspace=self._workspace, task_id=self._task_id
        )
        for rules in (self.conditions, self.actions):
            rules.setSizePolicy(
                QSizePolicy.Preferred, QSizePolicy.Minimum
            )
            rules.add_button.setSizePolicy(
                QSizePolicy.Fixed, QSizePolicy.Fixed
            )
            rules.add_button.setMinimumHeight(28)
            rules.changed.connect(self._apply_rule_sizing)
        self.conditions_section = self._section("Условия показа", self.conditions)
        self.actions_section = self._section("Действия при выборе", self.actions)
        editor_layout.addWidget(self.conditions_section)
        editor_layout.addWidget(self.actions_section)
        self.npc_rules_hint = QLabel(
            "В движке X-Ray условия и действия задаются на репликах "
            "игрока (при выборе варианта ответа)",
            editor_card,
        )
        self.npc_rules_hint.setObjectName("fieldCaption")
        self.npc_rules_hint.setWordWrap(True)
        self.npc_rules_hint.setVisible(False)
        editor_layout.addWidget(self.npc_rules_hint)

        # Внешний скролл находится в FreeDialogsWidget: карточка редактора
        # растёт по вертикали вместе со строками условий и действий.
        root.addWidget(editor_card, 1)

        self.player_button.clicked.connect(self.add_player_phrase)
        self.npc_button.clicked.connect(self.add_npc_phrase)
        self.branch_button.clicked.connect(self.add_branch)
        self.delete_button.clicked.connect(self.delete_selected)

        self.tree.currentItemChanged.connect(self._on_selection_changed)
        self.text_edit.textChanged.connect(self._on_text_changed)
        self.text_en_field.changed.connect(self._on_eng_changed)
        self.conditions.changed.connect(self._on_conditions_changed)
        self.actions.changed.connect(self._on_actions_changed)
        self.speaker_combo.currentIndexChanged.connect(
            self._on_speaker_changed
        )
        self._load_selected()

    @staticmethod
    def _section(title: str, widget: QWidget) -> QWidget:
        """Оборачивает список правил в компактную секцию."""
        frame = QFrame()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(4)
        label = QLabel(title, frame)
        label.setObjectName("fieldCaption")
        layout.addWidget(label)
        layout.addWidget(widget)
        return frame

    def _apply_rule_sizing(self) -> None:
        """Не даёт строкам условий/действий сжиматься по вертикали."""
        for rules in (self.conditions, self.actions):
            rules.setSizePolicy(
                QSizePolicy.Preferred, QSizePolicy.Minimum
            )
            rules.add_button.setSizePolicy(
                QSizePolicy.Fixed, QSizePolicy.Fixed
            )
            for index in range(rules.rows_layout.count()):
                item = rules.rows_layout.itemAt(index)
                row = item.widget() if item is not None else None
                if row is not None:
                    row.setSizePolicy(
                        QSizePolicy.Preferred, QSizePolicy.Fixed
                    )
            rules.updateGeometry()
        layout = self.editor_card.layout()
        if layout is not None:
            layout.activate()
        self.editor_card.updateGeometry()
        self.updateGeometry()

    def set_task_id(self, task_id: str) -> None:
        """Синхронизирует контекстный ID задачи во всех строках действий."""
        self._task_id = str(task_id or "")
        for rules in (self.conditions, self.actions):
            rules.set_task_id(self._task_id)

    def set_workspace(self, workspace: WorkspaceProject | None) -> None:
        """Подключает актуальную рабочую зону к вложенным редакторам."""
        self._workspace = workspace
        for rules in (self.conditions, self.actions):
            rules.set_workspace(workspace)

    def refresh_combos(self) -> None:
        """Перечитывает палитру во всех выпадающих меню дерева реплик."""
        for rules in (self.conditions, self.actions):
            rules.refresh_combos()

    # ------------------------------------------------------------------
    # Данные
    # ------------------------------------------------------------------

    def set_dialog(self, dialog: DialogDraft) -> None:
        """Загружает диалог и перестраивает дерево."""
        self._phrases = dialog.phrases
        self._rebuild()

    def set_phrases(self, phrases: list[PhraseNode]) -> None:
        """Загружает лес реплик."""
        self._phrases = phrases
        self._rebuild()

    @property
    def phrases(self) -> list[PhraseNode]:
        """Корневые реплики диалога."""
        return self._phrases

    def _all_nodes(self) -> Iterable[PhraseNode]:
        for root in self._phrases:
            yield from root.walk()

    def _next_id(self) -> str:
        used = {node.id for node in self._all_nodes()}
        index = 0
        while f"p{index}" in used:
            index += 1
        return f"p{index}"

    def selected_node(self) -> PhraseNode | None:
        """Выбранная реплика или ``None``."""
        item = self.tree.currentItem()
        if item is None:
            return None
        node = item.data(0, Qt.UserRole)
        return node if isinstance(node, PhraseNode) else None

    # ------------------------------------------------------------------
    # Построение дерева
    # ------------------------------------------------------------------

    def _rebuild(self, select: PhraseNode | None = None) -> None:
        self._loading = True
        self.tree.clear()
        item_by_node: dict[int, QTreeWidgetItem] = {}

        def add_node(node: PhraseNode, parent) -> None:
            item = QTreeWidgetItem(parent)
            item.setText(0, _label_for(node))
            item.setData(0, Qt.UserRole, node)
            item.setToolTip(0, node.text_ru or "(без текста)")
            item_by_node[id(node)] = item
            for child in node.children:
                add_node(child, item)

        for phrase in self._phrases:
            add_node(phrase, self.tree)

        self.tree.expandAll()
        target = select
        if target is None and self._phrases:
            target = self._phrases[0]
        if target is not None and id(target) in item_by_node:
            self.tree.setCurrentItem(item_by_node[id(target)])
        self._loading = False
        self._load_selected()
        self._update_selection_actions()

    def _load_selected(self) -> None:
        node = self.selected_node()
        self._selected = node
        was_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        self._loading = True
        panels = (self.conditions, self.actions)
        for panel in panels:
            panel.setUpdatesEnabled(False)
        try:
            self.speaker_combo.setEnabled(node is not None)
            speaker = node.speaker if node is not None else "actor"
            combo_index = self.speaker_combo.findData(speaker)
            if combo_index >= 0:
                self.speaker_combo.setCurrentIndex(combo_index)
            self._update_rules_visibility(node)
            if node is None:
                self.text_edit.clear()
                self.text_en_field.set_value("")
                self.conditions.set_items([])
                self.actions.set_items([])
                self.text_edit.setEnabled(False)
                self.text_en_field.setEnabled(False)
                self.conditions.setEnabled(False)
                self.actions.setEnabled(False)
            else:
                self.text_edit.setEnabled(True)
                self.text_en_field.setEnabled(True)
                self.conditions.setEnabled(True)
                self.actions.setEnabled(True)
                self.text_edit.setPlainText(node.text_ru)
                self.text_en_field.set_value(node.text_en)
                self.conditions.set_items(
                    [dict(item) for item in node.conditions]
                )
                self.actions.set_items([dict(item) for item in node.actions])
            self._loading = False
            self._apply_rule_sizing()
            self._update_selection_actions()
        finally:
            for panel in panels:
                panel.setUpdatesEnabled(True)
            self._loading = False
            # Один перерасчёт компоновки на всю загруженную реплику.
            self.setUpdatesEnabled(was_enabled)
            if was_enabled:
                self.update()

    def _update_selection_actions(self) -> None:
        has_selection = self.selected_node() is not None
        self.branch_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)

    def _update_rules_visibility(self, node: PhraseNode | None) -> None:
        """Показывает правила только у реплики игрока, у NPC — подсказку."""
        is_npc = node is not None and node.speaker == "npc"
        self.conditions_section.setVisible(not is_npc)
        self.actions_section.setVisible(not is_npc)
        self.npc_rules_hint.setVisible(is_npc)

    def _nearest_actor_parent(
        self, target: PhraseNode
    ) -> PhraseNode | None:
        """Возвращает ближайшего родителя-игрока для выбранной реплики."""

        def search(
            nodes: Iterable[PhraseNode], ancestor: PhraseNode | None
        ) -> PhraseNode | None:
            for node in nodes:
                if node is target:
                    return ancestor
                actor = node if node.speaker == "actor" else ancestor
                found = search(node.children, actor)
                if found is not None:
                    return found
            return None

        return search(self._phrases, None)

    def set_speaker(self, speaker: str) -> bool:
        """Меняет говорящего и переносит правила NPC на родителя-игрока."""
        node = self.selected_node()
        if node is None:
            return False
        normalized = (
            "npc" if str(speaker).strip().lower() == "npc" else "actor"
        )
        if node.speaker == normalized:
            return True
        if normalized == "npc" and (node.conditions or node.actions):
            parent = self._nearest_actor_parent(node)
            if parent is not None:
                for condition in node.conditions:
                    item = dict(condition)
                    if item not in parent.conditions:
                        parent.conditions.append(item)
                for action in node.actions:
                    item = dict(action)
                    if item not in parent.actions:
                        parent.actions.append(item)
            node.conditions = []
            node.actions = []
        node.speaker = normalized
        self._rebuild(select=node)
        self.changed.emit()
        return True

    def _on_speaker_changed(self, *_args) -> None:
        if self._loading:
            return
        selected = self.speaker_combo.currentData()
        if selected:
            self.set_speaker(str(selected))

    def _on_selection_changed(self, *_args) -> None:
        if self._loading:
            return
        self._load_selected()

    def _current_item(self) -> QTreeWidgetItem | None:
        return self.tree.currentItem()

    # ------------------------------------------------------------------
    # Редактирование текста
    # ------------------------------------------------------------------

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        node = self.selected_node()
        if node is None:
            return
        node.text_ru = self.text_edit.toPlainText()
        item = self._current_item()
        if item is not None:
            item.setText(0, _label_for(node))
            item.setToolTip(0, node.text_ru or "(без текста)")
        self.changed.emit()

    def _on_eng_changed(self) -> None:
        if self._loading:
            return
        node = self.selected_node()
        if node is None:
            return
        node.text_en = self.text_en_field.text()
        self.changed.emit()

    def _on_conditions_changed(self) -> None:
        if self._loading:
            return
        node = self.selected_node()
        if node is None:
            return
        node.conditions = self.conditions.items()
        self.changed.emit()

    def _on_actions_changed(self) -> None:
        if self._loading:
            return
        node = self.selected_node()
        if node is None:
            return
        node.actions = self.actions.items()
        self.changed.emit()

    # ------------------------------------------------------------------
    # Структурные операции
    # ------------------------------------------------------------------

    def add_player_phrase(self) -> PhraseNode:
        """Добавляет корневую реплику Игрока."""
        node = PhraseNode(
            id=self._next_id(), speaker="actor", text_ru="Новая реплика игрока"
        )
        self._phrases.append(node)
        self._rebuild(select=node)
        self.changed.emit()
        return node

    def add_npc_phrase(self) -> PhraseNode:
        """Добавляет корневую реплику NPC."""
        node = PhraseNode(
            id=self._next_id(), speaker="npc", text_ru="Новый ответ NPC"
        )
        self._phrases.append(node)
        self._rebuild(select=node)
        self.changed.emit()
        return node

    def add_branch(self) -> PhraseNode | None:
        """Добавляет дочернюю реплику к выбранной строке."""
        parent = self.selected_node()
        if parent is None:
            return None
        speaker = "npc" if parent.speaker == "actor" else "actor"
        node = PhraseNode(
            id=self._next_id(),
            speaker=speaker,
            text_ru="Ветка ответа",
        )
        parent.children.append(node)
        self._rebuild(select=node)
        self.changed.emit()
        return node

    def delete_selected(self) -> bool:
        """Удаляет выбранную реплику вместе с поддеревом."""
        node = self.selected_node()
        if node is None:
            return False

        def remove_from(items: list[PhraseNode]) -> bool:
            for item in list(items):
                if item is node:
                    items.remove(item)
                    return True
                if remove_from(item.children):
                    return True
            return False

        if not remove_from(self._phrases):
            return False
        self._rebuild()
        self.changed.emit()
        return True


__all__ = ["PhraseTreeWidget"]
