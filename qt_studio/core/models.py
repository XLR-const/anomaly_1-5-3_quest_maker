"""Модель состояния редактора Qt Studio.

Здесь используется обычный ``dataclasses``-слой, полностью независимый от
Pydantic-моделей ``aqm``. Это позволяет UI свободно редактировать черновики,
а компилятор (:mod:`qt_studio.core.compiler`) уже на выходе собирает строгие
``ModProject``/``Quest``/``Dialog``/``Phrase`` из SDK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: Допустимые значения поля ``PhraseNode.speaker``.
SPEAKERS = ("actor", "npc")

#: Строгие категории палитры рабочей зоны.
PALETTE_CATEGORIES = ("smarts", "npcs", "squads", "items")

#: Человекочитаемые подписи категорий палитры.
PALETTE_CATEGORY_LABELS = {
    "smarts": "Смарты",
    "npcs": "NPC",
    "squads": "Отряды",
    "items": "Предметы",
}


def _empty_palette() -> dict[str, list[dict[str, str]]]:
    """Возвращает пустую палитру со всеми четырьмя категориями."""
    return {category: [] for category in PALETTE_CATEGORIES}


def _next_free_id(prefix: str, used: set[str]) -> str:
    """Возвращает первый свободный ID вида ``prefixN``."""
    index = 0
    while f"{prefix}{index}" in used:
        index += 1
    return f"{prefix}{index}"


@dataclass
class PhraseNode:
    """Реплика в ветвящемся дереве диалога."""

    id: str
    speaker: str = "actor"
    text_ru: str = ""
    text_en: str = ""
    conditions: list[dict[str, Any]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)
    children: list["PhraseNode"] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.speaker not in SPEAKERS:
            self.speaker = "actor"

    def walk(self):
        """Обходит реплику и всех потомков в глубину."""
        yield self
        for child in self.children:
            yield from child.walk()

    def all_ids(self) -> set[str]:
        """Возвращает все ID в поддереве."""
        return {node.id for node in self.walk()}


@dataclass
class DialogDraft:
    """Черновик диалога."""

    id: str
    npc_id: str = ""
    phrases: list[PhraseNode] = field(default_factory=list)
    preconditions: list[dict[str, Any]] = field(default_factory=list)
    mode: str = "repeatable"
    task_title_ru: str = ""
    task_descr_ru: str = ""
    task_target_alias: str = ""
    #: 0 — бесконечно; N >= 1 — максимум N завершений (сдач) диалога.
    max_completions: int = 0

    def __post_init__(self) -> None:
        if not self.phrases:
            self.phrases.append(PhraseNode(id="p0", speaker="actor", text_ru="..."))
        try:
            self.max_completions = int(self.max_completions)
        except (TypeError, ValueError):
            self.max_completions = 0
        if self.max_completions < 0:
            self.max_completions = 0
        if self.mode in {"one_time", "side_task_once"}:
            # Обратная совместимость: одноразовый режим всегда = 1.
            self.max_completions = 1

    def next_phrase_id(self) -> str:
        """Возвращает свободный ID реплики внутри диалога."""
        used: set[str] = set()
        for root in self.phrases:
            used.update(root.all_ids())
        return _next_free_id("p", used)


@dataclass
class StageDraft:
    """Черновик этапа квеста."""

    id: str
    title_ru: str = ""
    title_en: str = ""
    descr_ru: str = ""
    descr_en: str = ""
    target_alias: str = ""
    target_squad_id: str = ""
    start_actions: list[dict[str, Any]] = field(default_factory=list)
    dialogs: list[DialogDraft] = field(default_factory=list)
    transition_conditions: list[dict[str, Any]] = field(default_factory=list)
    fail_conditions: list[dict[str, Any]] = field(default_factory=list)
    descr_variants: list[dict[str, Any]] = field(default_factory=list)
    target_variants: list[dict[str, Any]] = field(default_factory=list)
    warfare_capture: dict[str, Any] | None = None
    msg_complete_ru: str = ""
    msg_complete_en: str = ""


@dataclass
class QuestDraft:
    """Черновик квеста — центральная сущность рабочей зоны."""

    id: str
    title_ru: str = "Новый квест"
    title_en: str = ""
    descr_ru: str = ""
    descr_en: str = ""
    giver_npc: str = ""
    reward_money: int = 0
    reward_item: str = ""
    reward_item_count: int = 1
    is_storyline: bool = True
    requires_warfare: bool = False
    take_dialog: DialogDraft = field(
        default_factory=lambda: DialogDraft(id="take", npc_id="")
    )
    stages: list[StageDraft] = field(default_factory=list)
    on_init_actions: list[dict[str, Any]] = field(default_factory=list)
    on_complete_actions: list[dict[str, Any]] = field(default_factory=list)
    on_fail_actions: list[dict[str, Any]] = field(default_factory=list)
    taken_info: str = ""
    complete_info: str = ""
    available_info: str = ""
    done_info: str = ""
    cleanup_infos: list[str] = field(default_factory=list)
    extra_condlists: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.reward_item_count < 1:
            self.reward_item_count = 1
        if self.reward_money < 0:
            self.reward_money = 0
        if not self.stages:
            self.stages.append(self.make_stage())

    @property
    def default_complete_info(self) -> str:
        """Поршень завершения по умолчанию: ``<quest_id>_done``."""
        return f"{make_identifier(self.id, fallback='quest')}_done"

    def effective_complete_info(self) -> str:
        """Возвращает заданный или автоматический поршень завершения."""
        return (self.complete_info or "").strip() or self.default_complete_info

    def link_after_quest(self, previous: "QuestDraft | None") -> None:
        """Связывает квест с предыдущим через ``available_info`` и ``HasInfo``.

        При выборе предыдущего квеста его ``complete_info`` копируется в
        ``available_info``, а в корневую реплику диалога взятия добавляется
        условие ``HasInfo`` (если его ещё нет).
        """
        info = previous.effective_complete_info() if previous else ""
        self.available_info = info
        if not info or not self.take_dialog.phrases:
            return
        root = self.take_dialog.phrases[0]
        if any(
            str(item.get("type") or "") == "has_info"
            and str(item.get("info") or "") == info
            for item in root.conditions
        ):
            return
        root.conditions.append({"type": "has_info", "info": info})

    def make_stage(self, title: str | None = None) -> StageDraft:
        """Создаёт новый этап с уникальным ID."""
        used = {stage.id for stage in self.stages}
        index = len(self.stages) + 1
        stage_id = _next_free_id("s", used)
        return StageDraft(
            id=stage_id,
            title_ru=title or f"Этап {index}",
            descr_ru="",
            target_alias="",
        )

    def add_stage(self, title: str | None = None) -> StageDraft:
        """Добавляет этап в конец и возвращает его."""
        stage = self.make_stage(title)
        self.stages.append(stage)
        return stage

    def move_stage(self, index: int, delta: int) -> int:
        """Перемещает этап на ``delta`` позиций и возвращает новый индекс."""
        if not 0 <= index < len(self.stages):
            return index
        target = max(0, min(len(self.stages) - 1, index + delta))
        if target == index:
            return index
        self.stages.insert(target, self.stages.pop(index))
        return target

    def remove_stage(self, index: int) -> bool:
        """Удаляет этап, если он не последний (квест обязан иметь этап)."""
        if len(self.stages) <= 1 or not 0 <= index < len(self.stages):
            return False
        del self.stages[index]
        return True


@dataclass
class WorkspaceProject:
    """Рабочая зона: имя папки проекта, квесты, палитра и инфопоршни."""

    workspace_name: str
    quests: list[QuestDraft] = field(default_factory=list)
    free_dialogs: list[DialogDraft] = field(default_factory=list)
    palette: dict[str, list[dict[str, str]]] = field(
        default_factory=_empty_palette
    )
    info_portions: list[str] = field(default_factory=list)
    custom_npcs: list[dict[str, Any]] = field(default_factory=list)
    custom_squads: list[dict[str, Any]] = field(default_factory=list)
    vanilla_root: str = ""
    active_quest_index: int = 0
    active_step_index: int = 0

    def __post_init__(self) -> None:
        if not self.quests:
            self.quests.append(make_default_quest(self.workspace_name))
        normalized: dict[str, list[dict[str, str]]] = _empty_palette()
        palette_source = self.palette if isinstance(self.palette, dict) else {}
        for category, records in palette_source.items():
            if category not in PALETTE_CATEGORIES:
                continue
            for record in records or []:
                if not isinstance(record, dict):
                    continue
                item_id = str(record.get("id") or "").strip()
                if not item_id:
                    continue
                label = str(record.get("label") or item_id).strip() or item_id
                if any(
                    existing.get("id") == item_id
                    for existing in normalized[category]
                ):
                    continue
                normalized[category].append({"id": item_id, "label": label})
        self.palette = normalized

        self.custom_npcs = self._normalize_custom_records(
            self.custom_npcs, "npcs", "name_ru"
        )
        self.custom_squads = self._normalize_custom_records(
            self.custom_squads, "squads", "name_ru"
        )

        unique_infos: list[str] = []
        for info in self.info_portions or []:
            value = str(info or "").strip()
            if value and value not in unique_infos:
                unique_infos.append(value)
        self.info_portions = unique_infos

    def _normalize_custom_records(
        self,
        records: list[dict[str, Any]] | None,
        category: str,
        label_key: str,
    ) -> list[dict[str, Any]]:
        """Очищает кастомные записи и гарантирует их наличие в палитре."""
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for record in records or []:
            if not isinstance(record, dict):
                continue
            entity_id = str(record.get("id") or "").strip()
            if not entity_id or entity_id in seen:
                continue
            seen.add(entity_id)
            data = dict(record)
            data["id"] = entity_id
            normalized.append(data)
            if not any(
                str(item.get("id") or "") == entity_id
                for item in self.palette.get(category, [])
            ):
                label = str(data.get(label_key) or entity_id).strip() or entity_id
                if not label.startswith("[Custom]"):
                    label = f"[Custom] {label}"
                self.palette[category].append(
                    {"id": entity_id, "label": label}
                )
        return normalized

    def sync_custom_palette(self) -> None:
        """Гарантирует, что кастомные сущности видны в палитре."""
        self.custom_npcs = self._normalize_custom_records(
            self.custom_npcs, "npcs", "name_ru"
        )
        self.custom_squads = self._normalize_custom_records(
            self.custom_squads, "squads", "name_ru"
        )

    def _remove_palette_by_id(self, category: str, item_id: str) -> bool:
        """Удаляет запись палитры по ID без рекурсии в кастомные списки."""
        bucket = self.palette.get(category, [])
        for index, record in enumerate(bucket):
            if str(record.get("id") or "") == item_id:
                del bucket[index]
                return True
        return False

    def _drop_custom_by_id(self, kind: str, entity_id: str) -> bool:
        """Удаляет кастомную сущность по ID, не трогая палитру."""
        bucket = self.custom_npcs if kind == "npcs" else self.custom_squads
        for index, record in enumerate(bucket):
            if str(record.get("id") or "") == entity_id:
                del bucket[index]
                return True
        return False

    def add_custom_npc(
        self, record: dict[str, Any], label: str = ""
    ) -> bool:
        """Добавляет кастомного NPC в список и палитру с меткой ``[Custom]``."""
        data = dict(record or {})
        npc_id = str(data.get("id") or "").strip()
        if not npc_id or any(
            str(item.get("id") or "") == npc_id for item in self.custom_npcs
        ):
            return False
        data["id"] = npc_id
        self.custom_npcs.append(data)
        text = label or str(data.get("name_ru") or npc_id).strip() or npc_id
        if not text.startswith("[Custom]"):
            text = f"[Custom] {text}"
        self.add_to_palette("npcs", npc_id, text)
        return True

    def add_custom_squad(
        self, record: dict[str, Any], label: str = ""
    ) -> bool:
        """Добавляет кастомный отряд в список и палитру с меткой ``[Custom]``."""
        data = dict(record or {})
        squad_id = str(data.get("id") or "").strip()
        if not squad_id or any(
            str(item.get("id") or "") == squad_id
            for item in self.custom_squads
        ):
            return False
        data["id"] = squad_id
        self.custom_squads.append(data)
        text = (
            label
            or str(data.get("name_ru") or squad_id).strip()
            or squad_id
        )
        if not text.startswith("[Custom]"):
            text = f"[Custom] {text}"
        self.add_to_palette("squads", squad_id, text)
        return True

    def remove_custom_npc(self, index: int) -> bool:
        """Удаляет кастомного NPC по индексу вместе с записью палитры."""
        if not 0 <= index < len(self.custom_npcs):
            return False
        npc_id = str(self.custom_npcs[index].get("id") or "")
        del self.custom_npcs[index]
        self._remove_palette_by_id("npcs", npc_id)
        return True

    def remove_custom_squad(self, index: int) -> bool:
        """Удаляет кастомный отряд по индексу вместе с записью палитры."""
        if not 0 <= index < len(self.custom_squads):
            return False
        squad_id = str(self.custom_squads[index].get("id") or "")
        del self.custom_squads[index]
        self._remove_palette_by_id("squads", squad_id)
        return True

    def remove_custom_npc_by_id(self, npc_id: str) -> bool:
        """Удаляет кастомного NPC по ID вместе с записью палитры."""
        value = str(npc_id or "").strip()
        if not value or not self._drop_custom_by_id("npcs", value):
            return False
        self._remove_palette_by_id("npcs", value)
        return True

    def remove_custom_squad_by_id(self, squad_id: str) -> bool:
        """Удаляет кастомный отряд по ID вместе с записью палитры."""
        value = str(squad_id or "").strip()
        if not value or not self._drop_custom_by_id("squads", value):
            return False
        self._remove_palette_by_id("squads", value)
        return True

    def add_to_palette(
        self, category: str, item_id: str, label: str = ""
    ) -> bool:
        """Добавляет запись в палитру; возвращает ``True`` при изменении."""
        if category not in PALETTE_CATEGORIES:
            raise ValueError(f"Неизвестная категория палитры: {category!r}")
        value = str(item_id or "").strip()
        if not value:
            return False
        bucket = self.palette.setdefault(category, [])
        if any(str(record.get("id")) == value for record in bucket):
            return False
        bucket.append({"id": value, "label": str(label or value).strip() or value})
        return True

    def remove_from_palette(self, category: str, index: int) -> bool:
        """Удаляет запись палитры; кастомные сущности удаляются следом."""
        bucket = self.palette.get(category)
        if not bucket or not 0 <= index < len(bucket):
            return False
        item_id = str(bucket[index].get("id") or "")
        del bucket[index]
        if category == "npcs":
            self._drop_custom_by_id("npcs", item_id)
        elif category == "squads":
            self._drop_custom_by_id("squads", item_id)
        return True

    def add_info_portion(self, name: str) -> bool:
        """Добавляет уникальный инфопоршень проекта."""
        value = str(name or "").strip()
        if not value or value in self.info_portions:
            return False
        self.info_portions.append(value)
        return True

    def remove_info_portion(self, index: int) -> bool:
        """Удаляет инфопоршень по индексу."""
        if not 0 <= index < len(self.info_portions):
            return False
        del self.info_portions[index]
        return True

    def next_quest_id(self, title: str) -> str:
        """Подбирает уникальный Lua-совместимый ID для нового квеста."""
        base = make_identifier(title, fallback="quest")
        used = {quest.id for quest in self.quests}
        if base not in used:
            return base
        index = 2
        while f"{base}_{index}" in used:
            index += 1
        return f"{base}_{index}"

    def add_quest(self, title: str) -> QuestDraft:
        """Создаёт и добавляет новый квест с рабочим стартовым сценарием."""
        quest_id = self.next_quest_id(title)
        quest = make_default_quest(quest_id, title=title, giver_npc="")
        self.quests.append(quest)
        return quest

    def next_free_dialog_id(self, base: str = "free_dialog") -> str:
        """Подбирает уникальный ID свободного диалога (``task_id=None``)."""
        used = {dialog.id for dialog in self.free_dialogs}
        if base not in used:
            return base
        index = 2
        while f"{base}_{index}" in used:
            index += 1
        return f"{base}_{index}"

    def add_free_dialog(
        self, title: str = "Свободный диалог", npc_id: str = ""
    ) -> DialogDraft:
        """Создаёт и добавляет свободный диалог, не привязанный к квесту."""
        dialog = DialogDraft(
            id=self.next_free_dialog_id(),
            npc_id=npc_id,
            phrases=[
                PhraseNode(
                    id="p0",
                    speaker="actor",
                    text_ru=title or "Свободный диалог",
                )
            ],
        )
        self.free_dialogs.append(dialog)
        return dialog


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def make_identifier(text: str, fallback: str = "quest") -> str:
    """Превращает человекочитаемый текст в безопасный Lua-идентификатор."""
    lowered = (text or "").strip().lower()
    transliterated = "".join(_TRANSLIT.get(char, char) for char in lowered)
    slug = re.sub(r"[^a-z0-9_]+", "_", transliterated).strip("_")
    if not slug:
        slug = fallback
    if slug[0].isdigit():
        slug = f"q_{slug}"
    if slug in {"and", "or", "not", "end", "function", "local", "if", "then"}:
        slug = f"{slug}_quest"
    return slug


def make_default_quest(
    quest_id: str = "starter_quest",
    title: str = "Первый квест",
    giver_npc: str = "esc_3_16_military_trader",
) -> QuestDraft:
    """Создаёт валидный минимальный квест по канонам ``docs/API_v2.md``.

    Блок 0 — диалог взятия: Игрок → NPC, действие ``give_task``.
    Этап 1 — диалог сдачи: Игрок → NPC, действие ``complete_task``.
    """
    take = DialogDraft(
        id=f"{quest_id}_take",
        npc_id=giver_npc,
        phrases=[
            PhraseNode(
                id="p0",
                speaker="actor",
                text_ru="Есть работёнка для сталкера?",
                children=[
                    PhraseNode(
                        id="p1",
                        speaker="npc",
                        text_ru="Есть. Возьмёшься?",
                        children=[
                            PhraseNode(
                                id="p2",
                                speaker="actor",
                                text_ru="Да",
                                actions=[{"type": "give_task"}],
                            ),
                            PhraseNode(
                                id="p3",
                                speaker="actor",
                                text_ru="Нет",
                            ),
                        ],
                    )
                ],
            )
        ],
    )

    turnin = DialogDraft(
        id=f"{quest_id}_turnin",
        npc_id=giver_npc,
        phrases=[
            PhraseNode(
                id="p0",
                speaker="actor",
                text_ru="Задание выполнено. Что дальше?",
                children=[
                    PhraseNode(
                        id="p1",
                        speaker="npc",
                        text_ru="Хорошая работа, сталкер.",
                        actions=[{"type": "complete_task"}],
                    )
                ],
            )
        ],
    )

    stage = StageDraft(
        id="s1",
        title_ru="Выполнить поручение",
        descr_ru="Разберитесь с поручением квестодателя.",
        target_alias="",
        start_actions=[],
        dialogs=[turnin],
        transition_conditions=[],
    )

    return QuestDraft(
        id=quest_id,
        title_ru=title,
        descr_ru="Стартовый рабочий квест Qt Studio.",
        giver_npc=giver_npc,
        reward_money=0,
        reward_item="",
        reward_item_count=1,
        is_storyline=True,
        requires_warfare=False,
        take_dialog=take,
        stages=[stage],
    )


def make_default_workspace(name: str = "my_story_mod") -> WorkspaceProject:
    """Создаёт рабочую зону с одним валидным стартовым квестом."""
    return WorkspaceProject(
        workspace_name=name,
        quests=[make_default_quest()],
    )


__all__ = [
    "DialogDraft",
    "PALETTE_CATEGORIES",
    "PALETTE_CATEGORY_LABELS",
    "PhraseNode",
    "QuestDraft",
    "SPEAKERS",
    "StageDraft",
    "WorkspaceProject",
    "make_default_quest",
    "make_default_workspace",
    "make_identifier",
]
