"""Контекстные строки условий и действий.

``ConditionRuleRow`` и ``ActionRuleRow`` показывают только поля выбранного
типа из ``aqm.core.models``; ``PaletteComboBox`` и ``QuestComboBox`` дают
широкие выпадающие списки с живым поиском по подстроке.
"""

from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import WorkspaceProject
from qt_studio.ui.widgets.completion import get_completion_hub

#: Категории, которые объединяет меню ``all_targets``.
ALL_TARGET_CATEGORIES = ("smarts", "npcs", "squads")

_PALETTE_ENTRIES_ATTR = "_qt_studio_palette_entries"
_QUEST_ENTRIES_ATTR = "_qt_studio_quest_entries"
_PALETTE_MODELS_ATTR = "_qt_studio_palette_models"
_QUEST_MODELS_ATTR = "_qt_studio_quest_models"


def _entry_cache(workspace: WorkspaceProject | None, attr: str) -> dict:
    """Кэш предвычисленных пунктов живёт прямо на рабочей зоне."""
    if workspace is None:
        return {}
    cache = getattr(workspace, attr, None)
    if not isinstance(cache, dict):
        cache = {}
        try:
            setattr(workspace, attr, cache)
        except Exception:  # noqa: BLE001 - не ломаем UI из-за кэша
            return {}
    return cache


def _invalidate_entry_cache(
    workspace: WorkspaceProject | None, attr: str
) -> None:
    """Сбрасывает кэш пунктов после изменения палитры или квестов."""
    if workspace is None:
        return
    try:
        setattr(workspace, attr, {})
    except Exception:  # noqa: BLE001
        pass
    model_attr = (
        _PALETTE_MODELS_ATTR
        if attr == _PALETTE_ENTRIES_ATTR
        else _QUEST_MODELS_ATTR
    )
    try:
        setattr(workspace, model_attr, {})
    except Exception:  # noqa: BLE001
        pass


def _combo_model_cache(
    workspace: WorkspaceProject | None, attr: str
) -> dict:
    """Кэш готовых ``QStandardItemModel`` живёт на рабочей зоне."""
    if workspace is None:
        return {}
    cache = getattr(workspace, attr, None)
    if not isinstance(cache, dict):
        cache = {}
        try:
            setattr(workspace, attr, cache)
        except Exception:  # noqa: BLE001
            return {}
    return cache


def _build_combo_model(
    entries: list[tuple[str, str, str]]
) -> QStandardItemModel:
    """Собирает модель один раз; дальше её делят все строки правил."""
    model = QStandardItemModel()
    for text, item_id, tooltip in entries:
        item = QStandardItem(text)
        item.setData(item_id, Qt.UserRole)
        item.setData(tooltip, Qt.ToolTipRole)
        item.setEditable(False)
        model.appendRow(item)
    return model


def _palette_sources(category: str) -> tuple[str, ...]:
    if category == "all_targets":
        return ALL_TARGET_CATEGORIES
    if "+" in category:
        return tuple(part for part in category.split("+") if part)
    return (category,)


def _palette_entries(
    workspace: WorkspaceProject, category: str
) -> list[tuple[str, str, str]]:
    """Пункты ``(текст, id, подсказка)`` для категории, считается один раз."""
    cache = _entry_cache(workspace, _PALETTE_ENTRIES_ATTR)
    cached = cache.get(category)
    if cached is not None:
        return cached
    entries: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for source in _palette_sources(category):
        if source == "info_portions":
            for quest in workspace.quests or []:
                info = str(quest.effective_complete_info() or "").strip()
                if info and info not in seen:
                    text = f"{info} [Квест]"
                    entries.append((text, info, f"{text}\nID: {info}"))
                    seen.add(info)
            for name in list(workspace.info_portions or []):
                text = str(name or "").strip()
                if text and text not in seen:
                    entries.append((text, text, f"{text}\nID: {text}"))
                    seen.add(text)
            continue
        for record in (workspace.palette or {}).get(source, []):
            item_id = str(record.get("id") or "").strip()
            if not item_id or item_id in seen:
                continue
            label = str(record.get("label") or item_id).strip() or item_id
            text = _entry_text(label, item_id)
            entries.append((text, item_id, f"{text}\nID: {item_id}"))
            seen.add(item_id)
    cache[category] = entries
    return entries


def _quest_entry_data(
    workspace: WorkspaceProject,
) -> tuple[list[tuple[str, str, str]], dict[str, str]]:
    """Базовые пункты квестов и карта ``id -> название``, считается один раз."""
    cache = _entry_cache(workspace, _QUEST_ENTRIES_ATTR)
    data = cache.get("data")
    if data is None:
        entries: list[tuple[str, str, str]] = []
        titles: dict[str, str] = {}
        for quest in workspace.quests:
            quest_id = str(getattr(quest, "id", "") or "").strip()
            if not quest_id:
                continue
            title = str(getattr(quest, "title_ru", "") or "").strip()
            titles[quest_id] = title or quest_id
            text = _entry_text(title or quest_id, quest_id)
            entries.append((text, quest_id, f"{text}\nID: {quest_id}"))
        data = (entries, titles)
        cache["data"] = data
    return data


def _ensure_combo_completer(combo: QComboBox) -> QCompleter:
    """Создаёт тяжёлый ``QCompleter`` только при первом фокусе/клике."""
    completer = getattr(combo, "_completer", None)
    if completer is not None:
        return completer
    completer = QCompleter(combo)
    completer.setCaseSensitivity(Qt.CaseInsensitive)
    completer.setCompletionMode(QCompleter.PopupCompletion)
    try:
        completer.setFilterMode(Qt.MatchContains)
    except (AttributeError, TypeError):
        pass
    completer.setModel(combo.model())
    combo.setCompleter(completer)
    combo._completer = completer
    return completer


def _clean_id(text: str) -> str:
    """Извлекает чистый ID из строки вида ``Название (id)``."""
    value = str(text or "").strip()
    match = re.fullmatch(r"(.*?)\s*\(([^()]*)\)\s*", value)
    if match and match.group(2).strip():
        return match.group(2).strip()
    return value


def _entry_text(label: str, item_id: str) -> str:
    """Компактный пункт списка: ``label — id`` или просто ``id``."""
    label = str(label or "").strip()
    if label.startswith("[Custom] "):
        label = "★ " + label[len("[Custom] "):].strip()
    item_id = str(item_id or "").strip()
    if not label or label == item_id:
        return item_id
    return f"{label} — {item_id}"


