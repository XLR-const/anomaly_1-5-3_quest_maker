"""Диалоги создания кастомных NPC и отрядов с валидацией моделей ``aqm``.

``CustomNpcDialog`` и ``CustomSquadDialog`` собирают словари для
``WorkspaceProject.add_custom_npc`` / ``add_custom_squad`` и проверяют ID
через Pydantic-модели SDK до добавления в палитру.
"""

from __future__ import annotations

import re
from typing import Any

from aqm import CustomNpc, CustomSquad
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import WorkspaceProject, make_identifier
from qt_studio.ui.widgets.rule_rows import PaletteComboBox

#: Технические имена фракций Anomaly для выпадающих списков.
FACTIONS: tuple[tuple[str, str], ...] = (
    ("Сталкеры", "stalker"),
    ("Бандиты", "bandit"),
    ("Долг", "dolg"),
    ("Свобода", "freedom"),
    ("Чистое небо", "csky"),
    ("Монолит", "monolith"),
    ("Наёмники", "killer"),
    ("Экологи", "ecolog"),
    ("Ренегаты", "renegade"),
    ("Военные", "military"),
    ("Армия", "army"),
    ("Зомби", "zombied"),
)

_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _faction_combo(parent: QWidget) -> QComboBox:
    """Создаёт выпадающий список фракций."""
    combo = QComboBox(parent)
    for label, value in FACTIONS:
        combo.addItem(label, value)
    return combo


class _CustomEntityDialog(QDialog):
    """Общая основа диалогов создания кастомной сущности."""

    def __init__(
        self,
        title: str,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.result_data: dict[str, Any] | None = None
        self.setWindowTitle(title)
        self.setMinimumWidth(440)

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(14, 12, 14, 12)
        self.root.setSpacing(10)
        heading = QLabel(title, self)
        heading.setObjectName("cardTitle")
        self.root.addWidget(heading)

        self.form = QFormLayout()
        self.form.setSpacing(8)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.root.addLayout(self.form)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
        )
        self.buttons.button(QDialogButtonBox.Ok).setText("Создать")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.root.addWidget(self.buttons)
        self.save_button = self.buttons.button(QDialogButtonBox.Ok)

    def _id_editor(self, hint: str) -> QLineEdit:
        """Создаёт поле ID с латинской подсказкой."""
        edit = QLineEdit(self)
        edit.setPlaceholderText(hint)
        edit.setClearButtonEnabled(True)
        return edit

    def _with_mod_prefix(self, entity_id: str) -> str:
        """Автоматически добавляет префикс ``<mod_id>_`` к ID сущности."""
        value = str(entity_id or "").strip()
        mod_id = make_identifier(self.workspace.workspace_name, fallback="mod")
        if value and mod_id and not value.startswith(f"{mod_id}_"):
            return f"{mod_id}_{value}"
        return value

    def _validate_id(self, text: str) -> str | None:
        """Проверяет латинский идентификатор; возвращает сообщение об ошибке."""
        value = str(text or "").strip()
        if not value:
            return "ID обязателен."
        if not _ID_RE.fullmatch(value):
            return "ID должен состоять из латинских букв, цифр и '_'."
        return None

    def _fail(self, message: str) -> None:
        """Показывает ошибку валидации."""
        QMessageBox.warning(self, "Проверка данных", message)

    def payload(self) -> dict[str, Any]:
        """Возвращает словарь создаваемой сущности."""
        return dict(self.result_data or {})

    #: Совместимый псевдоним для внешних интеграций и тестов.
    data = payload


