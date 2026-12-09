"""Вкладка «Палитра и Поршни»: сохранённые ассеты и инфопоршни проекта.

``PalettePanel`` ведёт четыре секции палитры (смарты, NPC, отряды, предметы),
создаёт кастомные сущности со значком ``★`` и управляет списком инфопоршней.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import (
    PALETTE_CATEGORIES,
    PALETTE_CATEGORY_LABELS,
    WorkspaceProject,
)
from qt_studio.ui.widgets.completion import CompletionHub, get_completion_hub


class PalettePanel(QWidget):
    """Четыре секции палитры и отдельный список инфопоршней."""

    changed = Signal()
    palette_changed = Signal()

    def __init__(
        self,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
        hub: CompletionHub | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.hub = hub or get_completion_hub()
        self.lists: dict[str, QListWidget] = {}
        self.list_widgets: dict[str, QListWidget] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll, 1)

        content = QWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        scroll.setWidget(content)

        title = QLabel("Палитра и инфопоршни", content)
        title.setObjectName("cardTitle")
        layout.addWidget(title)
        hint = QLabel(
            "Элементы палитры попадают в автодополнение полей ID. "
            "Инфопоршни — в поля условий и действий.",
            content,
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        custom_row = QHBoxLayout()
        custom_row.setSpacing(6)
        self.add_custom_npc_button = QPushButton("+ Кастомный NPC", content)
        self.add_custom_squad_button = QPushButton(
            "+ Кастомный отряд", content
        )
        for button in (
            self.add_custom_npc_button,
            self.add_custom_squad_button,
        ):
            button.setObjectName("secondaryButton")
            button.setSizePolicy(
                QSizePolicy.MinimumExpanding, QSizePolicy.Fixed
            )
            custom_row.addWidget(button, 1)
        layout.addLayout(custom_row)
        self.custom_npc_button = self.add_custom_npc_button
        self.custom_squad_button = self.add_custom_squad_button

        for category in PALETTE_CATEGORIES:
            card = QFrame(content)
            card.setObjectName("innerCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 7, 8, 8)
            card_layout.setSpacing(4)
            heading = QLabel(PALETTE_CATEGORY_LABELS[category], card)
            heading.setObjectName("cardTitle")
            card_layout.addWidget(heading)
            list_widget = QListWidget(card)
            list_widget.setObjectName(f"palette_{category}")
            list_widget.setMinimumHeight(58)
            list_widget.setMaximumHeight(110)
            card_layout.addWidget(list_widget)
            self.lists[category] = list_widget
            self.list_widgets[category] = list_widget
            layout.addWidget(card)

        info_card = QFrame(content)
        info_card.setObjectName("innerCard")
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(8, 7, 8, 8)
        info_layout.setSpacing(5)
        info_heading = QLabel("Инфопоршни проекта", info_card)
        info_heading.setObjectName("cardTitle")
        info_layout.addWidget(info_heading)

        info_row = QHBoxLayout()
        info_row.setSpacing(5)
        self.info_edit = QLineEdit(info_card)
        self.info_edit.setPlaceholderText("Имя инфопоршня, например quest_started")
        self.info_edit.setClearButtonEnabled(True)
        self.add_info_button = QPushButton("+ Поршень", info_card)
        self.add_info_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        info_row.addWidget(self.info_edit, 1)
        info_row.addWidget(self.add_info_button)
        info_layout.addLayout(info_row)

        self.info_list = QListWidget(info_card)
        self.info_list.setObjectName("infoPortions")
        self.info_list.setMinimumHeight(90)
        info_layout.addWidget(self.info_list)
        layout.addWidget(info_card)
        layout.addStretch(1)

        self.add_info_button.clicked.connect(self.add_info)
        self.info_edit.returnPressed.connect(self.add_info)
        self.add_custom_npc_button.clicked.connect(self.create_custom_npc)
        self.add_custom_squad_button.clicked.connect(self.create_custom_squad)
        self.category_lists = self.lists
        # Понятные псевдонимы для тестов и внешних интеграций.
        self.add_info_btn = self.add_info_button
        self.info_input = self.info_edit
        self.refresh()

    # ------------------------------------------------------------------
    # Обновление
    # ------------------------------------------------------------------

    def _make_row(
        self, text: str, on_remove
    ) -> tuple[QWidget, QLabel]:
        """Создаёт строку списка с подписью и кнопкой удаления."""
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(8, 4, 8, 4)
        row_layout.setSpacing(6)
        label = QLabel(text, row)
        label.setToolTip(text)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        remove = QPushButton("X", row)
        remove.setObjectName("dangerSmallBtn")
        remove.setFixedSize(28, 28)
        remove.setToolTip("Удалить из палитры")
        remove.clicked.connect(on_remove)
        row_layout.addWidget(label, 1, Qt.AlignVCenter)
        row_layout.addWidget(remove, 0, Qt.AlignVCenter)
        return row, label

    def _fill_category(self, category: str) -> None:
        list_widget = self.lists[category]
        list_widget.clear()
        records = list(self.workspace.palette.get(category, []))
        for index, record in enumerate(records):
            item_id = str(record.get("id") or "")
            label = str(record.get("label") or item_id)
            text = f"{label} ({item_id})"
            item = QListWidgetItem(text, list_widget)
            item.setData(Qt.UserRole, dict(record))
            item.setToolTip(text)
            row, _label = self._make_row(
                text,
                lambda _checked=False, cat=category, idx=index: (
                    self.remove_palette_item(cat, idx)
                ),
            )
            item.setSizeHint(
                QSize(0, max(42, row.sizeHint().height() + 10))
            )
            list_widget.setItemWidget(item, row)

    def refresh(self) -> None:
        """Перерисовывает палитру и инфопоршни из рабочей зоны."""
        self.workspace.sync_custom_palette()
        for category in PALETTE_CATEGORIES:
            self._fill_category(category)
        self.info_list.clear()
        for index, info in enumerate(list(self.workspace.info_portions)):
            item = QListWidgetItem(info, self.info_list)
            item.setData(Qt.UserRole, info)
            row, _label = self._make_row(
                info,
                lambda _checked=False, idx=index: self.remove_info(idx),
            )
            item.setSizeHint(
                QSize(0, max(42, row.sizeHint().height() + 10))
            )
            self.info_list.setItemWidget(item, row)

    # ------------------------------------------------------------------
    # Палитра
    # ------------------------------------------------------------------

    def add_palette_item(
        self, category: str, item_id: str, label: str = ""
    ) -> bool:
        """Добавляет запись в палитру и обновляет подсказки."""
        added = self.workspace.add_to_palette(category, item_id, label)
        if added:
            self.refresh()
            self.hub.refresh()
            self.changed.emit()
            self.palette_changed.emit()
        return added

    def remove_palette_item(self, category: str, index: int) -> bool:
        """Удаляет запись палитры; кастомная сущность удаляется следом."""
        removed = self.workspace.remove_from_palette(category, index)
        if removed:
            self.refresh()
            self.hub.refresh()
            self.changed.emit()
            self.palette_changed.emit()
        return removed

    # ------------------------------------------------------------------
    # Кастомные NPC и отряды
    # ------------------------------------------------------------------

    def create_custom_npc(self) -> None:
        """Открывает диалог создания кастомного NPC."""
        from qt_studio.ui.widgets.custom_entities import CustomNpcDialog

        dialog = CustomNpcDialog(self.workspace, self)
        if dialog.exec() == QDialog.Accepted and dialog.result_data:
            self.add_custom_npc(dialog.result_data)

    def create_custom_squad(self) -> None:
        """Открывает диалог создания кастомного отряда."""
        from qt_studio.ui.widgets.custom_entities import CustomSquadDialog

        dialog = CustomSquadDialog(self.workspace, self)
        if dialog.exec() == QDialog.Accepted and dialog.result_data:
            self.add_custom_squad(dialog.result_data)

    def add_custom_npc(
        self, record: dict, label: str = ""
    ) -> bool:
        """Добавляет кастомного NPC в проект и обновляет палитру."""
        added = self.workspace.add_custom_npc(record, label)
        if added:
            self._notify_palette_changed()
        return added

    def add_custom_squad(
        self, record: dict, label: str = ""
    ) -> bool:
        """Добавляет кастомный отряд в проект и обновляет палитру."""
        added = self.workspace.add_custom_squad(record, label)
        if added:
            self._notify_palette_changed()
        return added

    def remove_custom_npc(self, index: int) -> bool:
        """Удаляет кастомного NPC по индексу."""
        removed = self.workspace.remove_custom_npc(index)
        if removed:
            self._notify_palette_changed()
        return removed

    def remove_custom_squad(self, index: int) -> bool:
        """Удаляет кастомный отряд по индексу."""
        removed = self.workspace.remove_custom_squad(index)
        if removed:
            self._notify_palette_changed()
        return removed

    def _notify_palette_changed(self) -> None:
        """Перерисовывает списки и рассылает сигналы обновления."""
        self.refresh()
        self.hub.refresh()
        self.changed.emit()
        self.palette_changed.emit()

    # ------------------------------------------------------------------
    # Инфопоршни
    # ------------------------------------------------------------------

    def add_info(self, name: str | None = None) -> bool:
        """Добавляет инфопоршень из поля ввода или переданного имени."""
        raw = name if isinstance(name, str) else self.info_input.text()
        value = raw.strip()
        added = self.workspace.add_info_portion(value)
        if added:
            self.info_input.clear()
            self.refresh()
            self.hub.refresh()
            self.changed.emit()
            self.palette_changed.emit()
        return added

    def remove_info(self, index: int) -> bool:
        """Удаляет инфопоршень по индексу."""
        removed = self.workspace.remove_info_portion(index)
        if removed:
            self.refresh()
            self.hub.refresh()
            self.changed.emit()
            self.palette_changed.emit()
        return removed

    def add_info_portion(self, name: str) -> bool:
        """Совместимый псевдоним :meth:`add_info`."""
        return self.add_info(name)

    def remove_info_portion(self, index: int) -> bool:
        """Совместимый псевдоним :meth:`remove_info`."""
        return self.remove_info(index)


__all__ = ["PalettePanel"]
