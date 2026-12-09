"""Обратный импорт готового ``.py``-скрипта в рабочую зону Qt Studio.

Модуль загружает внешний Python-файл, находит в нём ``ModProject`` (или
вызывает фабрику проекта), а затем переводит Pydantic-модели SDK в
редактируемые dataclass-черновики :mod:`qt_studio.core.models`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from aqm.core.models import ModProject
from qt_studio.core.models import (
    DialogDraft,
    PhraseNode,
    QuestDraft,
    StageDraft,
    WorkspaceProject,
)

# ---------------------------------------------------------------------------
# Загрузка модуля
# ---------------------------------------------------------------------------


def _load_module(py_path: Path) -> ModuleType:
    """Загружает Python-файл как модуль по абсолютному пути."""
    module_name = f"_qt_studio_import_{abs(hash(str(py_path))) & 0xFFFFFF}"
    spec = importlib.util.spec_from_file_location(module_name, py_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Не удалось загрузить модуль из {py_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(module_name, None)
    return module


def _project_from_module(module: ModuleType) -> ModProject:
    """Находит фабрику или готовый объект ``ModProject`` в модуле."""
    factory = getattr(module, "create_project", None)
    if callable(factory):
        result = factory()
        if isinstance(result, ModProject):
            return result

    for name in dir(module):
        if "project" not in name.lower() or name.startswith("_"):
            continue
        candidate = getattr(module, name)
        if isinstance(candidate, ModProject):
            return candidate
        if callable(candidate):
            try:
                result = candidate()
            except Exception:  # noqa: BLE001 - перебираем кандидатов
                continue
            if isinstance(result, ModProject):
                return result

    raise ValueError(
        "В скрипте не найден create_project() или объект ModProject."
    )


# ---------------------------------------------------------------------------
# Модели SDK -> черновики
# ---------------------------------------------------------------------------


def _collect_strings(value: Any):
    """Рекурсивно перебирает строки внутри Pydantic-модели или словаря."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _collect_strings(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _collect_strings(item)
    elif hasattr(value, "model_dump"):
        yield from _collect_strings(value.model_dump(mode="python"))
    elif hasattr(value, "__dict__"):
        for item in vars(value).values():
            yield from _collect_strings(item)


def _dump(item: Any) -> dict[str, Any]:
    """Преобразует условие/действие Pydantic в обычный словарь."""
    if hasattr(item, "model_dump"):
        data = item.model_dump(mode="python", exclude_none=True)
    elif isinstance(item, dict):
        data = dict(item)
    else:
        data = {}
    if "type" not in data and item is not None:
        data["type"] = type(item).__name__
    return data


def _phrase_tree(dialog: Any) -> list[PhraseNode]:
    """Восстанавливает лес реплик из ``Dialog.phrases`` без циклов."""
    phrases = getattr(dialog, "phrases", {}) or {}
    if not phrases:
        return [PhraseNode(id="p0", speaker="actor", text_ru="...")]

    def build(phrase_id: int, visiting: set[int]) -> PhraseNode | None:
        cached = cache.get(phrase_id)
        if cached is not None:
            return cached
        phrase = phrases.get(phrase_id)
        if phrase is None or phrase_id in visiting:
            return None
        text_ru = str(getattr(phrase, "text_ru", "") or "")
        speaker = "actor" if int(getattr(phrase, "id", phrase_id)) % 2 == 0 else "npc"
        node = PhraseNode(
            id=f"p{getattr(phrase, 'id', phrase_id)}",
            speaker=speaker,
            text_ru=text_ru,
            text_en=str(getattr(phrase, "text_en", "") or ""),
            conditions=[
                _dump(item) for item in getattr(phrase, "preconditions", []) or []
            ],
            actions=[_dump(item) for item in getattr(phrase, "actions", []) or []],
        )
        visiting.add(phrase_id)
        for next_id in getattr(phrase, "next_phrases", []) or []:
            child = build(int(next_id), visiting)
            if child is not None:
                node.children.append(child)
        visiting.discard(phrase_id)
        cache[phrase_id] = node
        return node

    cache: dict[int, PhraseNode] = {}
    root = build(0, set())
    if root is None:
        first_key = sorted(phrases)[0]
        root = build(int(first_key), set())
    return [root] if root is not None else [
        PhraseNode(id="p0", speaker="actor", text_ru="...")
    ]