class CustomNpcDialog(_CustomEntityDialog):
    """Диалог создания кастомного NPC."""

    def __init__(
        self,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Новый кастомный NPC", workspace, parent)

        self.id_edit = self._id_editor("mymod_envoy")
        self.name_edit = QLineEdit(self)
        self.name_edit.setPlaceholderText("Имя персонажа в игре")
        self.faction_combo = _faction_combo(self)
        self.template_combo = PaletteComboBox(
            "npcs", workspace, self, placeholder="Шаблон внешности NPC"
        )
        self.smart_combo = PaletteComboBox(
            "smarts", workspace, self, placeholder="Смарт спавна"
        )
        self.immortal_check = QCheckBox("Бессмертный (story/immortal)", self)
        self.item_combo = PaletteComboBox(
            "items", workspace, self, placeholder="Стартовый инвентарь"
        )

        self.form.addRow("ID", self.id_edit)
        self.form.addRow("Имя в игре (RUS)", self.name_edit)
        self.form.addRow("Фракция", self.faction_combo)
        self.form.addRow("Шаблон внешности", self.template_combo)
        self.form.addRow("Смарт спавна", self.smart_combo)
        self.form.addRow("", self.immortal_check)
        self.form.addRow("Стартовый инвентарь", self.item_combo)

        # Понятные псевдонимы для внешних интеграций и тестов.
        self.npc_id_edit = self.id_edit
        self.template_npc_combo = self.template_combo
        self.spawn_smart_combo = self.smart_combo
        self.supplies_combo = self.item_combo

    def build_payload(self) -> dict[str, Any]:
        """Собирает и строго валидирует данные NPC."""
        npc_id = self.id_edit.text().strip()
        error = self._validate_id(npc_id)
        if error:
            self._fail(error)
            return {}
        npc_id = self._with_mod_prefix(npc_id)
        template = self.template_combo.get_value()
        item = self.item_combo.get_value()
        payload: dict[str, Any] = {
            "id": npc_id,
            "name_ru": self.name_edit.text().strip(),
            "name_en": self.name_edit.text().strip(),
            "faction": str(self.faction_combo.currentData() or "stalker"),
            "template_npc_id": template or None,
            "spawn_smart": self.smart_combo.get_value() or None,
            "immortal": self.immortal_check.isChecked(),
            "supplies": [item] if item else [],
            "story_id": npc_id,
        }
        try:
            CustomNpc.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - показываем причину пользователю
            self._fail(f"Некорректный NPC:\n{exc}")
            return {}
        return payload

    def accept(self) -> None:  # noqa: D401 - Qt API
        """Валидирует данные и закрывает диалог только при успехе."""
        payload = self.build_payload()
        if not payload:
            return
        self.result_data = payload
        super().accept()


class CustomSquadDialog(_CustomEntityDialog):
    """Диалог создания кастомного отряда."""

    def __init__(
        self,
        workspace: WorkspaceProject,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Новый кастомный отряд", workspace, parent)

        self.id_edit = self._id_editor("mymod_atp_squad")
        self.faction_combo = _faction_combo(self)
        self.template_combo = PaletteComboBox(
            "squads", workspace, self, placeholder="Шаблон отряда"
        )
        self.smart_combo = PaletteComboBox(
            "smarts", workspace, self, placeholder="Целевой смарт"
        )
        self.count_spin = QSpinBox(self)
        self.count_spin.setRange(1, 1000)
        self.count_spin.setValue(1)
        self.death_combo = PaletteComboBox(
            "info_portions",
            workspace,
            self,
            placeholder="Поршень при гибели отряда",
        )

        self.form.addRow("ID", self.id_edit)
        self.form.addRow("Фракция", self.faction_combo)
        self.form.addRow("Шаблон отряда", self.template_combo)
        self.form.addRow("Целевой смарт", self.smart_combo)
        self.form.addRow("Количество бойцов", self.count_spin)
        self.form.addRow("Поршень при гибели", self.death_combo)

        # Понятные псевдонимы для внешних интеграций и тестов.
        self.squad_id_edit = self.id_edit
        self.template_squad_combo = self.template_combo
        self.target_smart_combo = self.smart_combo
        self.death_info_combo = self.death_combo

    def build_payload(self) -> dict[str, Any]:
        """Собирает и строго валидирует данные отряда."""
        squad_id = self.id_edit.text().strip()
        error = self._validate_id(squad_id)
        if error:
            self._fail(error)
            return {}
        squad_id = self._with_mod_prefix(squad_id)
        count = max(1, int(self.count_spin.value()))
        death_info = self.death_combo.get_value()
        payload: dict[str, Any] = {
            "id": squad_id,
            "faction": str(self.faction_combo.currentData() or "stalker"),
            "template_squad_id": self.template_combo.get_value() or None,
            "target_smart": self.smart_combo.get_value() or None,
            "npc_in_squad": [count, count],
            "death_infos": [death_info] if death_info else [],
            "story_id": squad_id,
        }
        try:
            CustomSquad.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - показываем причину пользователю
            self._fail(f"Некорректный отряд:\n{exc}")
            return {}
        return payload

    def accept(self) -> None:  # noqa: D401 - Qt API
        """Валидирует данные и закрывает диалог только при успехе."""
        payload = self.build_payload()
        if not payload:
            return
        self.result_data = payload
        super().accept()


__all__ = ["CustomNpcDialog", "CustomSquadDialog", "FACTIONS"]
