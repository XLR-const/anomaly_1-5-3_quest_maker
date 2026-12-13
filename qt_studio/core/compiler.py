"""Компилятор черновиков Qt Studio в реальные модели SDK ``aqm``.

Модуль решает две задачи:

* :func:`build_mod_project` детерминированно собирает ``ModProject``;
* :func:`generate_python_code` печатает читаемый автономный Python-скрипт,
  который при запуске возвращает такой же валидный ``ModProject``.
"""

from __future__ import annotations

import copy
import re
import sqlite3
import sys
import textwrap
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from aqm import (
    ClearSmart,
    get_default_db_path,
    CompleteTask,
    CustomNpc,
    CustomSquad,
    DescrVariant,
    Dialog,
    DontHasInfo,
    GiveInfo,
    GiveItem,
    GiveMoney,
    GiveTask,
    HasInfo,
    HasItem,
    HasMoney,
    ModProject,
    Phrase,
    Quest,
    QuestCondlist,
    RemoveInfo,
    RemoveItem,
    RemoveSquad,
    SetTarget,
    SmartOwner,
    SpawnNpcItem,
    SpawnSquad,
    Stage,
    TakeItem,
    TakeMoney,
    TargetVariant,
    WarfareCapture,
)

from qt_studio.core.io_project import normalize_dialog_rules_to_actor
from qt_studio.core.models import (
    DialogDraft,
    PhraseNode,
    QuestDraft,
    StageDraft,
    WorkspaceProject,
    make_default_quest,
    make_identifier,
)

# ---------------------------------------------------------------------------
# Логи студии и сообщения валидатора
# ---------------------------------------------------------------------------


def studio_log_path() -> Path:
    """Возвращает путь ``qt_studio/logs/studio.log`` и создаёт папку."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent / "qt_studio"
    else:
        base = Path(__file__).resolve().parents[1]
    path = base / "logs" / "studio.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


_STAGE_MESSAGE_RE = re.compile(
    r"(?P<lead>(?:в\s+квесте|квест)\s+['\"](?P<quest>[^'\"]+)['\"][^,]*,\s*)"
    r"этап\s+(?P<index>\d+)"
    r"(?P<tail>\s*\((?:on_start_actions|on_complete_actions)\))"
)


def format_validation_message(
    workspace: WorkspaceProject, message: str
) -> str:
    """Переводит внутренний 0-based этап aqm в пользовательский номер и название."""
    text = str(message)

    def replace(match: re.Match[str]) -> str:
        quest_id = match.group("quest")
        try:
            index = int(match.group("index"))
        except (TypeError, ValueError):
            return match.group(0)
        quest = next(
            (item for item in workspace.quests if _text(item.id) == quest_id),
            None,
        )
        title = ""
        if quest is not None and 0 <= index < len(quest.stages):
            title = _text(quest.stages[index].title_ru)
        label = f"этап {index + 1}"
        if title:
            label += f" «{title}»"
        return f"{match.group('lead')}{label}{match.group('tail')}"

    return _STAGE_MESSAGE_RE.sub(replace, text)


# ---------------------------------------------------------------------------
# Нормализация значений
# ---------------------------------------------------------------------------


def _text(value: Any) -> str:
    """Возвращает безопасную обрезанную строку."""
    return str(value or "").strip()


def _int(value: Any, default: int = 0, minimum: int | None = None) -> int:
    """Приводит значение к int и при необходимости ограничивает снизу."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        number = default
    if minimum is not None and number < minimum:
        number = minimum
    return number


def _unique(value: str, used: set[str], fallback: str) -> str:
    """Делает идентификатор уникальным в пределах проекта."""
    base = value or fallback
    candidate = base
    index = 2
    while candidate in used:
        candidate = f"{base}_{index}"
        index += 1
    used.add(candidate)
    return candidate


# ---------------------------------------------------------------------------
# Условия и действия
# ---------------------------------------------------------------------------


def _extras(raw: dict[str, Any], *known: str) -> dict[str, Any]:
    """Возвращает нестандартные поля правила для ``extra='allow'``."""
    skip = {"type", *known}
    return {key: value for key, value in raw.items() if key not in skip}


def _condition_from_dict(raw: dict[str, Any]) -> Any | None:
    """Собирает Pydantic-условие; неполные строки безопасно пропускаются."""
    if not isinstance(raw, dict):
        return None
    kind = _text(raw.get("type"))
    try:
        if kind == "has_info":
            info = _text(raw.get("info"))
            return HasInfo(info=info, **_extras(raw, "info")) if info else None
        if kind == "dont_has_info":
            info = _text(raw.get("info"))
            return (
                DontHasInfo(info=info, **_extras(raw, "info"))
                if info
                else None
            )
        if kind == "has_item":
            alias = _text(raw.get("item_alias"))
            return (
                HasItem(
                    item_alias=alias,
                    count=_int(raw.get("count"), 1, 1),
                    **_extras(raw, "item_alias", "count"),
                )
                if alias
                else None
            )
        if kind == "has_money":
            return HasMoney(
                amount=_int(raw.get("amount"), 0, 0),
                **_extras(raw, "amount"),
            )
        if kind == "smart_owner":
            alias = _text(raw.get("smart_alias"))
            faction = _text(raw.get("faction"))
            return (
                SmartOwner(
                    smart_alias=alias,
                    faction=faction,
                    **_extras(raw, "smart_alias", "faction"),
                )
                if alias and faction
                else None
            )
    except (TypeError, ValueError):
        return None
    return None


def _action_from_dict(
    raw: dict[str, Any],
    quest_id: str,
    squad_aliases: dict[str, str] | None = None,
) -> Any | None:
    """Собирает Pydantic-действие; task_id автоматически привязан к квесту."""
    if not isinstance(raw, dict):
        return None
    aliases = squad_aliases or {}
    kind = _text(raw.get("type"))
    try:
        if kind == "give_task":
            task = _text(raw.get("task_id")) or quest_id
            return GiveTask(task_id=task, **_extras(raw, "task_id"))
        if kind == "complete_task":
            task = _text(raw.get("task_id")) or quest_id
            return CompleteTask(task_id=task, **_extras(raw, "task_id"))

        if kind == "start_next_quest":
            # С промежуточным этапом открываем следующий квест внутренним
            # поршнем перехода; без него сразу выдаём целевой квест.
            if quest_id and bool(raw.get("add_bridge_stage")):
                return GiveInfo(info=f"{quest_id}_bridge_ready")
            target = _text(raw.get("target_quest_id"))
            return GiveTask(task_id=target) if target else None

        if kind == "give_info":
            info = _text(raw.get("info"))
            return (
                GiveInfo(info=info, **_extras(raw, "info")) if info else None
            )
        if kind == "remove_info":
            info = _text(raw.get("info"))
            return (
                RemoveInfo(info=info, **_extras(raw, "info")) if info else None
            )

        if kind in {"give_item", "remove_item", "take_item"}:
            alias = _text(raw.get("item_alias"))
            if not alias:
                return None
            count = _int(raw.get("count"), 1, 1)
            # UI-тип «Забрать предмет» (remove_item) и take_item должны
            # изымать предмет именно из инвентаря игрока (actor), поэтому
            # оба компилируются в TakeItem, а не в RemoveItem.
            cls = GiveItem if kind == "give_item" else TakeItem
            return cls(
                item_alias=alias,
                count=count,
                **_extras(raw, "item_alias", "count"),
            )

        if kind in {"give_money", "take_money"}:
            amount = _int(raw.get("amount"), 0, 0)
            cls = GiveMoney if kind == "give_money" else TakeMoney
            return cls(amount=amount, **_extras(raw, "amount"))

        if kind == "spawn_squad":
            squad = aliases.get(_text(raw.get("squad_alias")), _text(raw.get("squad_alias")))
            smart = _text(raw.get("smart_alias"))
            if not squad or not smart:
                return None
            mode = _text(raw.get("mode")).lower()
            return SpawnSquad(
                squad_alias=squad,
                smart_alias=smart,
                mode="story" if mode == "story" else "warfare",
                **_extras(raw, "squad_alias", "smart_alias", "mode"),
            )

        if kind == "clear_smart":
            smart = _text(raw.get("smart_alias"))
            if not smart:
                return None
            faction = _text(raw.get("faction"))
            keep = raw.get("keep_story_ids") or []
            if isinstance(keep, str):
                keep = [item.strip() for item in keep.split(",") if item.strip()]
            return ClearSmart(
                smart_alias=smart,
                faction=faction or None,
                keep_story_ids=list(keep),
                allow_giver_smart=bool(raw.get("allow_giver_smart", False)),
                **_extras(
                    raw,
                    "smart_alias",
                    "faction",
                    "keep_story_ids",
                    "allow_giver_smart",
                ),
            )

        if kind == "spawn_npc_item":
            item = _text(raw.get("item_alias"))
            raw_target = _text(raw.get("target_alias"))
            target = aliases.get(raw_target, raw_target)
            if not item or not target:
                return None
            return SpawnNpcItem(
                item_alias=item,
                target_alias=target,
                count=_int(raw.get("count"), 1, 1),
                **_extras(raw, "item_alias", "target_alias", "count"),
            )

        if kind == "set_target":
            raw_squad = _text(raw.get("squad_alias"))
            squad = aliases.get(raw_squad, raw_squad)
            smart = _text(raw.get("smart_alias"))
            if not squad or not smart:
                return None
            return SetTarget(
                squad_alias=squad,
                smart_alias=smart,
                **_extras(raw, "squad_alias", "smart_alias"),
            )

        if kind == "remove_squad":
            raw_squad = _text(raw.get("squad_alias"))
            squad = aliases.get(raw_squad, raw_squad)
            return (
                RemoveSquad(
                    squad_alias=squad,
                    **_extras(raw, "squad_alias"),
                )
                if squad
                else None
            )
    except (TypeError, ValueError):
        return None
    return None