def _apply_right_elide(combo: QComboBox) -> None:
    """Обрезает длинные строки только в конце, сохраняя начало."""
    for target in (combo, combo.view()):
        setter = getattr(target, "setTextElideMode", None)
        if setter is not None:
            setter(Qt.ElideRight)


def _show_text_start(combo: QComboBox) -> None:
    """Показывает начало строки в закрытом редактируемом поле."""
    editor = combo.lineEdit()
    if editor is not None:
        editor.deselect()
        editor.setCursorPosition(0)


def _editor_focused(combo: QComboBox) -> bool:
    """True, если пользователь сейчас печатает в поле ввода."""
    editor = combo.lineEdit()
    if editor is not None and editor.hasFocus():
        return True
    return bool(combo.hasFocus())


class PaletteComboBox(QComboBox):
    """Редактируемое меню значений из палитры и инфопоршней."""

    def __init__(
        self,
        category: str,
        workspace: WorkspaceProject | None = None,
        parent: QWidget | None = None,
        value: str = "",
        placeholder: str = "",
        defer_population: bool = False,
    ) -> None:
        super().__init__(parent)
        self._category = str(category or "")
        self._workspace = workspace
        self.setObjectName("paletteCombo")
        self._items_ready = False
        self._defer_population = bool(defer_population)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        _apply_right_elide(self)
        if placeholder and self.lineEdit() is not None:
            self.lineEdit().setPlaceholderText(placeholder)

        self._completer: QCompleter | None = None

        if self.lineEdit() is not None:
            # Клик по полю ввода должен сразу раскрывать список значений.
            self.lineEdit().installEventFilter(self)

        self._hub = get_completion_hub()
        self._hub.updated.connect(self._on_hub_updated)
        self._popup_pending = False
        self.currentTextChanged.connect(self._sync_tooltip)
        self.activated.connect(lambda *_: _show_text_start(self))
        if self._defer_population:
            self._pending_value = str(value or "").strip()
        else:
            self.refresh_items(keep_value=value, initial=True)

    def _ensure_items(self) -> None:
        """Заполняет список при первом обращении, а не при создании строки."""
        if self._items_ready:
            return
        self._items_ready = True
        value = getattr(self, "_pending_value", "")
        self.refresh_items(keep_value=value, initial=True)

    def showPopup(self) -> None:  # noqa: N802 (Qt API)
        """Открывает широкое меню, не обрезая читаемые названия."""
        self._ensure_items()
        _ensure_combo_completer(self)
        self.view().setMinimumWidth(
            min(max(self.width(), 540), 680)
        )
        super().showPopup()

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Лениво создаёт completer только при первом фокусе."""
        self._ensure_items()
        _ensure_combo_completer(self)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """При потере фокуса оставляет в поле видимым начало строки."""
        super().focusOutEvent(event)
        _show_text_start(self)

    def _on_hub_updated(self, *_args: Any) -> None:
        """Палитра обновилась — сбрасываем кэш и перечитываем пункты."""
        self.refresh_items(force=True)

    def _sync_tooltip(self, *_args: Any) -> None:
        """Показывает полное значение и ID в подсказке закрытого поля."""
        value = self.get_value()
        text = str(self.currentText() or "").strip()
        self.setToolTip(f"{text}\nID: {value}" if value else text)
        # Во время ручного набора курсор не трогаем: иначе буквы
        # печатаются задом наперёд (курсор прыгает в начало).
        if not _editor_focused(self):
            _show_text_start(self)

    def _schedule_popup(self) -> None:
        """Открывает popup после обработки клика, не давая ему закрыться."""
        if self._popup_pending or self.view().isVisible():
            return
        self._popup_pending = True
        QTimer.singleShot(0, self._open_popup_deferred)

    def _open_popup_deferred(self) -> None:
        """Отложенный показ списка (первый клик срабатывает стабильно)."""
        self._popup_pending = False
        if self.isVisible() and not self.view().isVisible():
            self.showPopup()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt API)
        """Раскрывает список по левому клику в поле ввода."""
        if (
            watched is self.lineEdit()
            and event.type() == QEvent.MouseButtonPress
            and event.button() == Qt.LeftButton
        ):
            self._schedule_popup()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Раскрывает список по левому клику в любом месте комбобокса."""
        if event.button() == Qt.LeftButton:
            self._ensure_items()
            _ensure_combo_completer(self)
            self._schedule_popup()
            if self.lineEdit() is not None:
                self.lineEdit().setFocus(Qt.MouseFocusReason)
            event.accept()
            return
        super().mousePressEvent(event)

    @property
    def category(self) -> str:
        """Категория источника значений."""
        return self._category

    def _sources(self) -> tuple[str, ...]:
        return _palette_sources(self._category)

    def _entries(self) -> list[tuple[str, str, str]]:
        """Возвращает ``(подпись, id, подсказка)`` из общего кэша."""
        if self._workspace is None:
            return []
        return _palette_entries(self._workspace, self._category)

    def _combo_model(self) -> QStandardItemModel:
        """Готовая модель категории: строки лишь подключают её за O(1)."""
        if self._workspace is None:
            return _build_combo_model([])
        cache = _combo_model_cache(self._workspace, _PALETTE_MODELS_ATTR)
        key = self._category or ""
        model = cache.get(key)
        if model is None:
            model = _build_combo_model(self._entries())
            cache[key] = model
        return model

    def refresh_items(
        self,
        keep_value: str | None = None,
        force: bool = True,
        initial: bool = False,
    ) -> None:
        """Перечитывает палитру, сохраняя текущее значение."""
        if force and not initial:
            _invalidate_entry_cache(
                self._workspace, _PALETTE_ENTRIES_ATTR
            )
        if keep_value is None:
            current_data = self.currentData()
            target = (
                str(current_data).strip()
                if current_data is not None and str(current_data).strip()
                else _clean_id(self.currentText())
            )
        else:
            target = str(keep_value or "").strip()
        model = self._combo_model()
        blocker = QSignalBlocker(self)
        try:
            if getattr(self, "_attached_model", None) is not model:
                self.setModel(model)
                self._attached_model = model
                completer = getattr(self, "_completer", None)
                if completer is not None:
                    completer.setModel(model)
            index = self.findData(target) if target else -1
            if index >= 0:
                self.setCurrentIndex(index)
            else:
                self.setCurrentIndex(-1)
                self.setEditText(target)
            self._sync_tooltip()
            self._items_ready = True
        finally:
            del blocker

    def get_value(self) -> str:
        """Возвращает выбранный itemData или вручную введённый новый ID."""
        text = str(self.currentText() or "").strip()
        index = self.currentIndex()
        if index < 0 or self.itemText(index) != text:
            index = self.findText(text) if text else -1
        if index >= 0:
            data = self.itemData(index)
            if data is not None and str(data).strip():
                return str(data).strip()
        return _clean_id(text)

    def set_workspace(self, workspace: WorkspaceProject | None) -> None:
        """Подключает новую рабочую зону и перечитывает палитру."""
        _invalidate_entry_cache(self._workspace, _PALETTE_ENTRIES_ATTR)
        self._workspace = workspace
        if self._items_ready:
            self.refresh_items(force=True)
        else:
            self._pending_value = ""

    def set_value(self, value: str) -> None:
        """Выбирает элемент по ID или вводит значение вручную."""
        self._ensure_items()
        target = str(value or "").strip()
        index = self.findData(target) if target else -1
        if index >= 0:
            self.setCurrentIndex(index)
        else:
            self.setCurrentIndex(-1)
            self.setEditText(target)
        # Программный выбор всегда показывает начало строки.
        _show_text_start(self)

    #: Удобный псевдоним для внешних интеграций.
    value = get_value


