"""Формы настроек квеста, взятия и этапа."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from qt_studio.models import (
    DialogDraft,
    PhraseNode,
    QuestDraft,
    StageDraft,
    WorkspaceProject,
)
from qt_studio.widgets.eng_text import EngTextField
from qt_studio.widgets.phrase_tree import PhraseTreeWidget
from qt_studio.widgets.rule_rows import (
    ActionListWidget,
    ConditionListWidget,
    PaletteComboBox,
)


def _make_card(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
    """Создаёт визуальную карточку и возвращает её тело."""
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 14)
    layout.setSpacing(8)

    heading = QLabel(title, frame)
    heading.setObjectName("cardTitle")
    layout.addWidget(heading)
    if hint:
        caption = QLabel(hint, frame)
        caption.setObjectName("mutedLabel")
        caption.setWordWrap(True)
        layout.addWidget(caption)
    return frame, layout


def _line(parent: QWidget, value: str = "", placeholder: str = "") -> QLineEdit:
    edit = QLineEdit(parent)
    edit.setText(value or "")
    edit.setPlaceholderText(placeholder)
    edit.setClearButtonEnabled(True)
    return edit


class SettingsForm(QWidget):
    """Настройки квеста: КПК, квестодатель, награда и режимы."""

    changed = Signal()

    def __init__(
        self,
        quest: QuestDraft,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
    ) -> None:
        super().__init__(parent)
        self.quest = quest
        self._workspace = workspace
        self._last_giver = quest.giver_npc

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        card, body = _make_card(
            "⚙ Настройки квеста",
            "Название и описание видны в КПК. Награда выдаётся при завершении.",
        )
        form = QFormLayout()
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.title_edit = _line(card, quest.title_ru, "Название квеста")
        self.title_en_field = EngTextField(
            quest.title_en,
            card,
            placeholder="English quest title (optional)",
        )
        self.title_en_edit = self.title_en_field.edit
        self.descr_edit = QPlainTextEdit(card)
        self.descr_edit.setPlainText(quest.descr_ru)
        self.descr_edit.setPlaceholderText("Описание задания в КПК...")
        self.descr_edit.setFixedHeight(96)
        self.descr_en_field = EngTextField(
            quest.descr_en,
            card,
            multiline=True,
            placeholder="English quest description (optional)",
        )
        self.descr_en_edit = self.descr_en_field.edit
        self.giver_edit = PaletteComboBox(
            "npcs",
            self._workspace,
            card,
            value=quest.giver_npc,
            placeholder="specific_character / story id квестодателя",
        )

        self.money_spin = QSpinBox(card)
        self.money_spin.setRange(0, 1_000_000_000)
        self.money_spin.setValue(max(0, quest.reward_money))
        self.money_spin.setSuffix(" RU")

        self.item_edit = PaletteComboBox(
            "items",
            self._workspace,
            card,
            value=quest.reward_item,
            placeholder="Секция предмета, например wpn_vssk",
        )
        self.item_count = QSpinBox(card)
        self.item_count.setRange(1, 10_000)
        self.item_count.setValue(max(1, quest.reward_item_count))

        reward_row = QWidget(card)
        reward_layout = QHBoxLayout(reward_row)
        reward_layout.setContentsMargins(0, 0, 0, 0)
        reward_layout.setSpacing(6)
        reward_layout.addWidget(self.item_edit, 1)
        reward_layout.addWidget(QLabel("×", reward_row))
        reward_layout.addWidget(self.item_count)

        self.story_check = QCheckBox("Сюжетный / одноразовый", card)
        self.story_check.setChecked(quest.is_storyline)
        self.warfare_check = QCheckBox("Только Warfare", card)
        self.warfare_check.setChecked(quest.requires_warfare)

        form.addRow("Название", self.title_edit)
        form.addRow("", self.title_en_field)
        form.addRow("Описание в КПК", self.descr_edit)
        form.addRow("", self.descr_en_field)
        form.addRow("Квестодатель", self.giver_edit)
        form.addRow("Награда: деньги", self.money_spin)
        form.addRow("Награда: предмет", reward_row)
        reward_hint = QLabel(
            'Награда выдаётся автоматически при срабатывании "Завершить квест"',
            card,
        )
        reward_hint.setObjectName("mutedLabel")
        reward_hint.setWordWrap(True)
        form.addRow("", reward_hint)
        form.addRow("", self.story_check)
        form.addRow("", self.warfare_check)
        body.addLayout(form)
        root.addWidget(card)

        # Цепочка сюжета: доступность после другого квеста и поршень завершения.
        chain_card, chain_body = _make_card(
            "Цепочка сюжета",
            "Выберите, после какого квеста доступен этот квест. Условие "
            "HasInfo автоматически добавляется в корневую реплику взятия.",
        )
        chain_form = QFormLayout()
        chain_form.setSpacing(8)
        chain_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.available_after_combo = QComboBox(chain_card)
        self.available_after_combo.addItem("Сразу с начала игры", "")
        self._quest_options: list[tuple[str, str]] = []
        for other in (self._workspace.quests if self._workspace else []):
            if other is quest:
                continue
            self.available_after_combo.addItem(
                other.title_ru or other.id, other.id
            )
            self._quest_options.append((other.id, other.effective_complete_info()))
        self.after_quest_combo = self.available_after_combo
        self._select_available_quest(quest.available_info)
        self.complete_info_edit = PaletteComboBox(
            "info_portions",
            self._workspace,
            chain_card,
            value=quest.effective_complete_info(),
            placeholder="Поршень завершения квеста",
        )
        self.complete_info_edit.setToolTip(
            "Инфопоршень, выдаваемый при завершении квеста."
        )
        self.complete_info_combo = self.complete_info_edit
        self.available_after = self.available_after_combo
        chain_form.addRow("Доступен после квеста", self.available_after_combo)
        chain_form.addRow(
            "Поршень завершения (complete_info)", self.complete_info_edit
        )
        chain_body.addLayout(chain_form)
        root.addWidget(chain_card)

        events_card, events_body = _make_card(
            "События при старте / завершении квеста",
            "Действия уровня квеста: старт, награда и провал/отмена.",
        )
        self.on_init_actions = ActionListWidget(
            events_card, workspace=self._workspace
        )
        self.on_init_actions.set_items(
            [dict(item) for item in quest.on_init_actions]
        )
        self.on_complete_actions = ActionListWidget(
            events_card, workspace=self._workspace
        )
        self.on_complete_actions.set_items(
            [dict(item) for item in quest.on_complete_actions]
        )
        self.on_fail_actions = ActionListWidget(
            events_card, workspace=self._workspace
        )
        self.on_fail_actions.set_items(
            [dict(item) for item in quest.on_fail_actions]
        )
        for title, widget in (
            ("При старте (on_init_actions)", self.on_init_actions),
            ("При завершении (on_complete_actions)", self.on_complete_actions),
            ("При провале (on_fail_actions)", self.on_fail_actions),
        ):
            caption = QLabel(title, events_card)
            caption.setObjectName("fieldCaption")
            events_body.addWidget(caption)
            events_body.addWidget(widget)
        root.addWidget(events_card)
        root.addStretch(1)

        self.title_edit.textChanged.connect(self._sync)
        self.title_en_field.changed.connect(self._sync)
        self.descr_edit.textChanged.connect(self._sync)
        self.descr_en_field.changed.connect(self._sync)
        self.giver_edit.currentTextChanged.connect(self._sync)
        self.money_spin.valueChanged.connect(self._sync)
        self.item_edit.currentTextChanged.connect(self._sync)
        self.item_count.valueChanged.connect(self._sync)
        self.story_check.toggled.connect(self._sync)
        self.warfare_check.toggled.connect(self._sync)
        self.available_after_combo.currentIndexChanged.connect(
            self._on_available_after_changed
        )
        self.complete_info_edit.currentTextChanged.connect(self._sync)
        self.on_init_actions.changed.connect(self._sync)
        self.on_complete_actions.changed.connect(self._sync)
        self.on_fail_actions.changed.connect(self._sync)

    def _select_available_quest(self, available_info: str) -> None:
        """Выбирает в списке квест, чей ``complete_info`` совпал с условием."""
        target = str(available_info or "").strip()
        index = 0
        if target:
            for position, (_quest_id, info) in enumerate(
                self._quest_options, start=1
            ):
                if info == target:
                    index = position
                    break
        self.available_after_combo.blockSignals(True)
        try:
            self.available_after_combo.setCurrentIndex(index)
        finally:
            self.available_after_combo.blockSignals(False)

    def _on_available_after_changed(self, index: int) -> None:
        """Связывает квест с выбранным предшественником через ``HasInfo``."""
        previous_info = self.quest.available_info
        if index <= 0:
            self.quest.available_info = ""
            info = ""
        else:
            info = self._quest_options[index - 1][1]
            self.quest.available_info = info
            if self.quest.take_dialog.phrases:
                root = self.quest.take_dialog.phrases[0]
                if not any(
                    str(item.get("type") or "") == "has_info"
                    and str(item.get("info") or "") == info
                    for item in root.conditions
                ):
                    root.conditions.append({"type": "has_info", "info": info})
        if previous_info and previous_info != info:
            for dialog in [self.quest.take_dialog]:
                for phrase in dialog.phrases:
                    phrase.conditions = [
                        item
                        for item in phrase.conditions
                        if not (
                            str(item.get("type") or "") == "has_info"
                            and str(item.get("info") or "") == previous_info
                        )
                    ]
        self._sync()

    def _sync(self, *_args) -> None:
        new_giver = self.giver_edit.get_value()
        if new_giver != self._last_giver:
            dialogs = [self.quest.take_dialog]
            for stage in self.quest.stages:
                dialogs.extend(stage.dialogs)
            for dialog in dialogs:
                if not dialog.npc_id or dialog.npc_id == self._last_giver:
                    dialog.npc_id = new_giver
            self._last_giver = new_giver
        self.quest.title_ru = self.title_edit.text()
        self.quest.title_en = self.title_en_field.text()
        self.quest.descr_ru = self.descr_edit.toPlainText()
        self.quest.descr_en = self.descr_en_field.text()
        self.quest.giver_npc = new_giver
        self.quest.reward_money = self.money_spin.value()
        self.quest.reward_item = self.item_edit.get_value()
        self.quest.reward_item_count = self.item_count.value()
        self.quest.is_storyline = self.story_check.isChecked()
        self.quest.requires_warfare = self.warfare_check.isChecked()
        self.quest.complete_info = self.complete_info_edit.get_value().strip()
        self.quest.on_init_actions = self.on_init_actions.items()
        self.quest.on_complete_actions = self.on_complete_actions.items()
        self.quest.on_fail_actions = self.on_fail_actions.items()
        self.changed.emit()


class TakeForm(QWidget):
    """Блок 0: диалог взятия квеста без событий старта."""

    changed = Signal()

    def __init__(
        self,
        quest: QuestDraft,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
    ) -> None:
        super().__init__(parent)
        self.quest = quest
        self._workspace = workspace

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        card, body = _make_card(
            "0. Взятие квеста (до старта в КПК)",
            "Первая реплика принадлежит Игроку, ответ — NPC. "
            "Действие give_task добавляется автоматически.",
        )
        self.tree = PhraseTreeWidget(card, workspace=self._workspace)
        self.tree.set_dialog(quest.take_dialog)
        body.addWidget(self.tree)
        root.addWidget(card)
        root.addStretch(1)

        self.tree.changed.connect(self.changed)


class StageForm(QWidget):
    """Форма этапа: задача, старт, диалоги и условие перехода."""

    changed = Signal()

    def __init__(
        self,
        stage: StageDraft,
        default_npc: str = "",
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
    ) -> None:
        super().__init__(parent)
        self.stage = stage
        self.default_npc = default_npc
        self._workspace = workspace
        self._dialog_trees: list[PhraseTreeWidget] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # 1. Задача в КПК и метка на карте.
        task_card, task_body = _make_card(
            "Задача в КПК и метка на карте",
            "target_alias — имя смарта, NPC или предмета для маркера цели.",
        )
        task_form = QFormLayout()
        task_form.setSpacing(8)
        task_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.title_edit = _line(task_card, stage.title_ru, "Заголовок этапа")
        self.title_en_field = EngTextField(
            stage.title_en,
            task_card,
            placeholder="English stage title (optional)",
        )
        self.title_en_edit = self.title_en_field.edit
        self.descr_edit = QPlainTextEdit(task_card)
        self.descr_edit.setPlainText(stage.descr_ru)
        self.descr_edit.setPlaceholderText("Что игрок должен сделать на этапе...")
        self.descr_edit.setFixedHeight(84)
        self.descr_en_field = EngTextField(
            stage.descr_en,
            task_card,
            multiline=True,
            placeholder="English stage description (optional)",
        )
        self.descr_en_edit = self.descr_en_field.edit
        self.target_edit = PaletteComboBox(
            "all_targets",
            self._workspace,
            task_card,
            value=stage.target_alias,
            placeholder="Например: zat_b7 или story id NPC",
        )
        task_form.addRow("Заголовок", self.title_edit)
        task_form.addRow("", self.title_en_field)
        task_form.addRow("Описание", self.descr_edit)
        task_form.addRow("", self.descr_en_field)
        task_form.addRow("Цель / метка", self.target_edit)
        task_body.addLayout(task_form)
        root.addWidget(task_card)

        # 2. События на старте этапа.
        start_card, start_body = _make_card(
            "События при старте этапа",
            "Действия выполняются один раз при входе в этап.",
        )
        self.start_actions = ActionListWidget(
            start_card, workspace=self._workspace
        )
        self.start_actions.set_items([dict(item) for item in stage.start_actions])
        start_body.addWidget(self.start_actions)
        root.addWidget(start_card)

        # 3. Диалоги во время этапа.
        dialogs_card, dialogs_body = _make_card(
            "Диалоги во время этапа",
            "Каждый диалог — отдельная вкладка с собственным деревом реплик.",
        )
        header = QHBoxLayout()
        header.addStretch(1)
        self.delete_dialog_button = QPushButton("Удалить", dialogs_card)
        self.delete_dialog_button.setObjectName("dangerButton")
        self.delete_dialog_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        self.delete_dialog_button.setToolTip("Удалить выбранный диалог этапа")
        header.addWidget(self.delete_dialog_button)
        self.add_dialog_button = QPushButton("+ Диалог", dialogs_card)
        self.add_dialog_button.setObjectName("secondaryButton")
        self.add_dialog_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        self.add_dialog_button.setToolTip("Добавить диалог этапа")
        header.addWidget(self.add_dialog_button)
        dialogs_body.addLayout(header)
        self.dialog_tabs = QTabWidget(dialogs_card)
        self.dialog_tabs.setObjectName("dialogTabs")
        self.dialog_tabs.setDocumentMode(True)
        dialogs_body.addWidget(self.dialog_tabs)
        root.addWidget(dialogs_card)

        # 4. Провальные условия.
        fail_card, fail_body = _make_card(
            "Условия провала этапа",
            "Необязательно: при истинности этап завершится неудачей.",
        )
        self.fail_conditions = ConditionListWidget(
            fail_card, workspace=self._workspace
        )
        self.fail_conditions.set_items(
            [dict(item) for item in stage.fail_conditions]
        )
        fail_body.addWidget(self.fail_conditions)
        root.addWidget(fail_card)

        # 5. Условие перехода (Warfare-захват — обычный пункт списка).
        transition_card, transition_body = _make_card(
            "Условие перехода на следующий этап",
            "Все условия должны быть истинны. Пустой список — переход без проверки. "
            "Захват смарта (Warfare) добавляется отдельным пунктом списка.",
        )
        self.transition_conditions = ConditionListWidget(
            transition_card, workspace=self._workspace
        )
        transition_items = [
            dict(item) for item in stage.transition_conditions
        ]
        if stage.warfare_capture:
            capture_item = dict(stage.warfare_capture)
            capture_item["type"] = "warfare_capture"
            transition_items.append(capture_item)
        self.transition_conditions.set_items(transition_items)
        transition_body.addWidget(self.transition_conditions)
        root.addWidget(transition_card)
        root.addStretch(1)

        self.title_edit.textChanged.connect(self._sync)
        self.title_en_field.changed.connect(self._sync)
        self.descr_edit.textChanged.connect(self._sync)
        self.descr_en_field.changed.connect(self._sync)
        self.target_edit.currentTextChanged.connect(self._sync)
        self.start_actions.changed.connect(self._sync)
        self.transition_conditions.changed.connect(self._sync)
        self.fail_conditions.changed.connect(self._sync)
        self.add_dialog_button.clicked.connect(self.add_dialog)
        self.delete_dialog_button.clicked.connect(self.remove_dialog)

        self._build_dialog_tabs()

    def _sync(self, *_args) -> None:
        self.stage.title_ru = self.title_edit.text()
        self.stage.title_en = self.title_en_field.text()
        self.stage.descr_ru = self.descr_edit.toPlainText()
        self.stage.descr_en = self.descr_en_field.text()
        self.stage.target_alias = self.target_edit.get_value()
        self.stage.start_actions = self.start_actions.items()
        self.stage.fail_conditions = self.fail_conditions.items()

        transitions: list[dict] = []
        capture: dict | None = None
        capture_fields = {
            "type",
            "smart_alias",
            "enemy_squad_alias",
            "ally_squad_alias",
            "ally_count",
        }
        for item in self.transition_conditions.items():
            if item.get("type") != "warfare_capture":
                transitions.append(item)
                continue
            smart = str(item.get("smart_alias") or "").strip()
            enemy = str(item.get("enemy_squad_alias") or "").strip()
            if not smart or not enemy:
                continue
            try:
                ally_count = max(0, int(item.get("ally_count") or 0))
            except (TypeError, ValueError):
                ally_count = 0
            capture = {
                "smart_alias": smart,
                "enemy_squad_alias": enemy,
                "ally_count": ally_count,
            }
            ally = str(item.get("ally_squad_alias") or "").strip()
            if ally:
                capture["ally_squad_alias"] = ally
            capture.update(
                {
                    key: value
                    for key, value in item.items()
                    if key not in capture_fields
                }
            )
        self.stage.transition_conditions = transitions
        self.stage.warfare_capture = capture
        self.changed.emit()

    def _build_dialog_tabs(self) -> None:
        """Пересоздаёт вкладки диалогов (только при структурном изменении)."""
        while self.dialog_tabs.count():
            page = self.dialog_tabs.widget(0)
            self.dialog_tabs.removeTab(0)
            if page is not None:
                page.deleteLater()
        self._dialog_trees = []

        for index, dialog in enumerate(self.stage.dialogs, start=1):
            page = QWidget(self.dialog_tabs)
            layout = QVBoxLayout(page)
            layout.setContentsMargins(8, 8, 8, 8)
            layout.setSpacing(6)

            npc_row = QHBoxLayout()
            npc_row.addWidget(QLabel("Собеседник NPC", page))
            npc_edit = PaletteComboBox(
                "npcs",
                self._workspace,
                page,
                value=dialog.npc_id,
                placeholder="ID профиля NPC; пусто — квестодатель",
            )
            npc_edit.currentTextChanged.connect(
                lambda _text, current=dialog, combo=npc_edit: (
                    self._on_npc_changed(current, combo.get_value())
                )
            )
            npc_row.addWidget(npc_edit, 1)
            layout.addLayout(npc_row)

            tree = PhraseTreeWidget(page, workspace=self._workspace)
            tree.set_dialog(dialog)
            tree.changed.connect(self.changed)
            layout.addWidget(tree)
            self._dialog_trees.append(tree)
            self.dialog_tabs.addTab(page, f"Диалог {index}")

    def _on_npc_changed(self, dialog: DialogDraft, text: str) -> None:
        dialog.npc_id = text.strip()
        self.changed.emit()

    def add_dialog(self) -> None:
        """Добавляет новый диалог этапа с одной стартовой репликой."""
        used = {dialog.id for dialog in self.stage.dialogs}
        index = len(self.stage.dialogs) + 1
        dialog_id = f"{self.stage.id}_dialog{index}"
        while dialog_id in used:
            index += 1
            dialog_id = f"{self.stage.id}_dialog{index}"
        dialog = DialogDraft(
            id=dialog_id,
            npc_id=self.default_npc,
            phrases=[
                PhraseNode(
                    id="p0",
                    speaker="actor",
                    text_ru="Новый диалог этапа",
                )
            ],
        )
        self.stage.dialogs.append(dialog)
        self._build_dialog_tabs()
        self.dialog_tabs.setCurrentIndex(self.dialog_tabs.count() - 1)
        self.changed.emit()

    def remove_dialog(self) -> None:
        """Удаляет текущий диалог этапа, если он существует."""
        index = self.dialog_tabs.currentIndex()
        if not 0 <= index < len(self.stage.dialogs):
            return
        del self.stage.dialogs[index]
        self._build_dialog_tabs()
        if self.dialog_tabs.count():
            self.dialog_tabs.setCurrentIndex(
                min(index, self.dialog_tabs.count() - 1)
            )
        self.changed.emit()


__all__ = ["SettingsForm", "StageForm", "TakeForm"]