def _conditions(raw_items: Iterable[dict[str, Any]]) -> list[Any]:
    """Преобразует список словарей в валидные условия."""
    result: list[Any] = []
    for raw in raw_items or []:
        condition = _condition_from_dict(raw)
        if condition is not None:
            result.append(condition)
    return result


def _actions(
    raw_items: Iterable[dict[str, Any]],
    quest_id: str,
    squad_aliases: dict[str, str] | None = None,
) -> list[Any]:
    """Преобразует список словарей в валидные действия."""
    result: list[Any] = []
    for raw in raw_items or []:
        action = _action_from_dict(raw, quest_id, squad_aliases)
        if action is not None:
            result.append(action)
    return result


# ---------------------------------------------------------------------------
# Диалоги
# ---------------------------------------------------------------------------


def _walk_bfs(roots: Iterable[PhraseNode]) -> list[PhraseNode]:
    """Обходит лес реплик в ширину, пропуская повторные ссылки."""
    ordered: list[PhraseNode] = []
    seen: set[int] = set()
    queue: deque[PhraseNode] = deque(roots)
    while queue:
        node = queue.popleft()
        marker = id(node)
        if marker in seen:
            continue
        seen.add(marker)
        ordered.append(node)
        queue.extend(node.children)
    return ordered


def _completion_limit(draft: DialogDraft) -> int:
    """Возвращает лимит сдач: 0 — бесконечно, N — максимум N."""
    mode = _text(getattr(draft, "mode", "repeatable"))
    if mode in {"one_time", "side_task_once"}:
        return 1
    try:
        return max(0, int(getattr(draft, "max_completions", 0) or 0))
    except (TypeError, ValueError):
        return 0


def _has_action(node: PhraseNode, action_type: str) -> bool:
    """True, если среди действий реплики есть указанный тип."""
    return any(
        isinstance(item, dict) and _text(item.get("type")) == action_type
        for item in node.actions
    )


def _append_action_once(
    node: PhraseNode, action_type: str, info: str
) -> None:
    """Добавляет действие, если такого ещё нет."""
    if not info:
        return
    if any(
        isinstance(item, dict)
        and _text(item.get("type")) == action_type
        and _text(item.get("info")) == info
        for item in node.actions
    ):
        return
    node.actions.append({"type": action_type, "info": info})


def _add_condition_once(node: PhraseNode, condition_type: str, info: str) -> None:
    """Добавляет условие реплики, если такого ещё нет."""
    if not info:
        return
    if any(
        isinstance(item, dict)
        and _text(item.get("type")) == condition_type
        and _text(item.get("info")) == info
        for item in node.conditions
    ):
        return
    node.conditions.append({"type": condition_type, "info": info})


def _apply_completion_chain(
    roots: list[PhraseNode], base_id: str, limit: int
) -> None:
    """Разворачивает реплики завершения в цепочку поршней ``_done_k``.

    При ``limit == 1`` на листе ставится ``GiveInfo(base_done)``; при
    ``limit > 1`` каждый лист завершения клонируется N раз: k-я копия
    требует ``HasInfo(_done_{k-1})`` + ``DontHasInfo(_done_k)`` и выдаёт
    ``_done_k``. Диалог закрывается только после N сдач.
    """
    if limit <= 0 or not base_id:
        return

    def completes(node: PhraseNode) -> bool:
        return not node.children and _has_action(node, "complete_task")

    root_ids = {id(root) for root in roots}

    def is_leaf(node: PhraseNode) -> bool:
        if completes(node):
            return True
        if node.children:
            return False
        # Пустые листья — ветки отказа игрока: их нельзя закрывать
        # поршнем ``_done``, иначе диалог заблокируется навсегда.
        # Исключение — единственная корневая реплика без ветвления.
        return bool(node.actions) or (
            len(roots) == 1 and id(node) in root_ids
        )

    if limit == 1:
        for root in roots:
            for node in root.walk():
                if is_leaf(node):
                    _append_action_once(node, "give_info", f"{base_id}_done")
        return

    def variant(node: PhraseNode, index: int) -> PhraseNode:
        clone = copy.deepcopy(node)
        clone.id = f"{node.id}_{index}"
        if index > 1:
            _add_condition_once(
                clone, "has_info", f"{base_id}_done_{index - 1}"
            )
        _add_condition_once(
            clone, "dont_has_info", f"{base_id}_done_{index}"
        )
        _append_action_once(
            clone, "give_info", f"{base_id}_done_{index}"
        )
        return clone

    def expand(node: PhraseNode) -> list[PhraseNode]:
        if not node.children and is_leaf(node):
            return [variant(node, index) for index in range(1, limit + 1)]
        node.children = [
            child
            for original in node.children
            for child in expand(original)
        ]
        return [node]

    roots[:] = [node for root in roots for node in expand(root)]


def _apply_side_task_guards(draft: DialogDraft, task_id: str) -> None:
    """Блокирует повторное взятие уже активного побочного задания."""
    active_info = f"{task_id}_active"
    if not draft.phrases:
        return
    _add_condition_once(
        draft.phrases[0], "dont_has_info", active_info
    )
    for root in draft.phrases:
        for node in root.walk():
            if _has_action(node, "give_task"):
                _append_action_once(node, "give_info", active_info)
            if _has_action(node, "complete_task"):
                _append_action_once(node, "remove_info", active_info)


def _build_dialog(
    draft: DialogDraft,
    dialog_id: str,
    quest_id: str,
    giver_npc: str,
    role: str | None,
    npc_location: str | None,
    task_id: str | None = None,
    drop_complete_refs: set[str] | None = None,
    squad_aliases: dict[str, str] | None = None,
) -> Dialog:
    """Собирает ``Dialog`` с BFS-нумерацией реплик и ``next_phrases``."""
    roots = list(draft.phrases) or [
        PhraseNode(id="p0", speaker="actor", text_ru="...")
    ]
    mode = _text(getattr(draft, "mode", "repeatable"))
    # Действия реплик свободного диалога должны ссылаться на его задачу,
    # а не на первый квест рабочей зоны.
    action_task_id = task_id or quest_id or ""
    base_id = _text(draft.id) or dialog_id
    limit = _completion_limit(draft)
    precondition_items = [dict(item) for item in draft.preconditions]
    # Проверка предметов на уровне всего диалога заставляет SDK считать
    # диалог сдачи диалогом взятия (can_take) и скрывать его, пока задание
    # активно. Переносим такие условия в реплики, оставляя в диалоге
    # информационные предусловия и корректный can_turn_in.
    if role == "turnin":
        moved = [
            item
            for item in precondition_items
            if _text(item.get("type")) not in {"has_info", "dont_has_info"}
        ]
        if moved:
            precondition_items = [
                item for item in precondition_items if item not in moved
            ]
            for root in roots:
                for item in moved:
                    if item not in root.conditions:
                        root.conditions.append(dict(item))
    if limit > 0:
        guard = (
            f"{base_id}_done" if limit == 1 else f"{base_id}_done_{limit}"
        )
        if not any(
            _text(item.get("type")) == "dont_has_info"
            and _text(item.get("info")) == guard
            for item in precondition_items
            if isinstance(item, dict)
        ):
            precondition_items.append(
                {"type": "dont_has_info", "info": guard}
            )
    _apply_completion_chain(roots, base_id, limit)
    # В X-Ray одна корневая реплика всё равно показывается в меню NPC, даже
    # если её условие ложно. Дублируем предусловия такой реплики на уровень
    # диалога, чтобы строка диалога скрывалась до выполнения условий.
    if role == "turnin" and len(roots) == 1:
        for item in roots[0].conditions:
            if not isinstance(item, dict):
                continue
            if dict(item) not in precondition_items:
                precondition_items.append(dict(item))

    ordered = _walk_bfs(roots)
    # В X-Ray чётные ID принадлежат actor, нечётные — npc. Нумеруем
    # строго по говорящему и пересчитываем все <next>-ссылки.
    numbers: dict[int, int] = {}
    actor_next = 0
    npc_next = 1
    for node in ordered:
        if _text(node.speaker).lower() == "npc":
            numbers[id(node)] = npc_next
            npc_next += 2
        else:
            numbers[id(node)] = actor_next
            actor_next += 2

    phrases: dict[int, Phrase] = {}
    for node in ordered:
        number = numbers[id(node)]
        next_ids = [
            numbers[id(child)]
            for child in node.children
            if id(child) in numbers
        ]
        node_actions = [dict(item) for item in node.actions]
        if drop_complete_refs:
            node_actions = [
                item
                for item in node_actions
                if not (
                    _text(item.get("type")) == "complete_task"
                    and (
                        not _text(item.get("task_id"))
                        or _text(item.get("task_id")) in drop_complete_refs
                    )
                )
            ]
        phrases[number] = Phrase(
            id=number,
            text_ru=node.text_ru,
            text_en=_text(node.text_en) or node.text_ru,
            next_phrases=next_ids,
            preconditions=_conditions(node.conditions),
            actions=_actions(node_actions, action_task_id, squad_aliases),
        )

    return Dialog(
        id=dialog_id,
        npc_id=_text(draft.npc_id) or giver_npc or None,
        npc_location=npc_location,
        task_id=(task_id or quest_id or None),
        role=role,
        preconditions=_conditions(precondition_items),
        phrases=phrases,
    )


