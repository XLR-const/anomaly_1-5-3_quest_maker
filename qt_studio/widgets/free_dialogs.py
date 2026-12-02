"""Вкладка «Свободные диалоги»: диалоги NPC без привязки к квесту."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from qt_studio.models import DialogDraft, WorkspaceProject
from qt_studio.widgets.phrase_tree import PhraseTreeWidget
from qt_studio.widgets.rule_rows import ConditionListWidget, PaletteComboBox


class FreeDialogsWidget(QWidget):
    """Редактор свободных диалогов (``Dialog.task_id is None``)."""

    changed = Signal()

    def __init__(
        self,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self._loading = False
        self._current: DialogDraft | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(8)

        title = QLabel(
            "Свободные диалоги NPC — не привязаны ни к одному квесту",
            self,
        )
        title.setObjectName("cardTitle")
        root.addWidget(title)

        splitter = QSplitter(Qt.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        splitter.addWidget(self._build_left())
        splitter.addWidget(self._build_center())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        self.refresh()

    # ------------------------------------------------------------------
    # Левая колонка
    # ------------------------------------------------------------------

    def _build_left(self) -> QWidget:
        panel = QWidget(self)
        panel.setMinimumWidth(220)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 8, 0)
        layout.setSpacing(7)
        caption = QLabel("Список диалогов", panel)
        caption.setObjectName("sideTitle")
        layout.addWidget(caption)

        self.dialog_list = QListWidget(panel)
        self.dialog_list.setObjectName("freeDialogList")
        self.dialog_list.currentRowChanged.connect(self._load_index)
        layout.addWidget(self.dialog_list, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.add_button = QPushButton("+ Диалог", panel)
        self.add_button.setObjectName("secondaryButton")
        self.delete_button = QPushButton("Удалить", panel)
        self.delete_button.setObjectName("dangerButton")
        for button in (self.add_button, self.delete_button):
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            buttons.addWidget(button)
        layout.addLayout(buttons)

        self.add_button.clicked.connect(self.add_dialog)
        self.delete_button.clicked.connect(self.remove_dialog)
        return panel

    # ------------------------------------------------------------------
    # Центральная колонка
    # ------------------------------------------------------------------

    def _build_center(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        settings_card = QFrame(panel)
        settings_card.setObjectName("card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(8)
        heading = QLabel("Собеседник и условия показа", settings_card)
        heading.setObjectName("cardTitle")
        settings_layout.addWidget(heading)

        form = QFormLayout()
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.npc_edit = PaletteComboBox(
            "npcs",
            self.workspace,
            settings_card,
            placeholder="ID профиля NPC-собеседника",
        )
        self.npc_edit.currentTextChanged.connect(self._on_npc_changed)
        form.addRow("Собеседник NPC", self.npc_edit)
        settings_layout.addLayout(form)

        self.conditions = ConditionListWidget(
            settings_card, workspace=self.workspace
        )
        self.conditions.changed.connect(self._on_conditions_changed)
        conditions_caption = QLabel("Условия показа диалога", settings_card)
        conditions_caption.setObjectName("fieldCaption")
        settings_layout.addWidget(conditions_caption)
        settings_layout.addWidget(self.conditions)
        layout.addWidget(settings_card)

        tree_card = QFrame(panel)
        tree_card.setObjectName("card")
        tree_layout = QVBoxLayout(tree_card)
        tree_layout.setContentsMargins(14, 12, 14, 12)
        tree_layout.setSpacing(8)
        tree_heading = QLabel("Дерево реплик", tree_card)
        tree_heading.setObjectName("cardTitle")
        tree_layout.addWidget(tree_heading)
        self.tree = PhraseTreeWidget(tree_card, workspace=self.workspace)
        self.tree.changed.connect(self.changed)
        tree_layout.addWidget(self.tree)
        layout.addWidget(tree_card, 1)
        return panel

    # ------------------------------------------------------------------
    # Данные
    # ------------------------------------------------------------------

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Подключает новую рабочую зону."""
        self.workspace = workspace
        self._current = None
        self.refresh()

    def refresh(self, select_row: int | None = None) -> None:
        """Перечитывает список свободных диалогов."""
        row = self.dialog_list.currentRow() if select_row is None else select_row
        self._loading = True
        try:
            self.dialog_list.clear()
            for dialog in self.workspace.free_dialogs:
                label = (
                    (dialog.phrases[0].text_ru if dialog.phrases else "")
                    or dialog.id
                )
                speaker = dialog.npc_id or "без NPC"
                self.dialog_list.addItem(f"{label}  ·  {speaker}")
            if self.dialog_list.count():
                row = max(0, min(row, self.dialog_list.count() - 1))
                self.dialog_list.setCurrentRow(row)
            else:
                row = -1
        finally:
            self._loading = False
        self._load_index(row)

    def _load_index(self, row: int) -> None:
        """Загружает выбранный диалог в центральную панель."""
        if self._loading:
            return
        if not 0 <= row < len(self.workspace.free_dialogs):
            self._current = None
            self._loading = True
            try:
                self.npc_edit.set_value("")
                self.conditions.set_items([])
                self.tree.set_phrases([])
                self.npc_edit.setEnabled(False)
                self.conditions.setEnabled(False)
                self.tree.setEnabled(False)
            finally:
                self._loading = False
            return
        dialog = self.workspace.free_dialogs[row]
        self._current = dialog
        self._loading = True
        try:
            self.npc_edit.setEnabled(True)
            self.conditions.setEnabled(True)
            self.tree.setEnabled(True)
            self.npc_edit.set_value(dialog.npc_id)
            self.conditions.set_items(
                [dict(item) for item in dialog.preconditions]
            )
            self.tree.set_dialog(dialog)
        finally:
            self._loading = False

    def _on_npc_changed(self, text: str) -> None:
        if self._loading or self._current is None:
            return
        self._current.npc_id = str(text or "").strip()
        row = self.dialog_list.currentRow()
        if 0 <= row < self.dialog_list.count():
            label = (
                (self._current.phrases[0].text_ru if self._current.phrases else "")
                or self._current.id
            )
            self.dialog_list.item(row).setText(
                f"{label}  ·  {self._current.npc_id or 'без NPC'}"
            )
        self.changed.emit()

    def _on_conditions_changed(self) -> None:
        if self._loading or self._current is None:
            return
        self._current.preconditions = self.conditions.items()
        self.changed.emit()

    # ------------------------------------------------------------------
    # Операции
    # ------------------------------------------------------------------

    def add_dialog(self) -> DialogDraft:
        """Создаёт свободный диалог и выбирает его в списке."""
        dialog = self.workspace.add_free_dialog()
        self.refresh(select_row=len(self.workspace.free_dialogs) - 1)
        self.changed.emit()
        return dialog

    def add_free_dialog(self) -> DialogDraft:
        """Псевдоним :meth:`add_dialog` для внешних интеграций."""
        return self.add_dialog()

    def remove_free_dialog(self) -> bool:
        """Псевдоним :meth:`remove_dialog` для внешних интеграций."""
        return self.remove_dialog()

    def remove_dialog(self) -> bool:
        """Удаляет выбранный свободный диалог."""
        row = self.dialog_list.currentRow()
        if not 0 <= row < len(self.workspace.free_dialogs):
            return False
        del self.workspace.free_dialogs[row]
        self.refresh(select_row=min(row, len(self.workspace.free_dialogs) - 1))
        self.changed.emit()
        return True


__all__ = ["FreeDialogsWidget"]