def _dialog_draft(dialog: Any) -> DialogDraft:
    """Создаёт ``DialogDraft`` из Pydantic-диалога."""
    return DialogDraft(
        id=str(getattr(dialog, "id", "") or "dialog"),
        npc_id=str(getattr(dialog, "npc_id", "") or ""),
        phrases=_phrase_tree(dialog),
        preconditions=[
            _dump(item) for item in getattr(dialog, "preconditions", []) or []
        ],
    )


def _stage_draft(
    stage: Any,
    complete_conditions: list[dict[str, Any]],
    fail_conditions: list[dict[str, Any]],
) -> StageDraft:
    """Создаёт ``StageDraft`` из ``Stage`` и правил перехода."""
    target_squad = str(getattr(stage, "target_squad_id", "") or "")
    capture = getattr(stage, "warfare_capture", None)
    return StageDraft(
        id=f"s{int(getattr(stage, 'id', 0)) + 1}",
        title_ru=str(getattr(stage, "title_ru", "") or ""),
        title_en=str(getattr(stage, "title_en", "") or ""),
        descr_ru=str(getattr(stage, "descr_ru", "") or ""),
        descr_en=str(getattr(stage, "descr_en", "") or ""),
        target_alias=str(getattr(stage, "target_alias", "") or ""),
        target_squad_id=target_squad,
        start_actions=[
            _dump(item) for item in getattr(stage, "on_start_actions", []) or []
        ],
        transition_conditions=[dict(item) for item in complete_conditions],
        fail_conditions=[dict(item) for item in fail_conditions],
        descr_variants=[
            item.model_dump(mode="python", exclude_none=True)
            for item in getattr(stage, "descr_variants", []) or []
        ],
        target_variants=[
            item.model_dump(mode="python", exclude_none=True)
            for item in getattr(stage, "target_variants", []) or []
        ],
        warfare_capture=(
            capture.model_dump(mode="python", exclude_none=True)
            if capture is not None
            else None
        ),
        msg_complete_ru=str(getattr(stage, "msg_complete_ru", "") or ""),
        msg_complete_en=str(getattr(stage, "msg_complete_en", "") or ""),
    )


def _quest_draft(
    quest: Any, project: ModProject
) -> QuestDraft:
    """Преобразует один ``Quest`` и его диалоги в ``QuestDraft``."""
    quest_id = str(getattr(quest, "id", "") or "quest")
    candidate_ids: list[str] = []
    primary_id = getattr(quest, "dialog_id", None)
    if primary_id:
        candidate_ids.append(str(primary_id))
    for dialog_id in getattr(quest, "dialog_ids", []) or []:
        value = str(dialog_id)
        if value and value not in candidate_ids:
            candidate_ids.append(value)

    quest_dialogs = [
        project.dialogs[dialog_id]
        for dialog_id in candidate_ids
        if dialog_id in project.dialogs
    ]

    take_dialog = None
    for dialog in quest_dialogs:
        role = str(getattr(dialog, "role", "") or "")
        if dialog.id == str(primary_id or "") or role == "take":
            take_dialog = dialog
            break
    if take_dialog is None:
        for dialog in quest_dialogs:
            if str(getattr(dialog, "role", "") or "").startswith("take"):
                take_dialog = dialog
                break

    take_id = str(getattr(take_dialog, "id", "") or "") if take_dialog else ""
    stage_stages = sorted(
        (getattr(quest, "stages", {}) or {}).values(),
        key=lambda item: int(getattr(item, "id", 0)),
    )
    transfer = getattr(quest, "transfer_conditions", {}) or {}
    stages: list[StageDraft] = []
    for stage in stage_stages:
        stage_id = int(getattr(stage, "id", 0))
        rules = transfer.get(stage_id) or transfer.get(str(stage_id)) or {}
        complete = [_dump(item) for item in (rules.get("complete") or [])]
        fail = [_dump(item) for item in (rules.get("fail") or [])]
        stages.append(_stage_draft(stage, complete, fail))
    if not stages:
        stages = [StageDraft(id="s1", title_ru="Этап 1")]

    last_index = len(stages) - 1
    branch_index = 0
    for dialog in quest_dialogs:
        if take_id and dialog.id == take_id:
            continue
        role = str(getattr(dialog, "role", "") or "")
        draft = _dialog_draft(dialog)
        if role == "turnin":
            target_index = last_index
            return_stage = getattr(quest, "return_to_giver_stage", None)
            if isinstance(return_stage, int):
                target_index = max(0, min(return_stage, last_index))
        else:
            target_index = min(branch_index, last_index)
            branch_index += 1
        stages[target_index].dialogs.append(draft)

    return QuestDraft(
        id=quest_id,
        title_ru=str(getattr(quest, "title_ru", "") or "Новый квест"),
        title_en=str(getattr(quest, "title_en", "") or ""),
        descr_ru=str(getattr(quest, "descr_ru", "") or ""),
        descr_en=str(getattr(quest, "descr_en", "") or ""),
        giver_npc=str(
            getattr(quest, "npc_id", "")
            or getattr(quest, "giver_npc_id", "")
            or ""
        ),
        reward_money=int(getattr(quest, "reward_money", 0) or 0),
        reward_item=str(getattr(quest, "reward_item_alias", "") or ""),
        reward_item_count=max(1, int(getattr(quest, "reward_item_count", 1) or 1)),
        is_storyline=bool(getattr(quest, "is_storyline", True)),
        requires_warfare=bool(getattr(quest, "requires_warfare", False)),
        take_dialog=(
            _dialog_draft(take_dialog)
            if take_dialog is not None
            else DialogDraft(id=f"{quest_id}_take", npc_id="")
        ),
        stages=stages,
        on_init_actions=[
            _dump(item) for item in getattr(quest, "on_init_actions", []) or []
        ],
        on_complete_actions=[
            _dump(item) for item in getattr(quest, "on_complete_actions", []) or []
        ],
        on_fail_actions=[
            _dump(item) for item in getattr(quest, "on_fail_actions", []) or []
        ],
        taken_info=str(getattr(quest, "taken_info", "") or ""),
        complete_info=str(getattr(quest, "complete_info", "") or ""),
        available_info=str(getattr(quest, "available_info", "") or ""),
        done_info=str(getattr(quest, "done_info", "") or ""),
        cleanup_infos=list(getattr(quest, "cleanup_infos", []) or []),
        extra_condlists=[
            item.model_dump(mode="python", exclude_none=True)
            for item in getattr(quest, "extra_condlists", []) or []
        ],
    )