_LOCATION_PREFIXES = {
    "esc": "escape",
    "zat": "zaton",
    "jup": "jupiter",
    "pri": "pripyat",
    "agr": "agroprom",
    "dc": "deadcity",
    "cit": "deadcity",
    "gen": "generators",
    "lim": "limansk",
}


def _infer_npc_location(npc_id: str) -> str | None:
    """Выводит локацию NPC из технического префикса ID (esc_..., zat_...)."""
    normalized = _text(npc_id).lower()
    prefix = normalized.split("_", 1)[0]
    return _LOCATION_PREFIXES.get(prefix)


def _dialog_has_complete(draft: DialogDraft) -> bool:
    """Проверяет, есть ли в дереве действие завершения квеста."""
    for root in draft.phrases:
        for node in root.walk():
            if any(_text(item.get("type")) == "complete_task" for item in node.actions):
                return True
    return False


def _dialog_has_bridge_next(draft: DialogDraft) -> bool:
    """True, если диалог запускает следующий квест через этап-связку."""
    for root in draft.phrases:
        for node in root.walk():
            for item in node.actions:
                if (
                    isinstance(item, dict)
                    and _text(item.get("type")) == "start_next_quest"
                    and bool(item.get("add_bridge_stage"))
                ):
                    return True
    return False


def _dialog_given_infos(draft: DialogDraft) -> set[str]:
    """Собирает поршни, которые диалог выдаёт действиями ``give_info``."""
    infos: set[str] = set()
    for root in draft.phrases:
        for node in root.walk():
            for item in node.actions:
                if (
                    isinstance(item, dict)
                    and _text(item.get("type")) == "give_info"
                ):
                    info = _text(item.get("info"))
                    if info:
                        infos.add(info)
    return infos


def _ensure_quest_started_info(draft: QuestDraft, info: str) -> None:
    """Гарантирует, что поршень старта выдаётся при взятии квеста."""
    if not info:
        return
    given = _dialog_given_infos(draft.take_dialog)
    for item in draft.on_init_actions:
        if (
            isinstance(item, dict)
            and _text(item.get("type")) == "give_info"
        ):
            given.add(_text(item.get("info")))
    if info in given:
        return
    node = next(
        (
            node
            for node in _walk_draft_phrases(draft.take_dialog)
            if _has_action(node, "give_task")
        ),
        None,
    )
    if node is None:
        node = next(_walk_draft_phrases(draft.take_dialog), None)
    if node is not None:
        node.actions.append({"type": "give_info", "info": info})


def _quest_started_info(draft: QuestDraft, quest_id: str) -> str:
    """Возвращает поршень взятия квеста из take_dialog/on_init.

    Если явный ``taken_info`` не задан, берём ``give_info`` из ветки
    диалога взятия, где выдаётся задание (например, ``loner_fanat_taken``).
    """
    ordered: list[str] = []

    def add(info: Any) -> None:
        value = _text(info)
        if value and value not in ordered:
            ordered.append(value)

    take_nodes = list(_walk_draft_phrases(draft.take_dialog))
    for node in take_nodes:
        if _has_action(node, "give_task"):
            for item in node.actions:
                if (
                    isinstance(item, dict)
                    and _text(item.get("type")) == "give_info"
                ):
                    add(item.get("info"))
    for node in take_nodes:
        for item in node.actions:
            if (
                isinstance(item, dict)
                and _text(item.get("type")) == "give_info"
            ):
                add(item.get("info"))
    for item in draft.on_init_actions:
        if (
            isinstance(item, dict)
            and _text(item.get("type")) == "give_info"
        ):
            add(item.get("info"))
    add(draft.taken_info)
    return ordered[0] if ordered else f"{quest_id}_started"


def _walk_draft_phrases(draft: DialogDraft):
    """Обходит все реплики черновика диалога, включая вложенные ветки."""
    for root in draft.phrases:
        yield from root.walk()


def _iter_action_lists(draft: QuestDraft):
    """Возвращает все изменяемые списки действий текущего квеста."""
    yield draft.on_init_actions
    yield draft.on_complete_actions
    yield draft.on_fail_actions
    for node in _walk_draft_phrases(draft.take_dialog):
        yield node.actions
    for stage in draft.stages:
        yield stage.start_actions
        for dialog in stage.dialogs:
            for node in _walk_draft_phrases(dialog):
                yield node.actions


def _iter_early_action_lists(draft: QuestDraft):
    """Списки действий, выполняемых до сдачи (взятие/старт этапа).

    Завершение в диалоге сдачи (``role="turnin"``) сюда не попадает:
    именно там CompleteTask текущего квеста должен остаться.
    """
    yield draft.on_init_actions
    for node in _walk_draft_phrases(draft.take_dialog):
        yield node.actions
    for stage in draft.stages:
        yield stage.start_actions


def _append_bridge_stage(draft: QuestDraft, raw: dict[str, Any]) -> None:
    """Дописывает в конец квеста этап-связку для перехода к следующему."""
    used = {stage.id for stage in draft.stages}
    number = len(draft.stages) + 1
    while f"s{number}" in used:
        number += 1
    title = _text(raw.get("bridge_title")) or "Подготовить снаряжение"
    descr = _text(raw.get("bridge_descr"))
    target = _text(raw.get("bridge_target_alias"))
    draft.stages.append(
        StageDraft(
            id=f"s{number}",
            title_ru=title,
            title_en=title,
            descr_ru=descr,
            descr_en=descr,
            target_alias=target,
        )
    )


def _attach_bridge_transition(
    draft: QuestDraft, raw: dict[str, Any], info: str
) -> None:
    """Включает переход этапа сдачи на последний этап-связку."""
    if not info:
        return
    stages = list(draft.stages)
    target_index: int | None = None
    for index, stage in enumerate(stages):
        contains_action = any(
            item is raw for item in stage.start_actions
        ) or any(
            item is raw
            for dialog in stage.dialogs
            for node in _walk_draft_phrases(dialog)
            for item in node.actions
        )
        if contains_action:
            target_index = index
            break
    if target_index is None:
        # Действие может жить в диалоге взятия или в on_complete_actions:
        # тогда переход вешаем на последний этап перед добавленной связкой.
        in_other = any(item is raw for item in draft.on_complete_actions) or any(
            item is raw
            for node in _walk_draft_phrases(draft.take_dialog)
            for item in node.actions
        )
        if in_other:
            target_index = max(0, len(stages) - 2)
    if target_index is None:
        return
    target_stage = stages[target_index]
    if not any(
        isinstance(item, dict)
        and _text(item.get("type")) == "has_info"
        and _text(item.get("info")) == info
        for item in target_stage.transition_conditions
    ):
        target_stage.transition_conditions.append(
            {"type": "has_info", "info": info}
        )


def _suppress_early_complete(
    draft: QuestDraft, refs: set[str], keep_turnin: bool = False
) -> None:
    """Убирает ранний CompleteTask текущего квеста.

    Завершение в диалогах сдачи сохраняется здесь, чтобы компилятор мог
    определить роль ``turnin`` и этап возврата; при сборке bridge-квеста
    такое действие затем отбрасывается (закрытие делает диалог взятия
    следующего квеста).
    """
    sources = (
        _iter_early_action_lists(draft)
        if keep_turnin
        else _iter_action_lists(draft)
    )
    for actions in sources:
        kept: list[dict[str, Any]] = []
        for raw in actions:
            if isinstance(raw, dict) and _text(raw.get("type")) == "complete_task":
                task = _text(raw.get("task_id"))
                if not task or task in refs:
                    continue
            kept.append(raw)
        actions[:] = kept


def _inject_chain_into_take(
    draft: QuestDraft,
    infos: list[str],
) -> None:
    """Готовит диалог взятия целевого квеста: только условия HasInfo."""
    roots = list(draft.take_dialog.phrases)
    if not roots:
        return
    root = roots[0]
    for info in infos:
        if info and not any(
            _text(item.get("type")) == "has_info"
            and _text(item.get("info")) == info
            for item in root.conditions
            if isinstance(item, dict)
        ):
            root.conditions.append({"type": "has_info", "info": info})


def _inject_init_complete(
    draft: QuestDraft, completes: list[str]
) -> None:
    """Закрывает предыдущие квесты при взятии следующего (on_init_actions)."""
    for task_id in completes:
        if not task_id:
            continue
        if any(
            isinstance(item, dict)
            and _text(item.get("type")) == "complete_task"
            and _text(item.get("task_id")) == task_id
            for item in draft.on_init_actions
        ):
            continue
        draft.on_init_actions.append(
            {"type": "complete_task", "task_id": task_id}
        )


# ---------------------------------------------------------------------------
# Квесты и проект
# ---------------------------------------------------------------------------


def _faction_for_squad(squad_id: str) -> str:
    """Угадывает фракцию по ID отряда, иначе возвращает ``stalker``."""
    lowered = _text(squad_id).lower()
    for token, faction in (
        ("bandit", "bandit"),
        ("dolg", "dolg"),
        ("freedom", "freedom"),
        ("csky", "csky"),
        ("monolith", "monolith"),
        ("killer", "killer"),
        ("ecolog", "ecolog"),
        ("renegade", "renegade"),
        ("military", "military"),
        ("army", "army"),
        ("zombie", "zombied"),
    ):
        if token in lowered:
            return faction
    return "stalker"


