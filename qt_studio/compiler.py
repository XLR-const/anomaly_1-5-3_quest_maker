"""Компилятор черновиков Qt Studio в реальные модели SDK ``aqm``.

Модуль решает две задачи:

* :func:`build_mod_project` детерминированно собирает ``ModProject``;
* :func:`generate_python_code` печатает читаемый автономный Python-скрипт,
  который при запуске возвращает такой же валидный ``ModProject``.
"""

from __future__ import annotations

import copy
import textwrap
from collections import deque
from typing import Any, Iterable

from aqm import (
    ClearSmart,
    CompleteTask,
    CustomNpc,
    CustomSquad,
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
)

from qt_studio.models import (
    DialogDraft,
    PhraseNode,
    QuestDraft,
    StageDraft,
    WorkspaceProject,
    make_default_quest,
    make_identifier,
)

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


def _condition_from_dict(raw: dict[str, Any]) -> Any | None:
    """Собирает Pydantic-условие; неполные строки безопасно пропускаются."""
    if not isinstance(raw, dict):
        return None
    kind = _text(raw.get("type"))
    try:
        if kind == "has_info":
            info = _text(raw.get("info"))
            return HasInfo(info=info) if info else None
        if kind == "dont_has_info":
            info = _text(raw.get("info"))
            return DontHasInfo(info=info) if info else None
        if kind == "has_item":
            alias = _text(raw.get("item_alias"))
            return (
                HasItem(item_alias=alias, count=_int(raw.get("count"), 1, 1))
                if alias
                else None
            )
        if kind == "has_money":
            return HasMoney(amount=_int(raw.get("amount"), 0, 0))
        if kind == "smart_owner":
            alias = _text(raw.get("smart_alias"))
            faction = _text(raw.get("faction"))
            return (
                SmartOwner(smart_alias=alias, faction=faction)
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
            return GiveTask(task_id=quest_id)
        if kind == "complete_task":
            return CompleteTask(task_id=quest_id)

        if kind == "give_info":
            info = _text(raw.get("info"))
            return GiveInfo(info=info) if info else None
        if kind == "remove_info":
            info = _text(raw.get("info"))
            return RemoveInfo(info=info) if info else None

        if kind in {"give_item", "remove_item", "take_item"}:
            alias = _text(raw.get("item_alias"))
            if not alias:
                return None
            count = _int(raw.get("count"), 1, 1)
            cls = {
                "give_item": GiveItem,
                "remove_item": RemoveItem,
                "take_item": TakeItem,
            }[kind]
            return cls(item_alias=alias, count=count)

        if kind in {"give_money", "take_money"}:
            amount = _int(raw.get("amount"), 0, 0)
            cls = GiveMoney if kind == "give_money" else TakeMoney
            return cls(amount=amount)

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
            )

        if kind == "clear_smart":
            smart = _text(raw.get("smart_alias"))
            if not smart:
                return None
            faction = _text(raw.get("faction"))
            return ClearSmart(
                smart_alias=smart,
                faction=faction or None,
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
            )

        if kind == "set_target":
            squad = _text(raw.get("squad_alias"))
            smart = _text(raw.get("smart_alias"))
            if not squad or not smart:
                return None
            return SetTarget(squad_alias=squad, smart_alias=smart)

        if kind == "remove_squad":
            squad = _text(raw.get("squad_alias"))
            return RemoveSquad(squad_alias=squad) if squad else None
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


def _build_dialog(
    draft: DialogDraft,
    dialog_id: str,
    quest_id: str,
    giver_npc: str,
    role: str,
    npc_location: str | None,
) -> Dialog:
    """Собирает ``Dialog`` с BFS-нумерацией реплик и ``next_phrases``."""
    roots = list(draft.phrases) or [
        PhraseNode(id="p0", speaker="actor", text_ru="...")
    ]
    ordered = _walk_bfs(roots)
    numbers: dict[int, int] = {id(node): index for index, node in enumerate(ordered)}

    phrases: dict[int, Phrase] = {}
    for node in ordered:
        number = numbers[id(node)]
        next_ids = [
            numbers[id(child)]
            for child in node.children
            if id(child) in numbers
        ]
        phrases[number] = Phrase(
            id=number,
            text_ru=node.text_ru,
            text_en=_text(node.text_en) or node.text_ru,
            next_phrases=next_ids,
            preconditions=_conditions(node.conditions),
            actions=_actions(node.actions, quest_id),
        )

    return Dialog(
        id=dialog_id,
        npc_id=_text(draft.npc_id) or giver_npc or None,
        npc_location=npc_location,
        task_id=quest_id,
        role=role,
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
        target_alias=_text(draft.target_alias),
        target_squad_id=target_squad_id,
        on_start_actions=_actions(draft.start_actions, quest_id, squad_aliases),
    )