class QuestComboBox(QComboBox):
    """Редактируемое меню квестов проекта в формате ``Название (quest_id)``."""

    def __init__(
        self,
        workspace: WorkspaceProject | None = None,
        parent: QWidget | None = None,
        value: str = "",
        placeholder: str = "",
        current_value: str = "",
        exclude_value: str = "",
        defer_population: bool = False,
    ) -> None:
        super().__init__(parent)
        self._workspace = workspace
        self._current_value = str(current_value or "").strip()
        self._exclude_value = str(exclude_value or "").strip()
        self.setObjectName("questCombo")
        self._items_ready = False
        self._defer_population = bool(defer_population)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        _apply_right_elide(self)
        if placeholder and self.lineEdit() is not None:
            self.lineEdit().setPlaceholderText(placeholder)

        self._completer: QCompleter | None = None
        self.currentTextChanged.connect(self._sync_tooltip)
        self.activated.connect(lambda *_: _show_text_start(self))
        if self._defer_population:
            self._pending_value = str(value or "").strip()
        else:
            self.refresh_items(keep_value=value, initial=True)

    def _ensure_items(self) -> None:
        """Заполняет список при первом обращении, а не при создании строки."""
        if self._items_ready:
            return
        self._items_ready = True
        value = getattr(self, "_pending_value", "")
        self.refresh_items(keep_value=value, initial=True)

    def showPopup(self) -> None:  # noqa: N802 (Qt API)
        """Открывает широкое меню, не обрезая названия квестов."""
        self._ensure_items()
        _ensure_combo_completer(self)
        self.view().setMinimumWidth(
            min(max(self.width(), 540), 680)
        )
        super().showPopup()

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Лениво создаёт completer только при первом фокусе."""
        self._ensure_items()
        _ensure_combo_completer(self)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """При потере фокуса оставляет в поле видимым начало строки."""
        super().focusOutEvent(event)
        _show_text_start(self)

    def _sync_tooltip(self, *_args: Any) -> None:
        """Показывает полное значение и ID в подсказке закрытого поля."""
        value = self.get_value()
        text = str(self.currentText() or "").strip()
        self.setToolTip(f"{text}\nID: {value}" if value else text)
        # Во время ручного набора курсор не трогаем: иначе буквы
        # печатаются задом наперёд (курсор прыгает в начало).
        if not _editor_focused(self):
            _show_text_start(self)

    def _entries(self) -> list[tuple[str, str, str]]:
        """Возвращает ``(подпись, quest_id, подсказка)`` из общего кэша."""
        if self._workspace is None:
            return []
        base, titles = _quest_entry_data(self._workspace)
        entries: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        if self._current_value:
            current_title = titles.get(
                self._current_value, self._current_value
            )
            text = _entry_text(
                f"Текущий квест: {current_title}",
                self._current_value,
            )
            entries.append(
                (text, self._current_value, f"{text}\nID: {self._current_value}")
            )
            seen.add(self._current_value)
        for text, quest_id, tooltip in base:
            if quest_id in seen or quest_id == self._exclude_value:
                continue
            entries.append((text, quest_id, tooltip))
            seen.add(quest_id)
        return entries

    def _combo_model(self) -> QStandardItemModel:
        """Готовая модель квестов: строки лишь подключают её за O(1)."""
        key = (self._current_value, self._exclude_value)
        if self._workspace is None:
            return _build_combo_model([])
        cache = _combo_model_cache(self._workspace, _QUEST_MODELS_ATTR)
        model = cache.get(key)
        if model is None:
            model = _build_combo_model(self._entries())
            cache[key] = model
        return model

    def refresh_items(
        self,
        keep_value: str | None = None,
        force: bool = True,
        initial: bool = False,
    ) -> None:
        """Перечитывает список квестов, сохраняя текущее значение."""
        if force and not initial:
            _invalidate_entry_cache(
                self._workspace, _QUEST_ENTRIES_ATTR
            )
        if keep_value is None:
            current_data = self.currentData()
            target = (
                str(current_data).strip()
                if current_data is not None and str(current_data).strip()
                else _clean_id(self.currentText())
            )
        else:
            target = str(keep_value or "").strip()
        model = self._combo_model()
        blocker = QSignalBlocker(self)
        try:
            if getattr(self, "_attached_model", None) is not model:
                self.setModel(model)
                self._attached_model = model
                completer = getattr(self, "_completer", None)
                if completer is not None:
                    completer.setModel(model)
            index = self.findData(target) if target else -1
            if index >= 0:
                self.setCurrentIndex(index)
                if self.lineEdit() is not None:
                    self.lineEdit().setText(self.itemText(index))
            else:
                self.setCurrentIndex(-1)
                self.setEditText(target)
            self._sync_tooltip()
            self._items_ready = True
        finally:
            del blocker

    def get_value(self) -> str:
        """Возвращает выбранный itemData или вручную введённый ID квеста."""
        text = str(self.currentText() or "").strip()
        index = self.currentIndex()
        if index < 0 or self.itemText(index) != text:
            index = self.findText(text) if text else -1
        if index >= 0:
            data = self.itemData(index)
            if data is not None and str(data).strip():
                return str(data).strip()
        return _clean_id(text)

    def set_workspace(self, workspace: WorkspaceProject | None) -> None:
        """Подключает новую рабочую зону и перечитывает квесты."""
        _invalidate_entry_cache(self._workspace, _QUEST_ENTRIES_ATTR)
        self._workspace = workspace
        if self._items_ready:
            self.refresh_items(force=True)
        else:
            self._pending_value = ""

    def set_value(self, value: str) -> None:
        """Выбирает квест по ID или вводит значение вручную."""
        self._ensure_items()
        target = str(value or "").strip()
        if not target and self._current_value:
            target = self._current_value
        index = self.findData(target) if target else -1
        if index >= 0:
            self.setCurrentIndex(index)
            if self.lineEdit() is not None:
                self.lineEdit().setText(self.itemText(index))
        else:
            self.setCurrentIndex(-1)
            self.setEditText(target)
        _show_text_start(self)

    value = get_value

# (человекочитаемая подпись, type из API)
CONDITION_TYPES: list[tuple[str, str]] = [
    ("Есть инфопоршень", "has_info"),
    ("Нет инфопоршня", "dont_has_info"),
    ("Есть предмет", "has_item"),
    ("Есть деньги", "has_money"),
    ("Владелец смарта", "smart_owner"),
    ("Отряд / цель уничтожен", "squad_dead"),
    ("Захват смарта (Warfare)", "warfare_capture"),
]

ACTION_TYPES: list[tuple[str, str]] = [
    ("Запустить квест", "give_task"),
    ("Завершить квест", "complete_task"),
    ("Открыть следующий квест", "start_next_quest"),
    ("Включить поршень", "give_info"),
    ("Убрать поршень", "remove_info"),
    ("Выдать предмет", "give_item"),
    ("Забрать предмет", "remove_item"),
    ("Отнять предмет", "take_item"),
    ("Выдать деньги", "give_money"),
    ("Забрать деньги", "take_money"),
    ("Заспавнить отряд", "spawn_squad"),
    ("Очистить смарт", "clear_smart"),
    ("Заспавнить предмет у отряда / NPC", "spawn_npc_item"),
    ("Направить отряд", "set_target"),
    ("Удалить отряд", "remove_squad"),
]

# Спецификация полей: имя, подпись, тип, значение по умолчанию.
FieldSpec = tuple[str, str, str, Any]

CONDITION_FIELDS: dict[str, list[FieldSpec]] = {
    "has_info": [("info", "Имя поршня", "text", "")],
    "dont_has_info": [("info", "Имя поршня", "text", "")],
    "has_item": [
        ("item_alias", "ID предмета", "text", ""),
        ("count", "Кол-во", "int", 1),
    ],
    "has_money": [("amount", "Сумма (RU)", "int", 0)],
    "smart_owner": [
        ("smart_alias", "ID смарта", "text", ""),
        ("faction", "Фракция", "text", ""),
    ],
    "squad_dead": [
        ("squad_id", "ID отряда", "text", ""),
        (
            "death_info",
            "Выдать поршень при гибели (для диалогов)",
            "text",
            "",
        ),
    ],
    "warfare_capture": [
        ("smart_alias", "Смарт", "text", ""),
        ("enemy_squad_alias", "Вражеский отряд", "text", ""),
        ("ally_squad_alias", "Союзный отряд", "text", ""),
        ("ally_count", "Кол-во союзников", "int", 0),
    ],
}

ACTION_FIELDS: dict[str, list[FieldSpec]] = {
    "give_task": [("task_id", "Целевой квест", "quest", "")],
    "complete_task": [],
    "start_next_quest": [
        ("target_quest_id", "Целевой квест", "quest", ""),
        ("link_role", "Роль связи на карте", "link_role", ""),
        (
            "add_bridge_stage",
            "Добавить промежуточный этап-связку в КПК",
            "check",
            False,
        ),
        ("bridge_title", "Заголовок в КПК:", "text", ""),
        ("bridge_descr", "Описание в КПК:", "text", ""),
        ("bridge_target_alias", "Метка на карте:", "text", ""),
    ],
    "give_info": [("info", "Имя поршня", "text", "")],
    "remove_info": [("info", "Имя поршня", "text", "")],
    "give_item": [
        ("item_alias", "ID предмета", "text", ""),
        ("count", "Кол-во", "int", 1),
    ],
    "remove_item": [
        ("item_alias", "ID предмета", "text", ""),
        ("count", "Кол-во", "int", 1),
    ],
    "take_item": [
        ("item_alias", "ID предмета", "text", ""),
        ("count", "Кол-во", "int", 1),
    ],
    "give_money": [("amount", "Сумма (RU)", "int", 0)],
    "take_money": [("amount", "Сумма (RU)", "int", 0)],
    "spawn_squad": [
        ("squad_alias", "ID отряда", "text", ""),
        ("smart_alias", "Смарт спавна", "text", ""),
        ("mode", "Режим", "mode", "warfare"),
    ],
    "clear_smart": [
        ("smart_alias", "ID смарта", "text", ""),
        ("faction", "Фракция (пусто — все)", "text", ""),
        ("keep_story_ids", "Сохранить story_id (через запятую)", "list", ""),
        ("allow_giver_smart", "Разрешить смарт квестодателя", "bool", False),
    ],
    "spawn_npc_item": [
        ("item_alias", "Предмет", "text", ""),
        ("target_alias", "Отряд или NPC", "text", ""),
        ("count", "Количество", "int", 1),
    ],
    "set_target": [
        ("squad_alias", "ID отряда", "text", ""),
        ("smart_alias", "Смарт-цель", "text", ""),
    ],
    "remove_squad": [("squad_alias", "ID отряда", "text", "")],
}

#: Источники автодополнения для полей ввода (тип правила, поле).
FIELD_COMPLETION_CATEGORIES: dict[tuple[str, str], tuple[str, ...]] = {
    ("has_info", "info"): ("info_portions",),
    ("dont_has_info", "info"): ("info_portions",),
    ("has_item", "item_alias"): ("items",),
    ("smart_owner", "smart_alias"): ("smarts",),
    ("squad_dead", "squad_id"): ("squads",),
    ("squad_dead", "death_info"): ("info_portions",),
    ("warfare_capture", "smart_alias"): ("smarts",),
    ("warfare_capture", "enemy_squad_alias"): ("squads",),
    ("warfare_capture", "ally_squad_alias"): ("squads",),
    ("start_next_quest", "bridge_target_alias"): ("all_targets",),
    ("give_info", "info"): ("info_portions",),
    ("remove_info", "info"): ("info_portions",),
    ("give_item", "item_alias"): ("items",),
    ("remove_item", "item_alias"): ("items",),
    ("take_item", "item_alias"): ("items",),
    ("spawn_squad", "squad_alias"): ("squads",),
    ("spawn_squad", "smart_alias"): ("smarts",),
    ("clear_smart", "smart_alias"): ("smarts",),
    ("clear_smart", "faction"): ("factions",),
    ("clear_smart", "keep_story_ids"): ("squads",),
    ("spawn_npc_item", "item_alias"): ("items",),
    ("spawn_npc_item", "target_alias"): ("npcs", "squads"),
    ("set_target", "squad_alias"): ("squads",),
    ("set_target", "smart_alias"): ("smarts",),
    ("remove_squad", "squad_alias"): ("squads",),
}


class _RuleRowBase(QFrame):
    """Общая строка: выбор типа, поля выбранного типа и кнопка удаления."""

    changed = Signal()
    remove_requested = Signal(object)

    def __init__(
        self,
        types: list[tuple[str, str]],
        fields: dict[str, list[FieldSpec]],
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ruleRow")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._types = types
        self._field_specs = fields
        self._workspace = workspace
        self._task_id = str(task_id or "")
        self._editors: dict[str, QWidget] = {}
        self._field_labels: dict[str, QLabel] = {}
        self._pages: dict[str, QWidget] = {}
        self._kinds: dict[str, str] = {}
        self._extra_data: dict[str, Any] = {}
        self._loading = False
        self._editors_connected = False

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(5)
        self._root = root

        header = QHBoxLayout()
        header.setSpacing(6)
        self._header = header
        self.type_combo = QComboBox(self)
        self.type_combo.setMinimumWidth(200)
        self.type_combo.setMaximumWidth(250)
        self.type_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.type_combo.setMinimumContentsLength(18)
        for label, type_name in types:
            self.type_combo.addItem(label, type_name)
        self.remove_button = QPushButton("×", self)
        self.remove_button.setObjectName("dangerButton")
        self.remove_button.setFixedSize(28, 28)
        self.remove_button.setSizePolicy(
            QSizePolicy.Fixed, QSizePolicy.Fixed
        )
        self.remove_button.setToolTip("Удалить строку")
        header.addWidget(
            self.type_combo, 0, Qt.AlignLeft | Qt.AlignTop
        )
        root.addLayout(header)

        self.stack = QStackedWidget(self)
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        header.addWidget(self.stack, 1)
        self._header_stack_index = header.count() - 1
        self._header_spacer_index = header.count()
        header.addStretch(1)
        header.addWidget(
            self.remove_button, 0, Qt.AlignRight | Qt.AlignTop
        )

        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self.remove_button.clicked.connect(
            lambda: self.remove_requested.emit(self)
        )
        # Страница типа создаётся лениво: при set_data(), data() или
        # ручной смене комбобокса типа.

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Первый показ строки активирует страницу текущего типа."""
        if not self._pages:
            self._apply_type()
        super().showEvent(event)

    def _build_type_page(self, type_name: str) -> QWidget:
        """Создаёт страницу одного типа правила по требованию."""
        page = QWidget(self)
        page_layout = QHBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(6)
        specs = self._field_specs.get(type_name, [])
        if not specs:
            hint = QLabel(
                "Привязывается к текущему квесту автоматически", page
            )
            hint.setObjectName("mutedLabel")
            page_layout.addWidget(hint)
        for field_name, caption, kind, default in specs:
            caption_label = QLabel(caption, page)
            caption_label.setObjectName("fieldCaption")
            caption_label.setSizePolicy(
                QSizePolicy.Ignored, QSizePolicy.Preferred
            )
            caption_label.setToolTip(caption)
            completion = FIELD_COMPLETION_CATEGORIES.get(
                (type_name, field_name)
            )
            if kind == "quest":
                default_value = str(default or "").strip()
                if not default_value and type_name == "give_task":
                    default_value = self._task_id
                if type_name == "start_next_quest":
                    placeholder = "Выберите следующий квест проекта..."
                else:
                    placeholder = "Квест проекта"
                editor = QuestComboBox(
                    self._workspace,
                    page,
                    value=default_value,
                    placeholder=placeholder,
                    current_value=(
                        self._task_id if type_name == "give_task" else ""
                    ),
                    exclude_value=(
                        self._task_id
                        if type_name == "start_next_quest"
                        else ""
                    ),
                    defer_population=True,
                )
            elif completion and kind == "text":
                if len(completion) > 1:
                    category = (
                        "all_targets"
                        if tuple(completion) == ALL_TARGET_CATEGORIES
                        else "+".join(completion)
                    )
                else:
                    category = completion[0]
                editor = PaletteComboBox(
                    category,
                    self._workspace,
                    page,
                    value=str(default),
                    placeholder=caption,
                    defer_population=True,
                )
            else:
                editor = self._make_editor(kind, default, page)
            key = f"{type_name}.{field_name}"
            self._editors[key] = editor
            self._field_labels[key] = caption_label
            self._kinds[key] = kind
            if len(specs) == 1:
                editor.setMaximumWidth(280)
            page_layout.addWidget(caption_label)
            page_layout.addWidget(editor, 1)
        if not specs or len(specs) == 1:
            page_layout.addStretch(1)
        self._pages[type_name] = page
        self.stack.addWidget(page)
        if self._editors_connected:
            self._connect_page_editors(page)
        decorator = getattr(self, "_decorate_start_next_page", None)
        if type_name == "start_next_quest" and decorator is not None:
            decorator(page)
        return self._pages[type_name]

    def _ensure_type_page(self, type_name: str) -> QWidget:
        """Возвращает страницу типа, создавая её один раз при первом показе."""
        page = self._pages.get(type_name)
        if page is None:
            page = self._build_type_page(type_name)
        return page

    def _default_link_role(self) -> str:
        """Роль связи по умолчанию зависит от места вызова действия."""
        list_widget = self.parentWidget()
        while list_widget is not None and not isinstance(
            list_widget, _RuleListBase
        ):
            list_widget = list_widget.parentWidget()
        if list_widget is not None:
            owner = list_widget.parentWidget()
            while owner is not None:
                if getattr(owner, "on_complete_actions", None) is list_widget:
                    return "main_next"
                owner = owner.parentWidget()
        return "subquest"

    def _make_editor(
        self, kind: str, default: Any, parent: QWidget
    ) -> QWidget:
        """Создаёт редактор поля нужного вида."""
        if kind == "link_role":
            combo = QComboBox(parent)
            combo.addItem("Продолжение магистрали", "main_next")
            combo.addItem("Подквест / звено", "subquest")
            selected = str(default or self._default_link_role())
            index = combo.findData(selected)
            combo.setCurrentIndex(max(0, index))
            return combo
        if kind == "int":
            spin = QSpinBox(parent)
            spin.setRange(0, 1_000_000_000)
            spin.setValue(int(default))
            spin.valueChanged.connect(lambda *_: None)
            return spin
        if kind == "mode":
            combo = QComboBox(parent)
            combo.addItem("Story", "story")
            combo.addItem("Warfare", "warfare")
            index = combo.findData(default)
            combo.setCurrentIndex(max(0, index))
            return combo
        if kind == "bool":
            combo = QComboBox(parent)
            combo.addItem("Нет", False)
            combo.addItem("Да", True)
            combo.setCurrentIndex(1 if default else 0)
            return combo
        if kind == "check":
            check = QCheckBox(parent)
            check.setChecked(bool(default))
            return check
        line = QLineEdit(parent)
        line.setPlaceholderText("...")
        if kind == "list":
            line.setText(", ".join(str(item) for item in (default or [])))
        else:
            line.setText(str(default))
        return line

    def current_type(self) -> str:
        """Возвращает type из ``aqm`` для выбранной строки."""
        return str(self.type_combo.currentData())

    def _apply_type(self) -> None:
        """Показывает страницу полей, создавая её только при первом показе."""
        type_name = self.current_type()
        page = self._ensure_type_page(type_name)
        self.stack.setCurrentWidget(page)
        self._ensure_page_items(page)
        enabled = bool(self._field_specs.get(type_name))
        self.stack.setVisible(enabled)
        stack_index = getattr(self, "_header_stack_index", -1)
        spacer_index = getattr(self, "_header_spacer_index", -1)
        if stack_index >= 0 and spacer_index >= 0:
            self._header.setStretch(stack_index, 1 if enabled else 0)
            self._header.setStretch(spacer_index, 0 if enabled else 1)
        self._refresh_dynamic_visibility()

    def _ensure_page_items(self, page: QWidget) -> None:
        """Лениво заполняет комбобоксы только видимой страницы типа."""
        for combo in page.findChildren(QComboBox):
            ensure = getattr(combo, "_ensure_items", None)
            if ensure is not None:
                ensure()

    def _refresh_dynamic_visibility(self, *_args: Any) -> None:
        """Скрывает поля связки, пока чекбокс промежуточного этапа выключен."""
        if self.current_type() != "start_next_quest":
            return
        bridge_enabled = bool(
            self._get_field("start_next_quest.add_bridge_stage")
        )
        for field_name in (
            "bridge_title",
            "bridge_descr",
            "bridge_target_alias",
        ):
            key = f"start_next_quest.{field_name}"
            label = self._field_labels.get(key)
            editor = self._editors.get(key)
            if label is not None:
                label.setVisible(bridge_enabled)
            if editor is not None:
                editor.setVisible(bridge_enabled)

    def _on_type_changed(self, _index: int) -> None:
        self._apply_type()
        if not self._loading:
            self.changed.emit()

    def set_task_id(self, task_id: str) -> None:
        """Запоминает контекстный ID задачи для GiveTask/CompleteTask."""
        self._task_id = str(task_id or "")

    def set_workspace(self, workspace: WorkspaceProject | None) -> None:
        """Подключает к строке актуальную рабочую зону и палитру."""
        self._workspace = workspace
        for editor in self._editors.values():
            if isinstance(editor, (PaletteComboBox, QuestComboBox)):
                editor.set_workspace(workspace)

    def refresh_combos(self, invalidate: bool = True) -> None:
        """Перечитывает значения палитры и квестов, сохраняя выбранные ID."""
        if invalidate:
            _invalidate_entry_cache(
                self._workspace, _PALETTE_ENTRIES_ATTR
            )
            _invalidate_entry_cache(
                self._workspace, _QUEST_ENTRIES_ATTR
            )
        for editor in self._editors.values():
            if isinstance(editor, (PaletteComboBox, QuestComboBox)):
                if getattr(editor, "_items_ready", True):
                    editor.refresh_items(force=False)

    def set_quests(self, *_args: Any) -> None:
        """Совместимый сброс списков квестов/палитры после изменений."""
        self.refresh_combos()

    def _connect_editors(self) -> None:
        """Подключает сигналы уже созданных редакторов к changed."""
        self._editors_connected = True
        for editor in self._editors.values():
            self._connect_editor(editor)

    def _connect_page_editors(self, page: QWidget) -> None:
        """Подключает только редакторы, созданные вместе с новой страницей."""
        for combo in page.findChildren(QWidget):
            if combo in self._editors.values():
                self._connect_editor(combo)

    def _connect_editor(self, editor: QWidget) -> None:
        """Подключает один редактор, не создавая дублей сигналов."""
        if getattr(editor, "_rule_row_connected", False):
            return
        editor._rule_row_connected = True
        if isinstance(editor, QLineEdit):
            editor.textChanged.connect(self._emit_changed)
        elif isinstance(editor, QSpinBox):
            editor.valueChanged.connect(self._emit_changed)
        elif isinstance(editor, QCheckBox):
            editor.toggled.connect(self._emit_changed)
            editor.toggled.connect(self._refresh_dynamic_visibility)
        elif isinstance(editor, QComboBox):
            editor.currentTextChanged.connect(self._emit_changed)
            editor.currentIndexChanged.connect(
                self._refresh_dynamic_visibility
            )

    def _emit_changed(self, *_args: Any) -> None:
        if not self._loading:
            self.changed.emit()

    def _set_field(self, key: str, value: Any) -> None:
        editor = self._editors.get(key)
        if editor is None:
            return
        kind = self._kinds.get(key, "")
        if isinstance(editor, QLineEdit):
            if kind == "list":
                items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
                editor.setText(", ".join(str(item).strip() for item in items if str(item).strip()))
            else:
                editor.setText(str(value or ""))
        elif isinstance(editor, QSpinBox):
            try:
                editor.setValue(int(value))
            except (TypeError, ValueError):
                editor.setValue(0)
        elif isinstance(editor, QCheckBox):
            editor.setChecked(bool(value))
        elif isinstance(editor, QuestComboBox):
            target = str(value or "").strip()
            if not target and key == "give_task.task_id":
                target = self._task_id
            editor.set_value(target)
        elif isinstance(editor, PaletteComboBox):
            editor.set_value(str(value or ""))
        elif isinstance(editor, QComboBox):
            if kind == "link_role" and not str(value or "").strip():
                value = self._default_link_role()
            target = value
            index = editor.findData(target)
            if index < 0 and kind == "bool":
                index = editor.findData(bool(value))
            editor.setCurrentIndex(max(0, index))

    def _get_field(self, key: str) -> Any:
        editor = self._editors.get(key)
        kind = self._kinds.get(key, "")
        if isinstance(editor, QLineEdit):
            if kind == "list":
                return [
                    item.strip()
                    for item in editor.text().split(",")
                    if item.strip()
                ]
            return editor.text().strip()
        if isinstance(editor, QSpinBox):
            return editor.value()
        if isinstance(editor, QCheckBox):
            return editor.isChecked()
        if isinstance(editor, (PaletteComboBox, QuestComboBox)):
            return editor.get_value()
        if isinstance(editor, QComboBox):
            return editor.currentData()
        return ""

    def set_data(self, data: dict[str, Any]) -> None:
        """Загружает словарь правила без генерации сигналов."""
        self._loading = True
        try:
            type_name = str(data.get("type") or self.current_type())
            index = self.type_combo.findData(type_name)
            if index < 0:
                self.type_combo.addItem(f"Тип: {type_name}", type_name)
                index = self.type_combo.findData(type_name)
            self.type_combo.setCurrentIndex(max(0, index))
            self._ensure_type_page(type_name)
            known = {"type"}
            for _label, candidate in self._types:
                for field_name, _caption, _kind, _default in (
                    self._field_specs.get(candidate, [])
                ):
                    known.add(field_name)
            for field_name, _caption, _kind, default in self._field_specs.get(
                type_name, []
            ):
                value = data.get(field_name, default)
                self._set_field(f"{type_name}.{field_name}", value)
            self._extra_data = {
                key: value for key, value in data.items() if key not in known
            }
            self._apply_type()
        finally:
            self._loading = False

    def data(self) -> dict[str, Any]:
        """Возвращает словарь правила для компилятора."""
        # Чтение тоже лениво создаёт/активирует страницу текущего типа.
        self._apply_type()
        type_name = self.current_type()
        result: dict[str, Any] = dict(self._extra_data)
        result["type"] = type_name
        for field_name, _caption, _kind, _default in self._field_specs.get(
            type_name, []
        ):
            result[field_name] = self._get_field(f"{type_name}.{field_name}")
        if type_name == "give_task":
            result["task_id"] = (
                str(result.get("task_id") or "").strip() or self._task_id
            )
        elif type_name == "complete_task" and self._task_id:
            result["task_id"] = self._task_id
        elif type_name == "start_next_quest":
            role = str(result.get("link_role") or "").strip()
            result["link_role"] = role or self._default_link_role()
        return result

    #: Совместимые имена чтения/записи и обновления списков.
    to_item = data
    set_item = set_data
    refresh_palette = refresh_combos