def _death_squad_id(
    quest_id: str, stage_index: int, squad_id: str, used: set[str]
) -> str:
    """Собирает уникальный ID кастомного отряда с ``on_death``."""
    base = make_identifier(
        f"{quest_id}_{stage_index}_{squad_id}_dead", fallback="squad_dead"
    )
    return _unique(base, used, "squad_dead")


def _build_stage(
    draft: StageDraft,
    stage_id: int,
    quest_id: str,
    giver_npc: str,
    target_squad_id: str | None = None,
    squad_aliases: dict[str, str] | None = None,
) -> Stage:
    """Собирает один ``Stage`` и его диалоги через общий реестр проекта."""
    return Stage(
        id=stage_id,
        title_ru=draft.title_ru,
        title_en=_text(draft.title_en) or draft.title_ru,
        descr_ru=draft.descr_ru,
        descr_en=_text(draft.descr_en) or draft.descr_ru,
        msg_complete_ru=draft.msg_complete_ru or None,
        msg_complete_en=draft.msg_complete_en or None,
        target_alias=_text(draft.target_alias),
        target_squad_id=target_squad_id,
        on_start_actions=_actions(draft.start_actions, quest_id, squad_aliases),
        descr_variants=[
            DescrVariant.model_validate(item) for item in draft.descr_variants
        ],
        target_variants=[
            TargetVariant.model_validate(item) for item in draft.target_variants
        ],
        warfare_capture=(
            WarfareCapture.model_validate(draft.warfare_capture)
            if draft.warfare_capture
            else None
        ),
    )


def _build_quest(
    draft: QuestDraft,
    quest_id: str,
    used_dialog_ids: set[str],
    strip_turnin_complete: bool = False,
    bridge_info: str | None = None,
    entity_aliases: dict[str, str] | None = None,
) -> tuple[Quest, list[Dialog], dict[str, CustomSquad]]:
    """Собирает квест и все связанные с ним диалоги."""
    giver = _text(draft.giver_npc)
    npc_location = _infer_npc_location(giver)
    stage_drafts = list(draft.stages) or [StageDraft(id="s1", title_ru="Этап 1")]

    dialogs: list[Dialog] = []
    dialog_ids: list[str] = []
    squads: dict[str, CustomSquad] = {}
    used_squad_ids: set[str] = set()
    global_aliases = dict(entity_aliases or {})

    take_id = _unique(
        make_identifier(draft.take_dialog.id, fallback=f"{quest_id}_take"),
        used_dialog_ids,
        f"{quest_id}_take",
    )
    started_info = _quest_started_info(draft, quest_id)
    _ensure_quest_started_info(draft, started_info)
    take_dialog = _build_dialog(
        draft.take_dialog,
        take_id,
        quest_id,
        giver,
        role="take",
        npc_location=npc_location,
        squad_aliases=global_aliases,
    )
    dialogs.append(take_dialog)
    dialog_ids.append(take_id)

    stages: dict[int, Stage] = {}
    transfer_conditions: dict[int, dict[str, list[Any]]] = {}
    completion_stage: int | None = None

    for stage_index, stage_draft in enumerate(stage_drafts):
        target_squad_id: str | None = _text(stage_draft.target_squad_id) or None
        squad_aliases: dict[str, str] = {}
        transition_items: list[dict[str, Any]] = []
        stage_transition_infos = {
            _text(raw.get("info"))
            for raw in stage_draft.transition_conditions or []
            if isinstance(raw, dict)
            and _text(raw.get("type")) == "has_info"
            and _text(raw.get("info"))
        }
        earlier_stage_infos = {
            _text(raw.get("info"))
            for previous in stage_drafts[:stage_index]
            for raw in previous.transition_conditions or []
            if isinstance(raw, dict)
            and _text(raw.get("type")) == "has_info"
            and _text(raw.get("info"))
        }
        later_stage_infos = {
            _text(raw.get("info"))
            for following in stage_drafts[stage_index + 1 :]
            for raw in following.transition_conditions or []
            if isinstance(raw, dict)
            and _text(raw.get("type")) == "has_info"
            and _text(raw.get("info"))
        }
        for raw in stage_draft.transition_conditions or []:
            if isinstance(raw, dict) and _text(raw.get("type")) == "squad_dead":
                squad_id = _text(raw.get("squad_id"))
                # Без ручного поршня гибели переход этапа молча ломался:
                # всегда создаём отряд с дефолтным ``<squad_id>_dead``.
                death_info = _text(raw.get("death_info")) or (
                    f"{squad_id}_dead" if squad_id else ""
                )
                if squad_id:
                    target_squad_id = squad_id
                    custom_id = _death_squad_id(
                        quest_id, stage_index, squad_id, used_squad_ids
                    )
                    squads[custom_id] = CustomSquad(
                        id=custom_id,
                        faction=_faction_for_squad(squad_id),
                        template_squad_id=squad_id,
                        death_infos=[death_info],
                    )
                    target_squad_id = custom_id
                    squad_aliases[squad_id] = custom_id
            else:
                transition_items.append(raw)

        action_aliases = {**global_aliases, **squad_aliases}
        stage = _build_stage(
            stage_draft,
            stage_index,
            quest_id,
            giver,
            target_squad_id=target_squad_id,
            squad_aliases=action_aliases,
        )
        stages[stage_index] = stage

        for dialog_index, dialog_draft in enumerate(stage_draft.dialogs, start=1):
            fallback = f"{quest_id}_stage{stage_index}_dialog{dialog_index}"
            dialog_id = _unique(
                make_identifier(dialog_draft.id, fallback=fallback),
                used_dialog_ids,
                fallback,
            )
            dialog_infos = _dialog_given_infos(dialog_draft)
            gives_stage_info = bool(dialog_infos & stage_transition_infos)
            role = (
                "turnin"
                if _dialog_has_complete(dialog_draft)
                or _dialog_has_bridge_next(dialog_draft)
                or gives_stage_info
                else "branch"
            )
            if role == "turnin" and (
                completion_stage is None or stage_index < completion_stage
            ):
                completion_stage = stage_index
            drop_refs = (
                {_text(draft.id), quest_id}
                if strip_turnin_complete and role == "turnin"
                else set()
            )
            dialog = _build_dialog(
                dialog_draft,
                dialog_id,
                quest_id,
                giver,
                role,
                npc_location,
                drop_complete_refs=drop_refs,
                squad_aliases=action_aliases,
            )
            # Диалоги этапов доступны только после взятия родительского
            # квеста и исчезают после его завершения. Для сдачи дополнительно
            # требуем выполнения перехода текущего этапа (stage_idx).
            parent_conditions: list[Any] = [
                HasInfo(info=started_info),
                DontHasInfo(
                    info=_text(draft.complete_info) or f"{quest_id}_done"
                ),
            ]
            if role == "turnin":
                blocked = {
                    item.info
                    for item in dialog.preconditions
                    if isinstance(item, DontHasInfo)
                }
                if bridge_info:
                    blocked.add(bridge_info)
                for info in sorted(stage_transition_infos):
                    if not info or info in blocked:
                        continue
                    # Поршень, который диалог выдаёт сам, нельзя требовать:
                    # иначе диалог никогда не откроется. До сдачи его нет,
                    # после сдачи он появляется — значит нужен DontHasInfo.
                    if info in dialog_infos:
                        parent_conditions.append(DontHasInfo(info=info))
                    else:
                        parent_conditions.append(HasInfo(info=info))
                # Точная привязка к stage_idx: предыдущие переходы уже
                # выполнены, последующие — ещё нет.
                for info in sorted(
                    earlier_stage_infos - stage_transition_infos
                ):
                    if info and info not in blocked:
                        parent_conditions.append(HasInfo(info=info))
                for info in sorted(
                    later_stage_infos - stage_transition_infos
                ):
                    if info and info not in blocked and info not in dialog_infos:
                        parent_conditions.append(DontHasInfo(info=info))
            for condition in parent_conditions:
                if not condition.info:
                    continue
                if any(
                    type(item) is type(condition)
                    and item.info == condition.info
                    for item in dialog.preconditions
                ):
                    continue
                dialog.preconditions.append(condition)
            # После сдачи первого квеста выдаётся bridge_ready: диалог
            # сдачи должен сразу исчезнуть, оставив в КПК этап-связку.
            if (
                bridge_info
                and _dialog_has_bridge_next(dialog_draft)
                and not any(
                    isinstance(item, DontHasInfo)
                    and item.info == bridge_info
                    for item in dialog.preconditions
                )
            ):
                dialog.preconditions.append(DontHasInfo(info=bridge_info))
            dialogs.append(dialog)
            dialog_ids.append(dialog_id)

        transition = _conditions(transition_items)
        fail_transition = _conditions(stage_draft.fail_conditions)
        if transition or fail_transition:
            transfer_conditions[stage_index] = {}
            if transition:
                transfer_conditions[stage_index]["complete"] = transition
            if fail_transition:
                transfer_conditions[stage_index]["fail"] = fail_transition

    # Диалог сдачи привязан к этапу возврата перед этапом-связкой
    # (stage == last_idx - 1), а не к последнему этапу квеста.
    if bridge_info and len(stage_drafts) >= 2:
        completion_stage = len(stage_drafts) - 2

    reward_item = _text(draft.reward_item)
    quest = Quest(
        id=quest_id,
        npc_id=giver or None,
        giver_npc_id=giver or None,
        npc_location=npc_location,
        dialog_id=dialog_ids[0] if dialog_ids else None,
        dialog_ids=dialog_ids,
        title_ru=draft.title_ru or "Без названия",
        title_en=(
            _text(draft.title_en)
            or draft.title_ru
            or "Untitled"
        ),
        descr_ru=draft.descr_ru,
        descr_en=_text(draft.descr_en) or draft.descr_ru,
        is_storyline=draft.is_storyline,
        requires_warfare=draft.requires_warfare,
        reward_money=draft.reward_money if draft.reward_money > 0 else None,
        reward_item_alias=reward_item or None,
        reward_item_count=max(1, draft.reward_item_count),
        stages=stages,
        return_to_giver_stage=completion_stage,
        transfer_conditions=transfer_conditions,
        on_init_actions=_actions(
            draft.on_init_actions, quest_id, global_aliases
        ),
        on_complete_actions=_actions(
            draft.on_complete_actions, quest_id, global_aliases
        ),
        on_fail_actions=_actions(
            draft.on_fail_actions, quest_id, global_aliases
        ),
        taken_info=draft.taken_info or None,
        complete_info=(
            _text(draft.complete_info) or f"{quest_id}_done"
        ),
        available_info=draft.available_info or None,
        done_info=draft.done_info or None,
        cleanup_infos=list(draft.cleanup_infos),
        extra_condlists=[
            QuestCondlist.model_validate(item) for item in draft.extra_condlists
        ],
    )
    return quest, dialogs, squads


