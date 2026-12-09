"""Вкладка «Свободные диалоги»: диалоги NPC без привязки к квесту.

``FreeDialogsWidget`` поддерживает четыре режима (``DIALOG_MODES``), лимит
``max_completions`` для повторяемых сценариев и очистку инфопоршней при
удалении диалога.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import DialogDraft, WorkspaceProject
from qt_studio.core.quest_deletion import (
    collect_dialog_own_infos,
    collect_quest_own_infos,
)
from qt_studio.ui.widgets.phrase_tree import PhraseTreeWidget
from qt_studio.ui.widgets.rule_rows import ConditionListWidget, PaletteComboBox

DIALOG_MODES = (
    ("repeatable", "Многоразовый диалог без КПК"),
    ("one_time", "Одноразовый диалог без КПК"),
    ("side_task_once", "Одноразовое побочное задание в КПК"),
    ("side_task_repeatable", "Повторяемое побочное задание в КПК"),
)

TASK_MODES = {"side_task_once", "side_task_repeatable"}

#: Режимы, в которых доступен лимит выполнений (N сдач).
REPEATABLE_MODES = {"repeatable", "side_task_repeatable"}

HINT_TEXT = (
    "Здесь создаются разговоры о лоре, торговля/обмен и лёгкие побочные "
    "активности (поиск предметов, заказы торговцев — с записью в КПК или "
    "без неё). Для больших сюжетных глав с цепочкой этапов используйте "
    "вкладку \"Квесты\"."
)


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
        self.right_panel = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(8)

        title = QLabel(
            "Свободные диалоги NPC — не привязаны ни к одному квесту",
            self,
        )
        title.setObjectName("cardTitle")
        root.addWidget(title)

        hint = QLabel(HINT_TEXT, self)
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

        self.splitter.addWidget(self._build_left())

        self.center_stack = QStackedWidget(self)
        self.placeholder = QLabel(
            "Нет свободных диалогов. Нажмите \"+ Диалог\" слева внизу",
            self.center_stack,
        )
        self.placeholder.setObjectName("mutedLabel")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.center_stack.addWidget(self.placeholder)

        self.center_scroll = QScrollArea(self.center_stack)
        self.center_scroll.setWidgetResizable(True)
        self.center_scroll.setFrameShape(QFrame.NoFrame)
        self.center_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.center_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.center_scroll.setWidget(self._build_center())
        self.center_stack.addWidget(self.center_scroll)
        self.splitter.addWidget(self.center_stack)

        self.right_holder = QWidget(self.splitter)
        right_layout = QVBoxLayout(self.right_holder)
        right_layout.setContentsMargins(8, 4, 0, 0)
        right_layout.setSpacing(0)
        self.right_holder.setMinimumWidth(300)
        self.splitter.addWidget(self.right_holder)
        self._install_right_panel()

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)

        self.refresh()

    # ------------------------------------------------------------------
    # Правая колонка (БД / Палитра / Сборка)
    # ------------------------------------------------------------------

    def _install_right_panel(self) -> None:
        """Создаёт правую панель, сохраняя её на месте при смене режима."""
        layout = self.right_holder.layout()
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                close = getattr(widget, "close_databases", None)
                if callable(close):
                    try:
                        close()
                    except Exception:  # noqa: BLE001
                        pass
                widget.setParent(None)
                widget.deleteLater()

        from qt_studio.ui.widgets.right_panel import RightStudioPanel

        self.right_panel = RightStudioPanel(self.workspace, self.right_holder)
        self.right_panel.setMinimumWidth(300)
        palette_signal = getattr(self.right_panel, "palette_changed", None)
        if palette_signal is not None:
            palette_signal.connect(self.refresh_combos)
        layout.addWidget(self.right_panel)

    def _task_context(self) -> str:
        """Контекстный ID побочной задачи текущего диалога."""
        if self._current is None:
            return ""
        mode = str(getattr(self._current, "mode", "repeatable") or "repeatable")
        if mode not in TASK_MODES:
            return ""
        return f"{self._current.id}_task"

    def refresh_combos(self, *_args) -> None:
        """Перечитывает палитру во всех полях свободных диалогов."""
        self.npc_edit.refresh_items()
        self.task_target_edit.refresh_items()
        self.conditions.refresh_combos()
        self.tree.refresh_combos()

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
        layout.setContentsMargins(0, 4, 8, 0)
        layout.setSpacing(8)

        settings_card = QFrame(panel)
        settings_card.setObjectName("card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(8)
        header = QHBoxLayout()
        heading = QLabel("Собеседник и режим диалога", settings_card)
        heading.setObjectName("cardTitle")
        header.addWidget(heading)
        header.addStretch(1)
        self.delete_dialog_button = QPushButton(
            "🗑 Удалить диалог", settings_card
        )
        self.delete_dialog_button.setObjectName("dangerButton")
        self.delete_dialog_button.setEnabled(False)
        header.addWidget(self.delete_dialog_button)
        settings_layout.addLayout(header)

        form = QFormLayout()
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.id_edit = QLineEdit(settings_card)
        self.id_edit.setPlaceholderText("Уникальный ID диалога")
        self.id_edit.textChanged.connect(self._on_id_changed)
        form.addRow("ID диалога", self.id_edit)

        self.mode_combo = QComboBox(settings_card)
        for value, label in DIALOG_MODES:
            self.mode_combo.addItem(label, value)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        form.addRow("Режим диалога", self.mode_combo)

        self.limit_spin = QSpinBox(settings_card)
        self.limit_spin.setRange(0, 99)
        self.limit_spin.setSpecialValueText("Бесконечно")
        self.limit_spin.setToolTip(
            "0 — без ограничений; N — максимум N выполнений/сдач."
        )
        self.limit_spin.valueChanged.connect(self._on_limit_changed)
        form.addRow("Лимит выполнений (0 = бесконечно):", self.limit_spin)

        self.npc_edit = PaletteComboBox(
            "npcs",
            self.workspace,
            settings_card,
            placeholder="ID профиля NPC-собеседника",
        )
        self.npc_edit.currentTextChanged.connect(self._on_npc_changed)
        form.addRow("Собеседник NPC", self.npc_edit)
        settings_layout.addLayout(form)

        self.task_box = QWidget(settings_card)
        task_form = QFormLayout(self.task_box)
        task_form.setContentsMargins(0, 0, 0, 0)
        task_form.setSpacing(8)
        task_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.task_title_edit = QLineEdit(self.task_box)
        self.task_title_edit.setPlaceholderText("Заголовок задачи в КПК")
        self.task_title_edit.textChanged.connect(self._on_task_changed)
        task_form.addRow("Заголовок задачи в КПК", self.task_title_edit)
        self.task_descr_edit = QPlainTextEdit(self.task_box)
        self.task_descr_edit.setPlaceholderText("Описание задачи в КПК")
        self.task_descr_edit.setMinimumHeight(64)
        self.task_descr_edit.setMaximumHeight(90)
        self.task_descr_edit.textChanged.connect(self._on_task_changed)
        task_form.addRow("Описание задачи", self.task_descr_edit)
        self.task_target_edit = PaletteComboBox(
            "smarts",
            self.workspace,
            self.task_box,
            placeholder="Необязательная метка на карте (пусто — без метки)",
        )
        self.task_target_edit.currentTextChanged.connect(self._on_task_changed)
        task_form.addRow("Цель/метка", self.task_target_edit)
        self.task_box.setVisible(False)
        settings_layout.addWidget(self.task_box)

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
        self.tree = PhraseTreeWidget(
            tree_card,
            workspace=self.workspace,
            task_id=self._task_context(),
        )
        self.tree.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.MinimumExpanding
        )
        self.tree.changed.connect(self._refresh_tree_layout)
        self.tree.changed.connect(self.changed)
        tree_layout.addWidget(self.tree, 1)
        layout.addWidget(tree_card)
        layout.addStretch(1)
        self.delete_dialog_button.clicked.connect(self.delete_current_dialog)
        return panel

    def _refresh_tree_layout(self) -> None:
        """Пересчитывает высоту дерева после добавления условий/действий."""
        self.tree.adjustSize()
        self.tree.updateGeometry()
        content = self.center_scroll.widget()
        if content is not None:
            content.adjustSize()
            content.updateGeometry()

    # ------------------------------------------------------------------
    # Данные
    # ------------------------------------------------------------------

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Подключает новую рабочую зону."""
        self.workspace = workspace
        self._current = None
        self.npc_edit.set_workspace(workspace)
        self.task_target_edit.set_workspace(workspace)
        self.conditions.set_workspace(workspace)
        self.tree.set_workspace(workspace)
        self._install_right_panel()
        self.refresh()

    @staticmethod
    def _dialog_label(dialog: DialogDraft) -> str:
        """Подпись диалога в списке: ID, первая реплика и собеседник."""
        first = ""
        if dialog.phrases:
            first = " ".join((dialog.phrases[0].text_ru or "").split())
        speaker = dialog.npc_id or "без NPC"
        return f"{dialog.id}  ·  {first or 'без текста'}  ·  {speaker}"

    def refresh(self, select_row: int | None = None) -> None:
        """Перечитывает список свободных диалогов."""
        row = self.dialog_list.currentRow() if select_row is None else select_row
        self._loading = True
        try:
            self.dialog_list.clear()
            for dialog in self.workspace.free_dialogs:
                self.dialog_list.addItem(self._dialog_label(dialog))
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
                self.id_edit.clear()
                self.npc_edit.set_value("")
                self.conditions.set_items([])
                self.tree.set_phrases([])
                self.mode_combo.setCurrentIndex(0)
                self.limit_spin.setValue(0)
                self.limit_spin.setVisible(False)
                self.task_title_edit.clear()
                self.task_descr_edit.clear()
                self.task_target_edit.set_value("")
                self.task_box.setVisible(False)
                self.tree.set_task_id("")
            finally:
                self._loading = False
            self.delete_dialog_button.setEnabled(False)
            self.center_stack.setCurrentWidget(self.placeholder)
            return
        dialog = self.workspace.free_dialogs[row]
        self._current = dialog
        self.delete_dialog_button.setEnabled(True)
        self._loading = True
        try:
            self.id_edit.setEnabled(True)
            self.npc_edit.setEnabled(True)
            self.conditions.setEnabled(True)
            self.tree.setEnabled(True)
            self.id_edit.setText(dialog.id)
            index = self.mode_combo.findData(dialog.mode or "repeatable")
            self.mode_combo.setCurrentIndex(index if index >= 0 else 0)
            self.npc_edit.set_value(dialog.npc_id)
            self.conditions.set_items(
                [dict(item) for item in dialog.preconditions]
            )
            self.limit_spin.setValue(max(0, int(dialog.max_completions or 0)))
            self._update_limit_visibility(dialog.mode)
            self.task_title_edit.setText(dialog.task_title_ru)
            self.task_descr_edit.setPlainText(dialog.task_descr_ru)
            self.task_target_edit.set_value(dialog.task_target_alias)
            self.task_box.setVisible(
                (dialog.mode or "repeatable") in TASK_MODES
            )
            self.tree.set_task_id(self._task_context())
            self.tree.set_dialog(dialog)
        finally:
            self._loading = False
        self.center_stack.setCurrentWidget(self.center_scroll)

    def _refresh_row_label(self) -> None:
        """Обновляет подпись текущей строки списка."""
        row = self.dialog_list.currentRow()
        if self._current is None or not 0 <= row < self.dialog_list.count():
            return
        self.dialog_list.item(row).setText(self._dialog_label(self._current))

    def _on_id_changed(self, text: str) -> None:
        if self._loading or self._current is None:
            return
        value = str(text or "").strip()
        if not value:
            return
        self._current.id = value
        self.tree.set_task_id(self._task_context())
        self._refresh_row_label()
        self.changed.emit()

    def _update_limit_visibility(self, mode: str | None = None) -> None:
        """Показывает лимит только для повторяемых режимов."""
        current = mode or (
            str(self.mode_combo.currentData() or "repeatable")
        )
        self.limit_spin.setVisible(current in REPEATABLE_MODES)

    def _on_mode_changed(self, *_args) -> None:
        if self._loading or self._current is None:
            return
        mode = str(self.mode_combo.currentData() or "repeatable")
        self._current.mode = mode
        if mode in {"one_time", "side_task_once"}:
            self._current.max_completions = 1
            self.limit_spin.setValue(1)
        self._update_limit_visibility(mode)
        self.task_box.setVisible(mode in TASK_MODES)
        self.tree.set_task_id(self._task_context())
        self.changed.emit()

    def _on_limit_changed(self, value: int) -> None:
        if self._loading or self._current is None:
            return
        self._current.max_completions = max(0, int(value))
        self.changed.emit()

    def _on_task_changed(self) -> None:
        if self._loading or self._current is None:
            return
        self._current.task_title_ru = self.task_title_edit.text().strip()
        self._current.task_descr_ru = self.task_descr_edit.toPlainText().strip()
        self._current.task_target_alias = self.task_target_edit.get_value()
        self.changed.emit()

    def _on_npc_changed(self, text: str) -> None:
        if self._loading or self._current is None:
            return
        self._current.npc_id = self.npc_edit.get_value()
        self._refresh_row_label()
        self.changed.emit()

    def _on_conditions_changed(self) -> None:
        if self._loading or self._current is None:
            return
        self._current.preconditions = self.conditions.items()
        self.changed.emit()

    # ------------------------------------------------------------------
    # Операции
    # ------------------------------------------------------------------

    def _info_used_elsewhere(self, info: str, exclude: DialogDraft) -> bool:
        """Проверяет, используется ли поршень другими квестами/диалогами."""
        for quest in self.workspace.quests:
            if info in collect_quest_own_infos(quest):
                return True
        for dialog in self.workspace.free_dialogs:
            if dialog is exclude:
                continue
            if info in collect_dialog_own_infos(dialog):
                return True
        return False

    def _cleanup_dialog_infos(self, dialog: DialogDraft) -> None:
        """Удаляет собственные неиспользуемые поршни диалога из Палитры."""
        removable = {
            info
            for info in collect_dialog_own_infos(dialog)
            if info and not self._info_used_elsewhere(info, dialog)
        }
        if not removable:
            return
        self.workspace.info_portions[:] = [
            info
            for info in self.workspace.info_portions
            if info not in removable
        ]
        palette_infos = self.workspace.palette.get("info_portions")
        if isinstance(palette_infos, list):
            self.workspace.palette["info_portions"] = [
                record
                for record in palette_infos
                if not (
                    isinstance(record, dict)
                    and str(record.get("id") or "") in removable
                )
            ]

    def delete_current_dialog(self) -> bool:
        """Спрашивает подтверждение и удаляет текущий свободный диалог."""
        row = self.dialog_list.currentRow()
        if not 0 <= row < len(self.workspace.free_dialogs):
            return False
        dialog = self.workspace.free_dialogs[row]
        title = dialog.id
        if dialog.phrases and dialog.phrases[0].text_ru.strip():
            title = dialog.phrases[0].text_ru.strip()
        answer = QMessageBox.question(
            self,
            "Удаление свободного диалога",
            f"Удалить свободный диалог «{title}»?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return False
        return self._delete_dialog_at(row)

    def _delete_dialog_at(self, row: int) -> bool:
        if not 0 <= row < len(self.workspace.free_dialogs):
            return False
        dialog = self.workspace.free_dialogs[row]
        self._cleanup_dialog_infos(dialog)
        del self.workspace.free_dialogs[row]
        self.refresh(select_row=min(row, len(self.workspace.free_dialogs) - 1))
        self.changed.emit()
        panel = getattr(self, "right_panel", None)
        palette = getattr(panel, "palette_panel", None)
        if palette is not None:
            palette.refresh()
        return True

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
        return self._delete_dialog_at(row)


__all__ = ["DIALOG_MODES", "FreeDialogsWidget"]