class ConditionRuleRow(_RuleRowBase):
    """Строка условия с полями из ``docs/API_v2.md``."""

    def __init__(
        self,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(
            CONDITION_TYPES,
            CONDITION_FIELDS,
            parent,
            workspace=workspace,
            task_id=task_id,
        )
        self._connect_editors()


class ActionRuleRow(_RuleRowBase):
    """Строка действия с полями из ``docs/API_v2.md``."""

    def __init__(
        self,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(
            ACTION_TYPES,
            ACTION_FIELDS,
            parent,
            workspace=workspace,
            task_id=task_id,
        )
        self._connect_editors()

    def _decorate_start_next_page(self, old_page: QWidget) -> None:
        """Собирает ``start_next_quest`` в чистый вертикальный блок полей."""
        self._target_editor = self._editors[
            "start_next_quest.target_quest_id"
        ]
        self._bridge_check = self._editors[
            "start_next_quest.add_bridge_stage"
        ]
        self._target_editor.setMinimumHeight(30)
        self._target_editor.setMinimumWidth(180)
        self._target_editor.setMaximumWidth(16777215)
        self._target_editor.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Fixed
        )
        self._link_role_editor = self._editors.get(
            "start_next_quest.link_role"
        )
        if self._link_role_editor is not None:
            self._link_role_editor.setMinimumWidth(230)
            self._link_role_editor.setMinimumHeight(30)
            self._link_role_editor.setMaximumWidth(16777215)
            self._link_role_editor.setSizeAdjustPolicy(
                QComboBox.AdjustToContents
            )
        self._bridge_check.setText("Промежуточный этап-связка")
        self._bridge_check.setToolTip(
            "Добавить промежуточный этап-связку в КПК"
        )
        self._bridge_check.setSizePolicy(
            QSizePolicy.Minimum, QSizePolicy.Fixed
        )
        self._bridge_check.setMinimumWidth(
            self._bridge_check.sizeHint().width()
        )
        title_editor = self._editors.get("start_next_quest.bridge_title")
        if isinstance(title_editor, QLineEdit):
            title_editor.setPlaceholderText("Заголовок задачи в КПК")
        descr_editor = self._editors.get("start_next_quest.bridge_descr")
        if isinstance(descr_editor, QLineEdit):
            descr_editor.setPlaceholderText("Описание задачи в КПК")

        # Заменяем «плоскую» страницу полей на вертикальный блок.
        stack_index = self.stack.indexOf(old_page)
        new_page = QWidget(self)
        new_page.setObjectName("startNextQuestPage")
        old_layout = old_page.layout()
        if old_layout is not None:
            while old_layout.count():
                item = old_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.setParent(new_page)

        # Служебные подписи-обёртки больше не нужны и давали наложение.
        for orphan_key in (
            "start_next_quest.target_quest_id",
            "start_next_quest.link_role",
            "start_next_quest.add_bridge_stage",
        ):
            label = self._field_labels.pop(orphan_key, None)
            if label is not None:
                label.setParent(None)
                label.deleteLater()

        outer = QVBoxLayout(new_page)
        outer.setContentsMargins(0, 4, 0, 0)
        outer.setSpacing(6)

        # Строка 1: цель перехода на всю доступную ширину.
        outer.addWidget(self._target_editor)

        # Строка 2: роль связи.
        second_row = QHBoxLayout()
        second_row.setSpacing(10)
        if self._link_role_editor is not None:
            second_row.addWidget(self._link_role_editor)
        second_row.addStretch(1)
        outer.addLayout(second_row)

        # Строка 3: чекбокс этапа-связки отдельно, чтобы не обрезался.
        outer.addWidget(self._bridge_check, 0, Qt.AlignLeft)

        # Строки 3–5: поля этапа-связки друг под другом.
        panel = QFrame(new_page)
        panel.setObjectName("bridgePanel")
        form = QFormLayout(panel)
        form.setContentsMargins(0, 2, 0, 0)
        form.setSpacing(6)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        for field_name in (
            "bridge_title",
            "bridge_descr",
            "bridge_target_alias",
        ):
            key = f"start_next_quest.{field_name}"
            label = self._field_labels.get(key)
            if label is not None:
                label.setSizePolicy(
                    QSizePolicy.Preferred, QSizePolicy.Preferred
                )
                label.setMinimumWidth(label.sizeHint().width())
            editor = self._editors.get(key)
            if editor is not None:
                form.addRow(label, editor)
        panel.setVisible(False)
        outer.addWidget(panel)
        self._bridge_panel = panel

        self.stack.insertWidget(stack_index, new_page)
        self.stack.removeWidget(old_page)
        old_page.deleteLater()
        self._pages["start_next_quest"] = new_page

    def _apply_type(self) -> None:
        super()._apply_type()
        is_start_next = self.current_type() == "start_next_quest"
        check = getattr(self, "_bridge_check", None)
        panel = getattr(self, "_bridge_panel", None)
        if panel is not None:
            panel.setVisible(
                bool(
                    is_start_next
                    and check is not None
                    and check.isChecked()
                )
            )

    def _refresh_dynamic_visibility(self, *_args: Any) -> None:
        super()._refresh_dynamic_visibility(*_args)
        check = getattr(self, "_bridge_check", None)
        panel = getattr(self, "_bridge_panel", None)
        if (
            panel is not None
            and self.current_type() == "start_next_quest"
        ):
            panel.setVisible(bool(check is not None and check.isChecked()))


class _RuleListBase(QWidget):
    """Список строк правил с кнопкой добавления."""

    changed = Signal()

    def __init__(
        self,
        row_factory,
        add_label: str,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(parent)
        self._row_factory = row_factory
        self._workspace = workspace
        self._task_id = str(task_id or "")
        self._rows: list[_RuleRowBase] = []
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.rows_container = QWidget(self)
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(5)
        self.rows_container.setVisible(False)
        layout.addWidget(self.rows_container)

        self.add_button = QPushButton(add_label, self)
        self.add_button.setObjectName("secondaryButton")
        self.add_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        self.add_button.setMinimumHeight(30)
        layout.addWidget(self.add_button, 0, Qt.AlignLeft)
        self.add_button.clicked.connect(lambda: self.add_row({}))

    def _sync_rows_visibility(self) -> None:
        """Прячет пустую рамку списка, пока в ней нет строк."""
        self.rows_container.setVisible(bool(self._rows))

    def set_task_id(self, task_id: str) -> None:
        """Синхронизирует контекст задачи во всех строках списка."""
        self._task_id = str(task_id or "")
        for row in self._rows:
            row.set_task_id(self._task_id)

    def set_workspace(self, workspace: WorkspaceProject | None) -> None:
        """Подключает новую рабочую зону ко всем строкам списка."""
        self._workspace = workspace
        for row in self._rows:
            row.set_workspace(workspace)

    def refresh_combos(self) -> None:
        """Перечитывает палитру во всех строках списка."""
        _invalidate_entry_cache(
            self._workspace, _PALETTE_ENTRIES_ATTR
        )
        _invalidate_entry_cache(
            self._workspace, _QUEST_ENTRIES_ATTR
        )
        for row in self._rows:
            row.refresh_combos(invalidate=False)

    def _clear_rows(self) -> None:
        for row in self._rows:
            self.rows_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()
        self._sync_rows_visibility()

    def add_row(self, data: dict[str, Any] | None = None, emit: bool = True):
        """Добавляет строку; при ``emit=False`` сигнал не испускается."""
        row = self._row_factory(
            self, workspace=self._workspace, task_id=self._task_id
        )
        row.set_data(data or {})
        row.changed.connect(self._on_row_changed)
        row.remove_requested.connect(self._remove_row)
        self.rows_layout.addWidget(row)
        self._rows.append(row)
        self._sync_rows_visibility()
        if emit and not self._loading:
            self.changed.emit()
        return row

    def _remove_row(self, row: _RuleRowBase) -> None:
        if row not in self._rows:
            return
        self._rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._sync_rows_visibility()
        if not self._loading:
            self.changed.emit()

    def _on_row_changed(self) -> None:
        if not self._loading:
            self.changed.emit()

    def set_items(self, items: list[dict[str, Any]]) -> None:
        """Обновляет правила, переиспользуя уже созданные строки."""
        self._loading = True
        try:
            wanted = list(items or [])
            # Лишние строки убираем, недостающие создаём, остальные
            # переиспользуем — это в разы дешевле полной пересборки.
            while len(self._rows) > len(wanted):
                row = self._rows.pop()
                self.rows_layout.removeWidget(row)
                row.setParent(None)
                row.deleteLater()
            for index, item in enumerate(wanted):
                if index < len(self._rows):
                    self._rows[index].set_data(item)
                else:
                    self.add_row(item, emit=False)
            self._sync_rows_visibility()
        finally:
            self._loading = False

    def items(self) -> list[dict[str, Any]]:
        """Возвращает актуальные правила."""
        return [row.data() for row in self._rows]

    def row_count(self) -> int:
        """Количество строк (удобно для тестов)."""
        return len(self._rows)


class ConditionListWidget(_RuleListBase):
    """Список контекстных условий."""

    def __init__(
        self,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(
            ConditionRuleRow,
            "+ Условие",
            parent,
            workspace=workspace,
            task_id=task_id,
        )


class ActionListWidget(_RuleListBase):
    """Список контекстных действий."""

    def __init__(
        self,
        parent: QWidget | None = None,
        workspace: WorkspaceProject | None = None,
        task_id: str = "",
    ) -> None:
        super().__init__(
            ActionRuleRow,
            "+ Действие",
            parent,
            workspace=workspace,
            task_id=task_id,
        )


__all__ = [
    "ACTION_FIELDS",
    "ACTION_TYPES",
    "ALL_TARGET_CATEGORIES",
    "ActionListWidget",
    "ActionRuleRow",
    "CONDITION_FIELDS",
    "CONDITION_TYPES",
    "ConditionListWidget",
    "ConditionRuleRow",
    "FIELD_COMPLETION_CATEGORIES",
    "PaletteComboBox",
    "QuestComboBox",
]
