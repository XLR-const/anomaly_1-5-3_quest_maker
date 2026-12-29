"""Сохранение и загрузка рабочей зоны Qt Studio в JSON.

Формат намеренно «плоский»: dataclasses ``qt_studio.core.models`` сериализуются
в обычные словари и списки. Это позволяет открыть проект в другом редакторе
и не привязывает файл состояния к Pydantic-моделям ``aqm``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from qt_studio.core.models import (
    PALETTE_CATEGORIES,
    DialogDraft,
    PhraseNode,
    QuestDraft,
    StageDraft,
    WorkspaceProject,
)

#: Версия формата файла проекта.
WORKSPACE_FORMAT_VERSION = 1


def get_default_projects_dir() -> Path:
    """Возвращает папку пользовательских проектов ``qt_studio/projects``.

    Каталог создаётся при первом обращении, а ``.gitkeep`` удерживает его в
    репозитории (сами ``*.json`` игнорируются через ``.gitignore``).
    """
    directory = Path(__file__).resolve().parents[1] / "projects"
    directory.mkdir(parents=True, exist_ok=True)
    keep = directory / ".gitkeep"
    if not keep.exists():
        keep.write_text("", encoding="utf-8")
    return directory


# ---------------------------------------------------------------------------
# Dataclass -> dict
# ---------------------------------------------------------------------------


def _phrase_to_dict(node: PhraseNode) -> dict[str, Any]:
    """Сериализует реплику вместе с её дочерними ветками."""
    return {
        "id": node.id,
        "speaker": node.speaker,
        "text_ru": node.text_ru,
        "text_en": node.text_en,
        "conditions": [dict(item) for item in node.conditions],
        "actions": [dict(item) for item in node.actions],
        "children": [_phrase_to_dict(child) for child in node.children],
    }


def _dialog_to_dict(dialog: DialogDraft) -> dict[str, Any]:
    """Сериализует черновик диалога."""
    return {
        "id": dialog.id,
        "npc_id": dialog.npc_id,
        "preconditions": [dict(item) for item in dialog.preconditions],
        "phrases": [_phrase_to_dict(node) for node in dialog.phrases],
        "mode": dialog.mode,
        "max_completions": dialog.max_completions,
        "task_title_ru": dialog.task_title_ru,
        "task_descr_ru": dialog.task_descr_ru,
        "task_target_alias": dialog.task_target_alias,
    }


def _stage_to_dict(stage: StageDraft) -> dict[str, Any]:
    """Сериализует черновик этапа."""
    return {
        "id": stage.id,
        "title_ru": stage.title_ru,
        "title_en": stage.title_en,
        "descr_ru": stage.descr_ru,
        "descr_en": stage.descr_en,
        "target_alias": stage.target_alias,
        "target_squad_id": stage.target_squad_id,
        "start_actions": [dict(item) for item in stage.start_actions],
        "dialogs": [_dialog_to_dict(dialog) for dialog in stage.dialogs],
        "transition_conditions": [
            dict(item) for item in stage.transition_conditions
        ],
        "fail_conditions": [dict(item) for item in stage.fail_conditions],
        "descr_variants": [dict(item) for item in stage.descr_variants],
        "target_variants": [dict(item) for item in stage.target_variants],
        "warfare_capture": (
            dict(stage.warfare_capture) if stage.warfare_capture else None
        ),
        "msg_complete_ru": stage.msg_complete_ru,
        "msg_complete_en": stage.msg_complete_en,
    }


def _quest_to_dict(quest: QuestDraft) -> dict[str, Any]:
    """Сериализует черновик квеста."""
    return {
        "id": quest.id,
        "title_ru": quest.title_ru,
        "title_en": quest.title_en,
        "descr_ru": quest.descr_ru,
        "descr_en": quest.descr_en,
        "giver_npc": quest.giver_npc,
        "reward_money": quest.reward_money,
        "reward_item": quest.reward_item,
        "reward_item_count": quest.reward_item_count,
        "is_storyline": quest.is_storyline,
        "requires_warfare": quest.requires_warfare,
        "take_dialog": _dialog_to_dict(quest.take_dialog),
        "stages": [_stage_to_dict(stage) for stage in quest.stages],
        "on_init_actions": [dict(item) for item in quest.on_init_actions],
        "on_complete_actions": [
            dict(item) for item in quest.on_complete_actions
        ],
        "on_fail_actions": [dict(item) for item in quest.on_fail_actions],
        "taken_info": quest.taken_info,
        "complete_info": quest.complete_info,
        "available_info": quest.available_info,
        "done_info": quest.done_info,
        "cleanup_infos": list(quest.cleanup_infos),
        "extra_condlists": [dict(item) for item in quest.extra_condlists],
    }


def workspace_to_dict(workspace: WorkspaceProject) -> dict[str, Any]:
    """Возвращает JSON-совместимое представление рабочей зоны."""
    palette: dict[str, list[dict[str, str]]] = {}
    for category in PALETTE_CATEGORIES:
        palette[category] = [
            {
                "id": str(record.get("id") or ""),
                "label": str(record.get("label") or record.get("id") or ""),
            }
            for record in (workspace.palette or {}).get(category, [])
            if str(record.get("id") or "").strip()
        ]
    return {
        "version": WORKSPACE_FORMAT_VERSION,
        "workspace_name": workspace.workspace_name,
        "palette": palette,
        "info_portions": list(workspace.info_portions or []),
        "custom_npcs": [dict(record) for record in workspace.custom_npcs or []],
        "custom_squads": [
            dict(record) for record in workspace.custom_squads or []
        ],
        "vanilla_root": workspace.vanilla_root,
        "active_quest_index": workspace.active_quest_index,
        "active_step_index": workspace.active_step_index,
        "quests": [_quest_to_dict(quest) for quest in workspace.quests],
        "free_dialogs": [
            _dialog_to_dict(dialog) for dialog in workspace.free_dialogs
        ],
    }


# ---------------------------------------------------------------------------
# dict -> dataclass
# ---------------------------------------------------------------------------


def _phrase_from_dict(data: dict[str, Any]) -> PhraseNode:
    """Восстанавливает реплику и её поддерево."""
    return PhraseNode(
        id=str(data.get("id") or "p0"),
        speaker=str(data.get("speaker") or "actor"),
        text_ru=str(data.get("text_ru") or ""),
        text_en=str(data.get("text_en") or ""),
        conditions=[
            dict(item) for item in data.get("conditions") or [] if isinstance(item, dict)
        ],
        actions=[
            dict(item) for item in data.get("actions") or [] if isinstance(item, dict)
        ],
        children=[
            _phrase_from_dict(child)
            for child in data.get("children") or []
            if isinstance(child, dict)
        ],
    )


def normalize_dialog_rules_to_actor(phrases: list[PhraseNode]) -> bool:
    """Переносит условия и действия с реплик NPC на ближайшую реплику игрока.

    Канон X-Ray: условия показа и действия выбора задаются только на
    репликах ``actor``; реплика ``npc`` содержит лишь текст ответа. Функция
    рекурсивно обходит лес ``phrases``, дописывает правила узла ``npc`` в
    конец списков ближайшего родительского узла ``actor`` (без дублей) и
    очищает сам узел NPC. Если родителя-игрока нет, правила удаляются.

    Args:
        phrases (list[PhraseNode]): Корневые реплики диалога.

    Returns:
        bool: True, если хотя бы один узел был изменён.
    """
    changed = False

    def walk(nodes: list[PhraseNode], actor_parent: PhraseNode | None) -> None:
        nonlocal changed
        for node in nodes:
            if node.speaker == "actor":
                parent = node
            else:
                parent = actor_parent
            if node.speaker != "actor" and (node.conditions or node.actions):
                if parent is not None:
                    for condition in node.conditions:
                        item = dict(condition)
                        if item not in parent.conditions:
                            parent.conditions.append(item)
                    for action in node.actions:
                        item = dict(action)
                        if item not in parent.actions:
                            parent.actions.append(item)
                node.conditions = []
                node.actions = []
                changed = True
            walk(node.children, parent)

    walk(phrases, None)
    return changed


def _normalize_workspace_dialog_rules(workspace: WorkspaceProject) -> None:
    """Применяет канон реплик ``actor`` ко всем диалогам рабочей зоны."""
    for quest in workspace.quests:
        normalize_dialog_rules_to_actor(quest.take_dialog.phrases)
        for stage in quest.stages:
            for dialog in stage.dialogs:
                normalize_dialog_rules_to_actor(dialog.phrases)
    for dialog in workspace.free_dialogs:
        normalize_dialog_rules_to_actor(dialog.phrases)


def _dialog_from_dict(data: dict[str, Any]) -> DialogDraft:
    """Восстанавливает черновик диалога."""
    phrases = [
        _phrase_from_dict(item)
        for item in data.get("phrases") or []
        if isinstance(item, dict)
    ]
    raw_max = data.get("max_completions")
    try:
        max_completions = int(raw_max) if raw_max is not None else 0
    except (TypeError, ValueError):
        max_completions = 0
    return DialogDraft(
        id=str(data.get("id") or "dialog"),
        npc_id=str(data.get("npc_id") or ""),
        phrases=phrases,
        preconditions=[
            dict(item)
            for item in data.get("preconditions") or []
            if isinstance(item, dict)
        ],
        mode=str(data.get("mode") or "repeatable"),
        task_title_ru=str(data.get("task_title_ru") or ""),
        task_descr_ru=str(data.get("task_descr_ru") or ""),
        task_target_alias=str(data.get("task_target_alias") or ""),
        max_completions=max_completions,
    )


def _stage_from_dict(data: dict[str, Any]) -> StageDraft:
    """Восстанавливает черновик этапа."""
    return StageDraft(
        id=str(data.get("id") or "s1"),
        title_ru=str(data.get("title_ru") or ""),
        title_en=str(data.get("title_en") or ""),
        descr_ru=str(data.get("descr_ru") or ""),
        descr_en=str(data.get("descr_en") or ""),
        target_alias=str(data.get("target_alias") or ""),
        target_squad_id=str(data.get("target_squad_id") or ""),
        start_actions=[
            dict(item)
            for item in data.get("start_actions") or []
            if isinstance(item, dict)
        ],
        dialogs=[
            _dialog_from_dict(item)
            for item in data.get("dialogs") or []
            if isinstance(item, dict)
        ],
        transition_conditions=[
            dict(item)
            for item in data.get("transition_conditions") or []
            if isinstance(item, dict)
        ],
        fail_conditions=[
            dict(item)
            for item in data.get("fail_conditions") or []
            if isinstance(item, dict)
        ],
        descr_variants=[
            dict(item)
            for item in data.get("descr_variants") or []
            if isinstance(item, dict)
        ],
        target_variants=[
            dict(item)
            for item in data.get("target_variants") or []
            if isinstance(item, dict)
        ],
        warfare_capture=(
            dict(data["warfare_capture"])
            if isinstance(data.get("warfare_capture"), dict)
            else None
        ),
        msg_complete_ru=str(data.get("msg_complete_ru") or ""),
        msg_complete_en=str(data.get("msg_complete_en") or ""),
    )


def _quest_from_dict(data: dict[str, Any]) -> QuestDraft:
    """Восстанавливает черновик квеста."""
    take_data = data.get("take_dialog")
    take_dialog = (
        _dialog_from_dict(take_data)
        if isinstance(take_data, dict)
        else DialogDraft(id="take")
    )
    stages = [
        _stage_from_dict(item)
        for item in data.get("stages") or []
        if isinstance(item, dict)
    ]
    return QuestDraft(
        id=str(data.get("id") or "quest"),
        title_ru=str(data.get("title_ru") or "Новый квест"),
        title_en=str(data.get("title_en") or ""),
        descr_ru=str(data.get("descr_ru") or ""),
        descr_en=str(data.get("descr_en") or ""),
        giver_npc=str(data.get("giver_npc") or ""),
        reward_money=int(data.get("reward_money") or 0),
        reward_item=str(data.get("reward_item") or ""),
        reward_item_count=int(data.get("reward_item_count") or 1),
        is_storyline=bool(data.get("is_storyline", True)),
        requires_warfare=bool(data.get("requires_warfare", False)),
        take_dialog=take_dialog,
        stages=stages,
        on_init_actions=[
            dict(item)
            for item in data.get("on_init_actions") or []
            if isinstance(item, dict)
        ],
        on_complete_actions=[
            dict(item)
            for item in data.get("on_complete_actions") or []
            if isinstance(item, dict)
        ],
        on_fail_actions=[
            dict(item)
            for item in data.get("on_fail_actions") or []
            if isinstance(item, dict)
        ],
        taken_info=str(data.get("taken_info") or ""),
        complete_info=str(data.get("complete_info") or ""),
        available_info=str(data.get("available_info") or ""),
        done_info=str(data.get("done_info") or ""),
        cleanup_infos=[
            str(item)
            for item in data.get("cleanup_infos") or []
            if str(item).strip()
        ],
        extra_condlists=[
            dict(item)
            for item in data.get("extra_condlists") or []
            if isinstance(item, dict)
        ],
    )


def workspace_from_dict(data: dict[str, Any]) -> WorkspaceProject:
    """Восстанавливает рабочую зону из словаря."""
    palette_data = data.get("palette") or {}
    palette: dict[str, list[dict[str, str]]] = {}
    if isinstance(palette_data, dict):
        for category in PALETTE_CATEGORIES:
            records = palette_data.get(category) or []
            palette[category] = [
                {
                    "id": str(record.get("id") or ""),
                    "label": str(
                        record.get("label") or record.get("id") or ""
                    ),
                }
                for record in records
                if isinstance(record, dict)
                and str(record.get("id") or "").strip()
            ]

    quests = [
        _quest_from_dict(item)
        for item in data.get("quests") or []
        if isinstance(item, dict)
    ]
    info_portions = [
        str(item) for item in data.get("info_portions") or [] if str(item).strip()
    ]
    custom_npcs = [
        dict(item)
        for item in data.get("custom_npcs") or []
        if isinstance(item, dict)
    ]
    custom_squads = [
        dict(item)
        for item in data.get("custom_squads") or []
        if isinstance(item, dict)
    ]
    free_dialogs = [
        _dialog_from_dict(item)
        for item in data.get("free_dialogs") or []
        if isinstance(item, dict)
    ]
    return WorkspaceProject(
        workspace_name=str(data.get("workspace_name") or "my_story_mod"),
        quests=quests,
        free_dialogs=free_dialogs,
        palette=palette,
        info_portions=info_portions,
        custom_npcs=custom_npcs,
        custom_squads=custom_squads,
        vanilla_root=str(data.get("vanilla_root") or ""),
        active_quest_index=max(0, int(data.get("active_quest_index") or 0)),
        active_step_index=max(0, int(data.get("active_step_index") or 0)),
    )


# ---------------------------------------------------------------------------
# Публичные функции
# ---------------------------------------------------------------------------


def save_workspace_json(workspace: WorkspaceProject, path: str | Path) -> Path:
    """Сохраняет рабочую зону в JSON (UTF-8, без ASCII-escape кириллицы)."""
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    payload = workspace_to_dict(workspace)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return target


def load_workspace_json(path: str | Path) -> WorkspaceProject:
    """Загружает рабочую зону из JSON, созданного :func:`save_workspace_json`.

    После разбора применяется канон X-Ray: условия и действия с реплик
    ``npc`` переносятся на ближайшую родительскую реплику ``actor``.
    """
    source = Path(path)
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Файл проекта должен содержать JSON-объект.")
    workspace = workspace_from_dict(data)
    _normalize_workspace_dialog_rules(workspace)
    return workspace


__all__ = [
    "WORKSPACE_FORMAT_VERSION",
    "get_default_projects_dir",
    "load_workspace_json",
    "normalize_dialog_rules_to_actor",
    "save_workspace_json",
    "workspace_from_dict",
    "workspace_to_dict",
]