def _build_quest(
    draft: QuestDraft,
    quest_id: str,
    used_dialog_ids: set[str],
) -> tuple[Quest, list[Dialog], dict[str, CustomSquad]]:
    """Собирает квест и все связанные с ним диалоги."""
    giver = _text(draft.giver_npc)
    npc_location = _infer_npc_location(giver)
    stage_drafts = list(draft.stages) or [StageDraft(id="s1", title_ru="Этап 1")]

    dialogs: list[Dialog] = []
    dialog_ids: list[str] = []
    squads: dict[str, CustomSquad] = {}
    used_squad_ids: set[str] = set()

    take_id = _unique(
        make_identifier(draft.take_dialog.id, fallback=f"{quest_id}_take"),
        used_dialog_ids,
        f"{quest_id}_take",
    )
    take_dialog = _build_dialog(
        draft.take_dialog,
        take_id,
        quest_id,
        giver,
        role="take",
        npc_location=npc_location,
    )
    dialogs.append(take_dialog)
    dialog_ids.append(take_id)

    stages: dict[int, Stage] = {}
    transfer_conditions: dict[int, dict[str, list[Any]]] = {}

    for stage_index, stage_draft in enumerate(stage_drafts):
        target_squad_id: str | None = _text(stage_draft.target_squad_id) or None
        squad_aliases: dict[str, str] = {}
        transition_items: list[dict[str, Any]] = []
        for raw in stage_draft.transition_conditions or []:
            if isinstance(raw, dict) and _text(raw.get("type")) == "squad_dead":
                squad_id = _text(raw.get("squad_id"))
                death_info = _text(raw.get("death_info"))
                if squad_id:
                    target_squad_id = squad_id
                    if death_info:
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

        stage = _build_stage(
            stage_draft,
            stage_index,
            quest_id,
            giver,
            target_squad_id=target_squad_id,
            squad_aliases=squad_aliases,
        )
        stages[stage_index] = stage

        for dialog_index, dialog_draft in enumerate(stage_draft.dialogs, start=1):
            fallback = f"{quest_id}_stage{stage_index}_dialog{dialog_index}"
            dialog_id = _unique(
                make_identifier(dialog_draft.id, fallback=fallback),
                used_dialog_ids,
                fallback,
            )
            role = "turnin" if _dialog_has_complete(dialog_draft) else "branch"
            dialogs.append(
                _build_dialog(
                    dialog_draft,
                    dialog_id,
                    quest_id,
                    giver,
                    role,
                    npc_location,
                )
            )
            dialog_ids.append(dialog_id)

        transition = _conditions(transition_items)
        if transition:
            transfer_conditions[stage_index] = {"complete": transition}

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
        transfer_conditions=transfer_conditions,
    )
    return quest, dialogs, squads


def _custom_npcs(workspace: WorkspaceProject) -> dict[str, CustomNpc]:
    """Валидирует кастомных NPC рабочей зоны через ``CustomNpc``."""
    result: dict[str, CustomNpc] = {}
    for raw in workspace.custom_npcs or []:
        if not isinstance(raw, dict):
            continue
        npc = CustomNpc.model_validate(dict(raw))
        result[npc.id] = npc
    return result


def _custom_squads(workspace: WorkspaceProject) -> dict[str, CustomSquad]:
    """Валидирует кастомные отряды рабочей зоны через ``CustomSquad``."""
    result: dict[str, CustomSquad] = {}
    for raw in workspace.custom_squads or []:
        if not isinstance(raw, dict):
            continue
        squad = CustomSquad.model_validate(dict(raw))
        result[squad.id] = squad
    return result


def build_mod_project(workspace: WorkspaceProject) -> ModProject:
    """Детерминированно собирает реальный ``ModProject`` из черновика."""
    quests: dict[str, Quest] = {}
    dialogs: dict[str, Dialog] = {}
    npcs = _custom_npcs(workspace)
    squads = _custom_squads(workspace)
    used_quest_ids: set[str] = set()
    used_dialog_ids: set[str] = set()

    source_quests = list(workspace.quests) or [make_default_quest()]

    for index, draft in enumerate(source_quests, start=1):
        quest_id = _unique(
            make_identifier(draft.id, fallback=f"quest_{index}"),
            used_quest_ids,
            f"quest_{index}",
        )
        quest, quest_dialogs, quest_squads = _build_quest(
            draft, quest_id, used_dialog_ids
        )
        quests[quest_id] = quest
        for squad_id, squad in quest_squads.items():
            squads.setdefault(squad_id, squad)
        for dialog in quest_dialogs:
            dialogs[dialog.id] = dialog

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


def _render_condition(condition: Any) -> str:
    """Печатает конструктор одного условия."""
    name = type(condition).__name__
    if isinstance(condition, (HasInfo, DontHasInfo)):
        return f"{name}(info={_render_value(condition.info)})"
    if isinstance(condition, HasItem):
        return (
            f"{name}(item_alias={_render_value(condition.item_alias)}, "
            f"count={condition.count})"
        )
    if isinstance(condition, HasMoney):
        return f"{name}(amount={condition.amount})"
    if isinstance(condition, SmartOwner):
        return (
            f"{name}(smart_alias={_render_value(condition.smart_alias)}, "
            f"faction={_render_value(condition.faction)})"
        )
    return f"{name}()"