def _build_free_dialog(
    draft: DialogDraft,
    dialog_id: str,
    used_dialog_ids: set[str],
    task_id: str | None = None,
    entity_aliases: dict[str, str] | None = None,
) -> Dialog:
    """Собирает свободный диалог NPC с ``task_id=None`` или ID побочки."""
    unique_id = _unique(
        dialog_id or make_identifier(draft.id, fallback="free_dialog"),
        used_dialog_ids,
        "free_dialog",
    )
    giver = _text(draft.npc_id)
    return _build_dialog(
        draft,
        unique_id,
        "",
        giver,
        role=None,
        npc_location=_infer_npc_location(giver),
        task_id=task_id or "",
        squad_aliases=entity_aliases,
    )


def _build_side_task_quest(
    draft: DialogDraft,
    quest_id: str,
    dialog_id: str,
    mode: str,
) -> Quest:
    """Собирает компактный побочный квест для диалога свободной активности."""
    giver = _text(draft.npc_id)
    title = _text(draft.task_title_ru) or "Побочное задание"
    descr = _text(draft.task_descr_ru)
    stage = Stage(
        id=0,
        title_ru=title,
        title_en=title,
        descr_ru=descr,
        descr_en=descr,
        # Пустая цель не должна превращаться в метку квестодателя.
        target_alias=_text(draft.task_target_alias),
        target_squad_id=None,
        on_start_actions=[],
        descr_variants=[],
        target_variants=[],
        warfare_capture=None,
    )
    return Quest(
        id=quest_id,
        npc_id=giver or None,
        giver_npc_id=giver or None,
        npc_location=_infer_npc_location(giver),
        dialog_id=dialog_id,
        dialog_ids=[dialog_id],
        title_ru=title,
        title_en=title,
        descr_ru=descr,
        descr_en=descr,
        is_storyline=(mode == "side_task_once"),
        requires_warfare=False,
        stages={0: stage},
        transfer_conditions={},
        on_init_actions=[],
        on_complete_actions=[],
        on_fail_actions=[],
        complete_info=f"{quest_id}_done",
    )


def _entity_id_with_prefix(
    entity_id: str,
    mod_id: str,
    aliases: dict[str, str],
    existing_ids: set[str] | None = None,
) -> str:
    """Добавляет префикс ``<mod_id>_`` к старому ID кастомной сущности."""
    value = _text(entity_id)
    if not value or not mod_id:
        return value
    prefix = f"{mod_id}_"
    if value.startswith(prefix):
        return value
    # Уже существующее пространство имён (mymod_relay_squad) или
    # вложенный ID (custom_mod_envoy -> custom_mod_envoy_squad)
    # не дублируем: префикс нужен только «простым» старым ID.
    if value.count("_") >= 2:
        return value
    known = existing_ids or set()
    if any(
        other != value and other.startswith(f"{value}_")
        for other in known
    ):
        return value
    normalized = f"{prefix}{value}"
    aliases[value] = normalized
    return normalized


def _custom_npcs(
    workspace: WorkspaceProject,
    mod_id: str = "",
    aliases: dict[str, str] | None = None,
    existing_ids: set[str] | None = None,
) -> dict[str, CustomNpc]:
    """Валидирует кастомных NPC и нормализует их ID до ``<mod_id>_``."""
    result: dict[str, CustomNpc] = {}
    alias_map = aliases if aliases is not None else {}
    for raw in workspace.custom_npcs or []:
        if not isinstance(raw, dict):
            continue
        npc = CustomNpc.model_validate(dict(raw))
        new_id = _entity_id_with_prefix(
            npc.id, mod_id, alias_map, existing_ids
        )
        if new_id != npc.id:
            data = npc.model_dump()
            data["id"] = new_id
            if _text(data.get("story_id")) == npc.id:
                data["story_id"] = new_id
            npc = CustomNpc.model_validate(data)
        result[npc.id] = npc
    return result


def _custom_squads(
    workspace: WorkspaceProject,
    mod_id: str = "",
    aliases: dict[str, str] | None = None,
    existing_ids: set[str] | None = None,
) -> dict[str, CustomSquad]:
    """Валидирует кастомные отряды и нормализует их ID до ``<mod_id>_``."""
    result: dict[str, CustomSquad] = {}
    alias_map = aliases if aliases is not None else {}
    for raw in workspace.custom_squads or []:
        if not isinstance(raw, dict):
            continue
        squad = CustomSquad.model_validate(dict(raw))
        new_id = _entity_id_with_prefix(
            squad.id, mod_id, alias_map, existing_ids
        )
        if new_id != squad.id:
            data = squad.model_dump()
            data["id"] = new_id
            if _text(data.get("story_id")) == squad.id:
                data["story_id"] = new_id
            squad = CustomSquad.model_validate(data)
        result[squad.id] = squad
    return result


def _apply_entity_aliases_to_draft(
    draft: QuestDraft, aliases: dict[str, str]
) -> None:
    """Подменяет старые ID кастомных NPC/отрядов во всех ссылках квеста."""
    if not aliases:
        return

    def apply(value: Any) -> str:
        text = _text(value)
        return aliases.get(text, text)

    draft.giver_npc = apply(draft.giver_npc)
    if draft.take_dialog.npc_id:
        draft.take_dialog.npc_id = apply(draft.take_dialog.npc_id)
    for stage in draft.stages:
        if stage.target_alias:
            stage.target_alias = apply(stage.target_alias)
        if stage.target_squad_id:
            stage.target_squad_id = apply(stage.target_squad_id)
        for raw in stage.transition_conditions or []:
            if isinstance(raw, dict) and _text(raw.get("type")) == "squad_dead":
                raw["squad_id"] = apply(raw.get("squad_id"))
        capture = stage.warfare_capture
        if isinstance(capture, dict):
            for key in ("enemy_squad_alias", "ally_squad_alias"):
                if capture.get(key):
                    capture[key] = apply(capture[key])
        for dialog in stage.dialogs:
            if dialog.npc_id:
                dialog.npc_id = apply(dialog.npc_id)
    for actions in _iter_action_lists(draft):
        for raw in actions:
            if not isinstance(raw, dict):
                continue
            kind = _text(raw.get("type"))
            if kind in {"spawn_squad", "set_target", "remove_squad"}:
                if raw.get("squad_alias"):
                    raw["squad_alias"] = apply(raw["squad_alias"])
            elif kind == "spawn_npc_item":
                if raw.get("target_alias"):
                    raw["target_alias"] = apply(raw["target_alias"])


def _apply_entity_alias_to_action(
    raw: Any, aliases: dict[str, str]
) -> None:
    """Подменяет ID кастомной сущности в одном действии."""
    if not isinstance(raw, dict) or not aliases:
        return
    kind = _text(raw.get("type"))
    field_name = ""
    if kind in {"spawn_squad", "set_target", "remove_squad"}:
        field_name = "squad_alias"
    elif kind == "spawn_npc_item":
        field_name = "target_alias"
    if not field_name:
        return
    value = _text(raw.get(field_name))
    if value:
        raw[field_name] = aliases.get(value, value)


def _iter_squad_aliases(draft: QuestDraft):
    """Перебирает ID отрядов, на которые ссылаются действия и цели квеста."""
    for actions in _iter_action_lists(draft):
        for raw in actions:
            if not isinstance(raw, dict):
                continue
            kind = _text(raw.get("type"))
            if kind in {"spawn_squad", "remove_squad", "set_target"}:
                alias = _text(raw.get("squad_alias"))
            elif kind == "spawn_npc_item":
                alias = _text(raw.get("target_alias"))
            else:
                alias = ""
            if alias:
                yield alias
    for stage in draft.stages:
        alias = _text(getattr(stage, "target_squad_id", ""))
        if alias:
            yield alias
        for raw in getattr(stage, "transition_conditions", []) or []:
            if isinstance(raw, dict) and _text(raw.get("type")) == "squad_dead":
                alias = _text(raw.get("squad_id"))
                if alias:
                    yield alias
        capture = getattr(stage, "warfare_capture", None)
        if isinstance(capture, dict):
            for key in ("enemy_squad_alias", "ally_squad_alias"):
                alias = _text(capture.get(key))
                if alias:
                    yield alias