# ---------------------------------------------------------------------------
# Палитра и поршни
# ---------------------------------------------------------------------------


def _populate_workspace(
    workspace: WorkspaceProject, project: ModProject, quests: list[QuestDraft]
) -> None:
    """Наполняет палитру и инфопоршни всеми ID из импортированного проекта."""
    npcs: dict[str, str] = {}
    squads: dict[str, str] = {}
    smarts: dict[str, str] = {}
    items: dict[str, str] = {}
    infos: list[str] = []

    def add_info(value: Any) -> None:
        text = str(value or "").strip()
        if text and text not in infos:
            infos.append(text)

    def add(bucket: dict[str, str], value: Any, label: Any = "") -> None:
        text = str(value or "").strip()
        if text and text not in bucket:
            bucket[text] = str(label or text).strip() or text

    for npc in project.npcs.values():
        add(npcs, npc.id, getattr(npc, "name_ru", "") or npc.id)
    for squad in project.squads.values():
        add(squads, squad.id, squad.id)
        for info in getattr(squad, "death_infos", []) or []:
            add_info(info)

    for quest in project.quests.values():
        add(npcs, getattr(quest, "npc_id", ""))
        add(npcs, getattr(quest, "giver_npc_id", ""))
        add(smarts, getattr(quest, "available_info", ""))
        for field in (
            "taken_info",
            "complete_info",
            "available_info",
            "done_info",
        ):
            add_info(getattr(quest, field, ""))
        for info in getattr(quest, "cleanup_infos", []) or []:
            add_info(info)
        add(items, getattr(quest, "reward_item_alias", ""))

    for dialog in project.dialogs.values():
        add(npcs, getattr(dialog, "npc_id", ""))
        for condition in getattr(dialog, "preconditions", []) or []:
            data = _dump(condition)
            add_info(data.get("info"))
            add(items, data.get("item_alias"))
            add(smarts, data.get("smart_alias"))
        for phrase in getattr(dialog, "phrases", {}).values():
            for condition in getattr(phrase, "preconditions", []) or []:
                data = _dump(condition)
                add_info(data.get("info"))
                add(items, data.get("item_alias"))
                add(smarts, data.get("smart_alias"))
            for action in getattr(phrase, "actions", []) or []:
                data = _dump(action)
                add_info(data.get("info"))
                add(items, data.get("item_alias"))
                add(smarts, data.get("smart_alias"))
                add(squads, data.get("squad_alias"))
                add(npcs, data.get("target_alias"))

    for quest in project.quests.values():
        for stage in getattr(quest, "stages", {}).values():
            add(smarts, getattr(stage, "target_alias", ""))
            add(squads, getattr(stage, "target_squad_id", ""))
            capture = getattr(stage, "warfare_capture", None)
            if capture is not None:
                add(smarts, getattr(capture, "smart_alias", ""))
                add(squads, getattr(capture, "enemy_squad_alias", ""))
                add(squads, getattr(capture, "ally_squad_alias", ""))
            for action in getattr(stage, "on_start_actions", []) or []:
                data = _dump(action)
                add_info(data.get("info"))
                add(items, data.get("item_alias"))
                add(smarts, data.get("smart_alias"))
                add(squads, data.get("squad_alias"))
                add(npcs, data.get("target_alias"))
            for variant in getattr(stage, "target_variants", []) or []:
                add(smarts, getattr(variant, "value", ""))
                for condition in getattr(variant, "when", []) or []:
                    data = _dump(condition)
                    add_info(data.get("info"))
                    add(smarts, data.get("smart_alias"))
            for variant in getattr(stage, "descr_variants", []) or []:
                for condition in getattr(variant, "when", []) or []:
                    data = _dump(condition)
                    add_info(data.get("info"))
                    add(items, data.get("item_alias"))
                    add(smarts, data.get("smart_alias"))
        for rules in getattr(quest, "transfer_conditions", {}).values():
            for key in ("complete", "fail"):
                for condition in (rules or {}).get(key, []) or []:
                    data = _dump(condition)
                    add_info(data.get("info"))
                    add(items, data.get("item_alias"))
                    add(smarts, data.get("smart_alias"))
        for action_field in ("on_init_actions", "on_complete_actions", "on_fail_actions"):
            for action in getattr(quest, action_field, []) or []:
                data = _dump(action)
                add_info(data.get("info"))
                add(items, data.get("item_alias"))
                add(smarts, data.get("smart_alias"))
                add(squads, data.get("squad_alias"))
        for condlist in getattr(quest, "extra_condlists", []) or []:
            for condition in getattr(condlist, "when", []) or []:
                data = _dump(condition)
                add_info(data.get("info"))
                add(items, data.get("item_alias"))
                add(smarts, data.get("smart_alias"))

    for quest in quests:
        add(npcs, quest.giver_npc)
        add(items, quest.reward_item)
        for stage in quest.stages:
            add(smarts, stage.target_alias)
            add(squads, stage.target_squad_id)
            for dialog in stage.dialogs:
                add(npcs, dialog.npc_id)
        for dialog in [quest.take_dialog]:
            add(npcs, dialog.npc_id)

    for entity_id, label in smarts.items():
        workspace.add_to_palette("smarts", entity_id, label)
    for entity_id, label in npcs.items():
        if any(str(record.get("id") or "") == entity_id for record in workspace.custom_npcs):
            continue
        workspace.add_to_palette("npcs", entity_id, label)
    for entity_id, label in squads.items():
        if any(str(record.get("id") or "") == entity_id for record in workspace.custom_squads):
            continue
        workspace.add_to_palette("squads", entity_id, label)
    for entity_id, label in items.items():
        workspace.add_to_palette("items", entity_id, label)
    for info in infos:
        workspace.add_info_portion(info)


# ---------------------------------------------------------------------------
# Публичная функция
# ---------------------------------------------------------------------------


def import_python_script(py_path: str | Path) -> WorkspaceProject:
    """Импортирует исполняемый ``.py`` проекта в ``WorkspaceProject``."""
    path = Path(py_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Скрипт не найден: {path}")
    module = _load_module(path)
    project = _project_from_module(module)

    quests = [_quest_draft(quest, project) for quest in project.quests.values()]
    free_dialogs = [
        _dialog_draft(dialog)
        for dialog in project.dialogs.values()
        if getattr(dialog, "task_id", None) is None
    ]
    workspace = WorkspaceProject(
        workspace_name=str(project.name or path.stem),
        quests=quests,
        free_dialogs=free_dialogs,
        custom_npcs=[
            npc.model_dump(mode="python", exclude_none=True)
            for npc in project.npcs.values()
        ],
        custom_squads=[
            squad.model_dump(mode="python", exclude_none=True)
            for squad in project.squads.values()
        ],
    )
    _populate_workspace(workspace, project, quests)
    workspace.sync_custom_palette()
    return workspace


__all__ = ["import_python_script"]