def _render_action(action: Any) -> str:
    """Печатает конструктор одного действия."""
    name = type(action).__name__
    if isinstance(action, (GiveTask, CompleteTask)):
        return f"{name}(task_id={_render_value(action.task_id)})"
    if isinstance(action, (GiveInfo, RemoveInfo)):
        return f"{name}(info={_render_value(action.info)})"
    if isinstance(action, (GiveItem, RemoveItem, TakeItem)):
        return (
            f"{name}(item_alias={_render_value(action.item_alias)}, "
            f"count={action.count})"
        )
    if isinstance(action, (GiveMoney, TakeMoney)):
        return f"{name}(amount={action.amount})"
    if isinstance(action, SpawnSquad):
        return (
            f"{name}(squad_alias={_render_value(action.squad_alias)}, "
            f"smart_alias={_render_value(action.smart_alias)}, "
            f"mode={_render_value(action.mode)})"
        )
    if isinstance(action, ClearSmart):
        kwargs = f"smart_alias={_render_value(action.smart_alias)}"
        if action.faction:
            kwargs += f", faction={_render_value(action.faction)}"
        return f"{name}({kwargs})"
    if isinstance(action, SpawnNpcItem):
        return (
            f"{name}(item_alias={_render_value(action.item_alias)}, "
            f"target_alias={_render_value(action.target_alias)}, "
            f"count={action.count})"
        )
    if isinstance(action, SetTarget):
        return (
            f"{name}(squad_alias={_render_value(action.squad_alias)}, "
            f"smart_alias={_render_value(action.smart_alias)})"
        )
    if isinstance(action, RemoveSquad):
        return f"{name}(squad_alias={_render_value(action.squad_alias)})"
    return f"{name}()"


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
    phrases = _render_phrases(dialog.phrases, "    ")
    lines.append(f"    phrases={phrases},")
    lines.append(")")
    return "\n".join(lines)


def _render_squad(squad: CustomSquad, variable: str) -> str:
    """Печатает конструктор ``CustomSquad``."""
    lines = [
        f"{variable} = CustomSquad(",
        f"    id={_render_value(squad.id)},",
        f"    faction={_render_value(squad.faction)},",
    ]
    if squad.template_squad_id:
        lines.append(
            f"    template_squad_id={_render_value(squad.template_squad_id)},"
        )
    if squad.npc:
        lines.append(f"    npc={squad.npc!r},")
    if squad.npc_random:
        lines.append(f"    npc_random={squad.npc_random!r},")
    if squad.npc_in_squad:
        lines.append(f"    npc_in_squad={squad.npc_in_squad!r},")
    if squad.target_smart:
        lines.append(
            f"    target_smart={_render_value(squad.target_smart)},"
        )
    if squad.story_id:
        lines.append(f"    story_id={_render_value(squad.story_id)},")
    if squad.death_infos:
        lines.append(f"    death_infos={squad.death_infos!r},")
    lines.append(")")
    return "\n".join(lines)


def _render_npc(npc: CustomNpc, variable: str) -> str:
    """Печатает конструктор ``CustomNpc`` из валидированной модели."""
    payload = npc.model_dump(exclude_none=True, by_alias=False)
    return f"{variable} = CustomNpc(**{payload!r})"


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
    if stage.target_alias:
        lines.append(f"{inner}target_alias={_render_value(stage.target_alias)},")
    if stage.target_squad_id:
        lines.append(
            f"{inner}target_squad_id={_render_value(stage.target_squad_id)},"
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

    stage_lines = ["{"]
    for stage_id, stage in quest.stages.items():
        body = _render_stage(stage, "        ")
        stage_lines.append(f"        {stage_id}: {body},")
    stage_lines.append("    }")
    lines.append("    stages=" + "\n".join(stage_lines) + ",")

    if quest.transfer_conditions:
        transfer_lines = ["{"]
        for stage_id, rules in quest.transfer_conditions.items():
            complete = _render_list(
                list(rules.get("complete", [])), _render_condition, "        "
            )
            transfer_lines.append(
                f'        {stage_id}: {{"complete": {complete}}},'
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
        for stage in quest.stages.values():
            for action in stage.on_start_actions:
                names.add(type(action).__name__)
        for rules in quest.transfer_conditions.values():
            for condition in rules.get("complete", []):
                names.add(type(condition).__name__)
    for dialog in project.dialogs.values():
        for phrase in dialog.phrases.values():
            for condition in phrase.preconditions:
                names.add(type(condition).__name__)
            for action in phrase.actions:
                names.add(type(action).__name__)
    return names


def generate_python_code(workspace: WorkspaceProject) -> str:
    """Генерирует автономный читаемый скрипт, возвращающий ``ModProject``."""
    project = build_mod_project(workspace)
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