@lru_cache(maxsize=1)
def _default_squad_factions() -> dict[str, str]:
    """Читает штатные отряды из встроенной ``anomaly_db.sqlite``."""
    try:
        path = Path(get_default_db_path())
        if not path.is_file():
            return {}
        with sqlite3.connect(path) as conn:
            rows = conn.execute("SELECT id, faction FROM squads").fetchall()
        return {
            _text(row[0]): _text(row[1]) or "stalker"
            for row in rows
            if _text(row[0])
        }
    except Exception:  # noqa: BLE001 - без БД проект всё равно собирается
        return {}


def _standard_squad_faction(
    workspace: WorkspaceProject, squad_id: str
) -> str | None:
    """Возвращает фракцию штатного отряда из БД или палитры."""
    for record in workspace.palette.get("squads", []) or []:
        if _text(record.get("id")) == squad_id:
            return _text(record.get("faction")) or _faction_for_squad(squad_id)
    return _default_squad_factions().get(squad_id)


def _register_standard_squads(
    workspace: WorkspaceProject,
    drafts: list[QuestDraft],
    squads: dict[str, CustomSquad],
) -> None:
    """Добавляет штатные отряды-ссылки, чтобы валидатор не считал их чужими."""
    for draft in drafts:
        for alias in _iter_squad_aliases(draft):
            if not alias or alias in squads:
                continue
            faction = _standard_squad_faction(workspace, alias)
            if faction is None:
                continue
            squad = CustomSquad(
                id=alias, faction=faction, template_squad_id=alias
            )
            object.__setattr__(squad, "_standard_db_squad", True)
            squads[alias] = squad


def strip_standard_squads(project: ModProject) -> ModProject:
    """Убирает штатные отряды-ссылки перед сборкой, не перезаписывая LTX игры."""
    for squad_id in [
        squad_id
        for squad_id, squad in project.squads.items()
        if getattr(squad, "_standard_db_squad", False)
    ]:
        project.squads.pop(squad_id, None)
    return project


def build_mod_project(workspace: WorkspaceProject) -> ModProject:
    """Детерминированно собирает реальный ``ModProject`` из черновика."""
    quests: dict[str, Quest] = {}
    dialogs: dict[str, Dialog] = {}
    # Старые проекты могли хранить кастомные ID без префикса мода:
    # нормализуем их и подменяем все ссылки через карту алиасов.
    mod_id = make_identifier(workspace.workspace_name, fallback="mod")
    entity_aliases: dict[str, str] = {}
    existing_custom_ids = {
        _text(record.get("id"))
        for record in [
            *(workspace.custom_npcs or []),
            *(workspace.custom_squads or []),
        ]
        if isinstance(record, dict) and _text(record.get("id"))
    }
    npcs = _custom_npcs(
        workspace, mod_id, entity_aliases, existing_custom_ids
    )
    squads = _custom_squads(
        workspace, mod_id, entity_aliases, existing_custom_ids
    )
    used_quest_ids: set[str] = set()
    used_dialog_ids: set[str] = set()

    source_quests = copy.deepcopy(
        list(workspace.quests)
        or ([] if workspace.free_dialogs else [make_default_quest()])
    )
    for draft in source_quests:
        _apply_entity_aliases_to_draft(draft, entity_aliases)
        normalize_dialog_rules_to_actor(draft.take_dialog.phrases)
        for stage in draft.stages:
            for dialog in stage.dialogs:
                normalize_dialog_rules_to_actor(dialog.phrases)
    final_quest_ids: list[str] = []
    for index, draft in enumerate(source_quests, start=1):
        final_quest_ids.append(
            _unique(
                make_identifier(draft.id, fallback=f"quest_{index}"),
                used_quest_ids,
                f"quest_{index}",
            )
        )

    index_by_ref: dict[str, int] = {}
    for index, (draft, quest_id) in enumerate(
        zip(source_quests, final_quest_ids)
    ):
        for ref in (_text(draft.id), quest_id):
            if ref:
                index_by_ref.setdefault(ref, index)

    suppressed: set[int] = set()
    bridged: set[int] = set()
    bridge_infos: dict[int, str] = {}
    chain_targets: dict[int, dict[str, list[str]]] = {}
    for index, draft in enumerate(source_quests):
        for actions in _iter_action_lists(draft):
            for raw in list(actions):
                if not isinstance(raw, dict):
                    continue
                if _text(raw.get("type")) != "start_next_quest":
                    continue
                target_ref = _text(raw.get("target_quest_id"))
                target_index = index_by_ref.get(target_ref)
                if target_index is None or target_index == index:
                    continue
                entry = chain_targets.setdefault(
                    target_index, {"infos": [], "completes": []}
                )
                bridge = bool(raw.get("add_bridge_stage"))
                if bridge:
                    suppressed.add(index)
                    info = f"{final_quest_ids[index]}_bridge_ready"
                    bridge_infos[index] = info
                    # Связующий этап у квеста один, даже если из диалога
                    # сдачи стартует несколько следующих квестов.
                    if index not in bridged:
                        _append_bridge_stage(draft, raw)
                        bridged.add(index)
                    _attach_bridge_transition(draft, raw, info)
                    current_id = final_quest_ids[index]
                    is_sub_link = (
                        _text(raw.get("link_role")).lower() == "subquest"
                    )
                    if (
                        not is_sub_link
                        and current_id not in entry["completes"]
                    ):
                        entry["completes"].append(current_id)
                else:
                    info = (
                        _text(draft.complete_info)
                        or f"{final_quest_ids[index]}_done"
                    )
                if info and info not in entry["infos"]:
                    entry["infos"].append(info)

    for index in suppressed:
        draft = source_quests[index]
        _suppress_early_complete(
            draft,
            {_text(draft.id), final_quest_ids[index]},
            keep_turnin=True,
        )
    for index, entry in chain_targets.items():
        _inject_chain_into_take(source_quests[index], entry["infos"])
        _inject_init_complete(source_quests[index], entry["completes"])

    for index, draft in enumerate(source_quests):
        quest_id = final_quest_ids[index]
        quest, quest_dialogs, quest_squads = _build_quest(
            draft,
            quest_id,
            used_dialog_ids,
            strip_turnin_complete=index in suppressed,
            bridge_info=bridge_infos.get(index),
            entity_aliases=entity_aliases,
        )
        quests[quest_id] = quest
        for squad_id, squad in quest_squads.items():
            squads.setdefault(squad_id, squad)
        for dialog in quest_dialogs:
            dialogs[dialog.id] = dialog

    for index, source in enumerate(workspace.free_dialogs or [], start=1):
        draft = copy.deepcopy(source)
        normalize_dialog_rules_to_actor(draft.phrases)
        if draft.npc_id and entity_aliases:
            draft.npc_id = entity_aliases.get(draft.npc_id, draft.npc_id)
        for root in draft.phrases:
            for node in root.walk():
                for raw in node.actions:
                    _apply_entity_alias_to_action(raw, entity_aliases)
        fallback = make_identifier(draft.id, fallback="free_dialog")
        mode = _text(getattr(draft, "mode", "repeatable"))
        task_id: str | None = None
        if mode in {"side_task_once", "side_task_repeatable"}:
            task_id = _unique(
                make_identifier(
                    f"{_text(draft.id) or fallback}_task",
                    fallback=f"side_task_{index}",
                ),
                used_quest_ids,
                f"side_task_{index}",
            )
            # Игрок не может повторно взять уже активный побочный квест.
            _apply_side_task_guards(draft, task_id)
        dialog = _build_free_dialog(
            draft,
            fallback,
            used_dialog_ids,
            task_id=task_id,
            entity_aliases=entity_aliases,
        )
        dialogs[dialog.id] = dialog
        if task_id is not None:
            quests[task_id] = _build_side_task_quest(
                draft, task_id, dialog.id, mode
            )

    _register_standard_squads(workspace, source_quests, squads)

    return ModProject(
        name=_text(workspace.workspace_name) or "Qt Studio Project",
        required_mods=[],
        quests=quests,
        dialogs=dialogs,
        npcs=npcs,
        squads=squads,
    )


# ---------------------------------------------------------------------------
# Генерация Python-кода
# ---------------------------------------------------------------------------


def _render_value(value: Any) -> str:
    """Печатает скалярное значение безопасным Python-литералом."""
    return repr(value)


def _extra_kwargs(obj: Any, *known: str) -> str:
    """Печатает нестандартные поля модели для сохранения при экспорте."""
    extras = getattr(obj, "model_extra", None) or {}
    parts = [
        f", {key}={value!r}"
        for key, value in extras.items()
        if key not in known
    ]
    return "".join(parts)


def _render_condition(condition: Any) -> str:
    """Печатает конструктор одного условия."""
    name = type(condition).__name__
    if isinstance(condition, (HasInfo, DontHasInfo)):
        return (
            f"{name}(info={_render_value(condition.info)}"
            f"{_extra_kwargs(condition, 'info')})"
        )
    if isinstance(condition, HasItem):
        return (
            f"{name}(item_alias={_render_value(condition.item_alias)}, "
            f"count={condition.count}"
            f"{_extra_kwargs(condition, 'item_alias', 'count')})"
        )
    if isinstance(condition, HasMoney):
        return (
            f"{name}(amount={condition.amount}"
            f"{_extra_kwargs(condition, 'amount')})"
        )
    if isinstance(condition, SmartOwner):
        return (
            f"{name}(smart_alias={_render_value(condition.smart_alias)}, "
            f"faction={_render_value(condition.faction)}"
            f"{_extra_kwargs(condition, 'smart_alias', 'faction')})"
        )
    return f"{name}({_extra_kwargs(condition).lstrip(', ')})"


