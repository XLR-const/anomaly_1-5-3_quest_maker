"""Модель состояния редактора Qt Studio.

Здесь используется обычный ``dataclasses``-слой, полностью независимый от
Pydantic-моделей ``aqm``. Это позволяет UI свободно редактировать черновики,
а компилятор (:mod:`qt_studio.compiler`) уже на выходе собирает строгие
``ModProject``/``Quest``/``Dialog``/``Phrase`` из SDK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: Допустимые значения поля ``PhraseNode.speaker``.
SPEAKERS = ("actor", "npc")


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

    def __post_init__(self) -> None:
        if not self.phrases:
            self.phrases.append(PhraseNode(id="p0", speaker="actor", text_ru="..."))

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
    descr_ru: str = ""
    target_alias: str = ""
    start_actions: list[dict[str, Any]] = field(default_factory=list)
    dialogs: list[DialogDraft] = field(default_factory=list)
    transition_conditions: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class QuestDraft:
    """Черновик квеста — центральная сущность рабочей зоны."""

    id: str
    title_ru: str = "Новый квест"
    descr_ru: str = ""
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

    def __post_init__(self) -> None:
        if self.reward_item_count < 1:
            self.reward_item_count = 1
        if self.reward_money < 0:
            self.reward_money = 0
        if not self.stages:
            self.stages.append(self.make_stage())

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
    """Рабочая зона: имя папки проекта и набор квестов."""

    workspace_name: str
    quests: list[QuestDraft] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.quests:
            self.quests.append(make_default_quest(self.workspace_name))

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
                        actions=[{"type": "give_task"}],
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
    "PhraseNode",
    "QuestDraft",
    "SPEAKERS",
    "StageDraft",
    "WorkspaceProject",
    "make_default_quest",
    "make_default_workspace",
    "make_identifier",
]