def _render_action(action: Any) -> str:
    """Печатает конструктор одного действия."""
    name = type(action).__name__
    if isinstance(action, (GiveTask, CompleteTask)):
        return (
            f"{name}(task_id={_render_value(action.task_id)}"
            f"{_extra_kwargs(action, 'task_id')})"
        )
    if isinstance(action, (GiveInfo, RemoveInfo)):
        return (
            f"{name}(info={_render_value(action.info)}"
            f"{_extra_kwargs(action, 'info')})"
        )
    if isinstance(action, (GiveItem, RemoveItem, TakeItem)):
        return (
            f"{name}(item_alias={_render_value(action.item_alias)}, "
            f"count={action.count}"
            f"{_extra_kwargs(action, 'item_alias', 'count')})"
        )
    if isinstance(action, (GiveMoney, TakeMoney)):
        return (
            f"{name}(amount={action.amount}"
            f"{_extra_kwargs(action, 'amount')})"
        )
    if isinstance(action, SpawnSquad):
        return (
            f"{name}(squad_alias={_render_value(action.squad_alias)}, "
            f"smart_alias={_render_value(action.smart_alias)}, "
            f"mode={_render_value(action.mode)}"
            f"{_extra_kwargs(action, 'squad_alias', 'smart_alias', 'mode')})"
        )
    if isinstance(action, ClearSmart):
        kwargs = f"smart_alias={_render_value(action.smart_alias)}"
        if action.faction:
            kwargs += f", faction={_render_value(action.faction)}"
        if action.keep_story_ids:
            kwargs += f", keep_story_ids={action.keep_story_ids!r}"
        if action.allow_giver_smart:
            kwargs += ", allow_giver_smart=True"
        extras = _extra_kwargs(
            action,
            "smart_alias",
            "faction",
            "keep_story_ids",
            "allow_giver_smart",
        )
        return f"{name}({kwargs}{extras})"
    if isinstance(action, SpawnNpcItem):
        return (
            f"{name}(item_alias={_render_value(action.item_alias)}, "
            f"target_alias={_render_value(action.target_alias)}, "
            f"count={action.count}"
            f"{_extra_kwargs(action, 'item_alias', 'target_alias', 'count')})"
        )
    if isinstance(action, SetTarget):
        return (
            f"{name}(squad_alias={_render_value(action.squad_alias)}, "
            f"smart_alias={_render_value(action.smart_alias)}"
            f"{_extra_kwargs(action, 'squad_alias', 'smart_alias')})"
        )
    if isinstance(action, RemoveSquad):
        return (
            f"{name}(squad_alias={_render_value(action.squad_alias)}"
            f"{_extra_kwargs(action, 'squad_alias')})"
        )
    return f"{name}({_extra_kwargs(action).lstrip(', ')})"


def _render_list(
    items: list[Any],
    renderer,
    indent: str,
) -> str:
    """Печатает список конструкторов с отступами."""
    if not items:
        return "[]"
    lines = ["["]
    for item in items:
        lines.append(f"{indent}    {renderer(item)},")
    lines.append(f"{indent}]")
    return "\n".join(lines)


def _render_phrase(phrase: Phrase, indent: str) -> str:
    """Печатает один ``Phrase``."""
    inner = indent + "    "
    lines = [
        "Phrase(",
        f"{inner}id={phrase.id},",
        f"{inner}text_ru={_render_value(phrase.text_ru)},",
        f"{inner}text_en={_render_value(phrase.text_en)},",
    ]
    if phrase.next_phrases:
        lines.append(f"{inner}next_phrases={phrase.next_phrases!r},")
    if phrase.preconditions:
        rendered = _render_list(
            list(phrase.preconditions), _render_condition, inner
        )
        lines.append(f"{inner}preconditions={rendered},")
    if phrase.actions:
        rendered = _render_list(list(phrase.actions), _render_action, inner)
        lines.append(f"{inner}actions={rendered},")
    lines.append(f"{indent})")
    return "\n".join(lines)


def _render_phrases(phrases: dict[int, Phrase], indent: str) -> str:
    """Печатает словарь реплик диалога."""
    if not phrases:
        return "{}"
    inner = indent + "    "
    lines = ["{"]
    for phrase_id, phrase in phrases.items():
        body = _render_phrase(phrase, inner)
        lines.append(f"{inner}{phrase_id}: {body},")
    lines.append(f"{indent}}}")
    return "\n".join(lines)


def _render_dialog(dialog: Dialog, variable: str) -> str:
    """Печатает объявление переменной диалога."""
    lines = [
        f"{variable} = Dialog(",
        f"    id={_render_value(dialog.id)},",
    ]
    if dialog.npc_id:
        lines.append(f"    npc_id={_render_value(dialog.npc_id)},")
    if dialog.npc_location:
        lines.append(
            f"    npc_location={_render_value(dialog.npc_location)},"
        )
    lines.append(f"    task_id={_render_value(dialog.task_id)},")
    lines.append(f"    role={_render_value(dialog.role)},")
    if dialog.preconditions:
        rendered = _render_list(
            list(dialog.preconditions), _render_condition, "    "
        )
        lines.append(f"    preconditions={rendered},")
    phrases = _render_phrases(dialog.phrases, "    ")
    lines.append(f"    phrases={phrases},")
    lines.append(")")
    return "\n".join(lines)


def _render_squad(squad: CustomSquad, variable: str) -> str:
    """Печатает конструктор ``CustomSquad`` со всеми полями модели."""
    payload = squad.model_dump(exclude_none=True, by_alias=False)
    return f"{variable} = CustomSquad(**{payload!r})"


def _render_npc(npc: CustomNpc, variable: str) -> str:
    """Печатает конструктор ``CustomNpc`` из валидированной модели."""
    payload = npc.model_dump(exclude_none=True, by_alias=False)
    return f"{variable} = CustomNpc(**{payload!r})"


def _render_descr_variant(variant: DescrVariant) -> str:
    """Печатает ``DescrVariant``."""
    when = _render_list(list(variant.when), _render_condition, "")
    return (
        "DescrVariant("
        f"when={when}, text_ru={_render_value(variant.text_ru)}, "
        f"text_en={_render_value(variant.text_en)})"
    )


def _render_target_variant(variant: TargetVariant) -> str:
    """Печатает ``TargetVariant``."""
    when = _render_list(list(variant.when), _render_condition, "")
    return f"TargetVariant(when={when}, value={_render_value(variant.value)})"


def _render_warfare_capture(capture: WarfareCapture) -> str:
    """Печатает ``WarfareCapture``."""
    lines = [
        "WarfareCapture(",
        f"        smart_alias={_render_value(capture.smart_alias)},",
        f"        enemy_squad_alias={_render_value(capture.enemy_squad_alias)},",
    ]
    if capture.ally_squad_alias:
        lines.append(
            f"        ally_squad_alias={_render_value(capture.ally_squad_alias)},"
        )
    if capture.ally_count:
        lines.append(f"        ally_count={capture.ally_count},")
    lines.append("    )")
    return "\n".join(lines)


def _render_quest_condlist(condlist: QuestCondlist) -> str:
    """Печатает ``QuestCondlist``."""
    when = _render_list(list(condlist.when), _render_condition, "")
    return f"QuestCondlist(when={when}, result={_render_value(condlist.result)})"


def _render_stage(stage: Stage, indent: str) -> str:
    """Печатает конструктор ``Stage``."""
    inner = indent + "    "
    lines = [
        "Stage(",
        f"{inner}id={stage.id},",
        f"{inner}title_ru={_render_value(stage.title_ru)},",
        f"{inner}title_en={_render_value(stage.title_en)},",
        f"{inner}descr_ru={_render_value(stage.descr_ru)},",
        f"{inner}descr_en={_render_value(stage.descr_en)},",
    ]
    if stage.msg_complete_ru:
        lines.append(
            f"{inner}msg_complete_ru={_render_value(stage.msg_complete_ru)},"
        )
    if stage.msg_complete_en:
        lines.append(
            f"{inner}msg_complete_en={_render_value(stage.msg_complete_en)},"
        )
    if stage.target_alias:
        lines.append(f"{inner}target_alias={_render_value(stage.target_alias)},")
    if stage.target_squad_id:
        lines.append(
            f"{inner}target_squad_id={_render_value(stage.target_squad_id)},"
        )
    if stage.descr_variants:
        rendered = _render_list(
            list(stage.descr_variants), _render_descr_variant, inner
        )
        lines.append(f"{inner}descr_variants={rendered},")
    if stage.target_variants:
        rendered = _render_list(
            list(stage.target_variants), _render_target_variant, inner
        )
        lines.append(f"{inner}target_variants={rendered},")
    if stage.warfare_capture is not None:
        lines.append(
            f"{inner}warfare_capture={_render_warfare_capture(stage.warfare_capture)},"
        )
    if stage.on_start_actions:
        rendered = _render_list(
            list(stage.on_start_actions), _render_action, inner
        )
        lines.append(f"{inner}on_start_actions={rendered},")
    lines.append(f"{indent})")
    return "\n".join(lines)


def _render_quest(quest: Quest, variable: str) -> str:
    """Печатает объявление переменной квеста."""
    lines = [
        f"{variable} = Quest(",
        f"    id={_render_value(quest.id)},",
    ]
    if quest.npc_id:
        lines.append(f"    npc_id={_render_value(quest.npc_id)},")
        lines.append(f"    giver_npc_id={_render_value(quest.npc_id)},")
    if quest.npc_location:
        lines.append(
            f"    npc_location={_render_value(quest.npc_location)},"
        )
    if quest.dialog_id:
        lines.append(f"    dialog_id={_render_value(quest.dialog_id)},")
    if quest.dialog_ids:
        lines.append(f"    dialog_ids={quest.dialog_ids!r},")
    lines += [
        f"    title_ru={_render_value(quest.title_ru)},",
        f"    title_en={_render_value(quest.title_en)},",
        f"    descr_ru={_render_value(quest.descr_ru)},",
        f"    descr_en={_render_value(quest.descr_en)},",
        f"    is_storyline={quest.is_storyline},",
        f"    requires_warfare={quest.requires_warfare},",
    ]
    if quest.reward_money is not None:
        lines.append(f"    reward_money={quest.reward_money},")
    if quest.reward_item_alias:
        lines.append(
            f"    reward_item_alias={_render_value(quest.reward_item_alias)},"
        )
        lines.append(f"    reward_item_count={quest.reward_item_count},")
    for field_name in ("taken_info", "complete_info", "available_info", "done_info"):
        value = getattr(quest, field_name)
        if value:
            lines.append(f"    {field_name}={_render_value(value)},")
    if quest.cleanup_infos:
        lines.append(f"    cleanup_infos={quest.cleanup_infos!r},")
    for field_name in (
        "on_init_actions",
        "on_complete_actions",
        "on_fail_actions",
    ):
        items = list(getattr(quest, field_name))
        if items:
            rendered = _render_list(items, _render_action, "    ")
            lines.append(f"    {field_name}={rendered},")
    if quest.extra_condlists:
        rendered = _render_list(
            list(quest.extra_condlists), _render_quest_condlist, "    "
        )
        lines.append(f"    extra_condlists={rendered},")

    stage_lines = ["{"]
    for stage_id, stage in quest.stages.items():
        body = _render_stage(stage, "        ")
        stage_lines.append(f"        {stage_id}: {body},")
    stage_lines.append("    }")
    lines.append("    stages=" + "\n".join(stage_lines) + ",")

    if quest.transfer_conditions:
        transfer_lines = ["{"]
        for stage_id, rules in quest.transfer_conditions.items():
            parts = []
            for key in ("complete", "fail"):
                items = list(rules.get(key, []))
                if items:
                    rendered = _render_list(
                        items, _render_condition, "        "
                    )
                    parts.append(f'"{key}": {rendered}')
            transfer_lines.append(
                f"        {stage_id}: {{{', '.join(parts)}}},"
            )
        transfer_lines.append("    }")
        lines.append("    transfer_conditions=" + "\n".join(transfer_lines) + ",")
    lines.append(")")
    return "\n".join(lines)


def _collect_imports(project: ModProject) -> set[str]:
    """Собирает имена классов, нужные сгенерированному скрипту."""
    names = {"Dialog", "ModProject", "Phrase", "Quest", "Stage"}
    if project.squads:
        names.add("CustomSquad")
    if project.npcs:
        names.add("CustomNpc")
    for quest in project.quests.values():
        if quest.extra_condlists:
            names.add("QuestCondlist")
        for field_name in (
            "on_init_actions",
            "on_complete_actions",
            "on_fail_actions",
        ):
            for action in getattr(quest, field_name):
                names.add(type(action).__name__)
        for stage in quest.stages.values():
            if stage.descr_variants:
                names.add("DescrVariant")
            if stage.target_variants:
                names.add("TargetVariant")
            if stage.warfare_capture is not None:
                names.add("WarfareCapture")
            for action in stage.on_start_actions:
                names.add(type(action).__name__)
            for variant in stage.descr_variants:
                for condition in variant.when:
                    names.add(type(condition).__name__)
            for variant in stage.target_variants:
                for condition in variant.when:
                    names.add(type(condition).__name__)
        for rules in quest.transfer_conditions.values():
            for key in ("complete", "fail"):
                for condition in rules.get(key, []):
                    names.add(type(condition).__name__)
        for condlist in quest.extra_condlists:
            for condition in condlist.when:
                names.add(type(condition).__name__)
    for dialog in project.dialogs.values():
        for condition in dialog.preconditions:
            names.add(type(condition).__name__)
        for phrase in dialog.phrases.values():
            for condition in phrase.preconditions:
                names.add(type(condition).__name__)
            for action in phrase.actions:
                names.add(type(action).__name__)
    return names


def generate_python_code(workspace: WorkspaceProject) -> str:
    """Генерирует автономный читаемый скрипт, возвращающий ``ModProject``."""
    project = strip_standard_squads(build_mod_project(workspace))
    imports = sorted(_collect_imports(project))

    lines = [
        '"""Проект квестов Anomaly 1.5.3, сгенерированный Qt Studio."""',
        "",
        "from __future__ import annotations",
        "",
        "from aqm import (",
    ]
    lines.extend(f"    {name}," for name in imports)
    lines.extend([")", "", "", "def create_project() -> ModProject:"])

    doc_line = '    """Собирает и возвращает валидный ModProject."""'
    lines.append(doc_line)

    dialog_variables: dict[str, str] = {}
    for index, dialog_id in enumerate(project.dialogs, start=1):
        variable = f"dialog_{index}"
        dialog_variables[dialog_id] = variable
        block = _render_dialog(project.dialogs[dialog_id], variable)
        lines.append("")
        lines.extend(textwrap.indent(block, "    ").splitlines())

    squad_variables: dict[str, str] = {}
    for index, squad_id in enumerate(project.squads, start=1):
        variable = f"squad_{index}"
        squad_variables[squad_id] = variable
        block = _render_squad(project.squads[squad_id], variable)
        lines.append("")
        lines.extend(textwrap.indent(block, "    ").splitlines())

    npc_variables: dict[str, str] = {}
    for index, npc_id in enumerate(project.npcs, start=1):
        variable = f"npc_{index}"
        npc_variables[npc_id] = variable
        block = _render_npc(project.npcs[npc_id], variable)
        lines.append("")
        lines.extend(textwrap.indent(block, "    ").splitlines())

    quest_variables: dict[str, str] = {}
    for index, quest_id in enumerate(project.quests, start=1):
        variable = f"quest_{index}"
        quest_variables[quest_id] = variable
        block = _render_quest(project.quests[quest_id], variable)
        lines.append("")
        lines.extend(textwrap.indent(block, "    ").splitlines())

    lines.extend(
        [
            "",
            "    project = ModProject(",
            f"        name={_render_value(project.name)},",
            "        required_mods=[],",
            "        quests={",
        ]
    )
    for quest_id, variable in quest_variables.items():
        lines.append(f"            {variable}.id: {variable},")
    lines.extend(["        },", "        dialogs={"])
    for dialog_id, variable in dialog_variables.items():
        lines.append(f"            {variable}.id: {variable},")
    lines.append("        },")
    if npc_variables:
        lines.append("        npcs={")
        for npc_id, variable in npc_variables.items():
            lines.append(f"            {variable}.id: {variable},")
        lines.append("        },")
    if squad_variables:
        lines.append("        squads={")
        for squad_id, variable in squad_variables.items():
            lines.append(f"            {variable}.id: {variable},")
        lines.append("        },")
    lines.extend(
        [
            "    )",
            "    return project",
            "",
            "",
            'if __name__ == "__main__":',
            "    result = create_project()",
            '    print(f"Готово: {result.name}; квестов: {len(result.quests)}")',
            "",
        ]
    )
    return "\n".join(lines)


def _iter_strings(value: Any):
    """Рекурсивно перебирает строковые значения черновика квеста."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _iter_strings(item)
    elif hasattr(value, "__dict__"):
        for item in vars(value).values():
            yield from _iter_strings(item)


def generate_single_quest_python_code(
    workspace: WorkspaceProject, quest_index: int
) -> str:
    """Генерирует автономный ``.py`` только для одного выбранного квеста.

    В результат попадают диалоги/этапы этого квеста и только те кастомные
    NPC/отряды, чьи ID реально встречаются в его черновике.
    """
    if not 0 <= quest_index < len(workspace.quests):
        raise IndexError(
            f"Индекс квеста {quest_index} вне диапазона "
            f"0..{len(workspace.quests) - 1}."
        )
    quest = copy.deepcopy(workspace.quests[quest_index])
    referenced = {
        value.strip() for value in _iter_strings(quest) if value.strip()
    }
    custom_npcs = [
        copy.deepcopy(record)
        for record in workspace.custom_npcs
        if str(record.get("id") or "").strip() in referenced
    ]
    custom_squads = [
        copy.deepcopy(record)
        for record in workspace.custom_squads
        if str(record.get("id") or "").strip() in referenced
    ]
    single = WorkspaceProject(
        workspace_name=workspace.workspace_name,
        quests=[quest],
        palette=copy.deepcopy(workspace.palette),
        info_portions=list(workspace.info_portions),
        custom_npcs=custom_npcs,
        custom_squads=custom_squads,
        vanilla_root=workspace.vanilla_root,
    )
    return generate_python_code(single)


__all__ = [
    "build_mod_project",
    "generate_python_code",
    "generate_single_quest_python_code",
]
