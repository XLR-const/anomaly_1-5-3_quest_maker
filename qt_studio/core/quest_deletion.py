"""Каскадное удаление квестов с защитой Diamond DAG.

Модуль не зависит от Qt: он анализирует черновики :mod:`qt_studio.core.models`
и аккуратно вычищает ссылки в сохраняемых квестах и Палитре.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from qt_studio.core.models import DialogDraft, QuestDraft, WorkspaceProject

_INFO_CONDITION_TYPES = {"has_info", "dont_has_info"}


@dataclass
class CascadeDeletePlan:
    """Результат анализа каскадного удаления."""

    target_quest_id: str
    target_title: str = ""
    cascade_quest_ids: list[str] = field(default_factory=list)
    parent_quest_ids: list[str] = field(default_factory=list)
    detached_quest_ids: list[str] = field(default_factory=list)
    cascade_info_portions: list[str] = field(default_factory=list)
    remaining_quest_ids: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        """Количество удаляемых квестов."""
        return len(self.cascade_quest_ids)

    @property
    def quest_ids(self) -> list[str]:
        """Псевдоним списка удаляемых квестов."""
        return self.cascade_quest_ids


# ---------------------------------------------------------------------------
# Обход действий, условий и диалогов
# ---------------------------------------------------------------------------


def _walk_phrases(dialog: DialogDraft | None):
    """Обходит все реплики диалога без циклов."""
    if dialog is None:
        return
    seen: set[int] = set()

    def walk(node) -> None:
        if node is None or id(node) in seen:
            return
        seen.add(id(node))
        yield node
        for child in getattr(node, "children", None) or []:
            yield from walk(child)

    for root in getattr(dialog, "phrases", None) or []:
        yield from walk(root)


def _iter_dialogs(quest: QuestDraft):
    """Все диалоги квеста: взятие и диалоги этапов."""
    seen: set[int] = set()

    def emit(dialog) -> None:
        if dialog is None or id(dialog) in seen:
            return
        seen.add(id(dialog))
        yield dialog

    yield from emit(getattr(quest, "take_dialog", None))
    for stage in getattr(quest, "stages", None) or []:
        for dialog in getattr(stage, "dialogs", None) or []:
            yield from emit(dialog)


def iter_quest_actions(quest: QuestDraft):
    """Все словари действий квеста (для чтения)."""
    for field_name in (
        "on_init_actions",
        "on_complete_actions",
        "on_fail_actions",
    ):
        for action in getattr(quest, field_name, None) or []:
            if isinstance(action, dict):
                yield action
    for stage in getattr(quest, "stages", None) or []:
        for action in getattr(stage, "start_actions", None) or []:
            if isinstance(action, dict):
                yield action
    for dialog in _iter_dialogs(quest):
        for phrase in _walk_phrases(dialog):
            for action in getattr(phrase, "actions", None) or []:
                if isinstance(action, dict):
                    yield action


def iter_quest_action_lists(quest: QuestDraft):
    """Списки действий квеста (для изменения на месте)."""
    for field_name in (
        "on_init_actions",
        "on_complete_actions",
        "on_fail_actions",
    ):
        value = getattr(quest, field_name, None)
        if isinstance(value, list):
            yield value
    for stage in getattr(quest, "stages", None) or []:
        value = getattr(stage, "start_actions", None)
        if isinstance(value, list):
            yield value
    for dialog in _iter_dialogs(quest):
        for phrase in _walk_phrases(dialog):
            value = getattr(phrase, "actions", None)
            if isinstance(value, list):
                yield value


def iter_quest_conditions(quest: QuestDraft):
    """Все словари условий квеста (для чтения)."""
    for dialog in _iter_dialogs(quest):
        for condition in getattr(dialog, "preconditions", None) or []:
            if isinstance(condition, dict):
                yield condition
        for phrase in _walk_phrases(dialog):
            for condition in getattr(phrase, "conditions", None) or []:
                if isinstance(condition, dict):
                    yield condition
    for stage in getattr(quest, "stages", None) or []:
        for field_name in (
            "transition_conditions",
            "fail_conditions",
        ):
            for condition in getattr(stage, field_name, None) or []:
                if isinstance(condition, dict):
                    yield condition
        for variant_field in ("descr_variants", "target_variants"):
            for variant in getattr(stage, variant_field, None) or []:
                if isinstance(variant, dict):
                    for condition in variant.get("when") or []:
                        if isinstance(condition, dict):
                            yield condition
    for condlist in getattr(quest, "extra_condlists", None) or []:
        if isinstance(condlist, dict):
            for condition in condlist.get("when") or []:
                if isinstance(condition, dict):
                    yield condition


def iter_quest_condition_lists(quest: QuestDraft):
    """Списки условий квеста (для изменения на месте)."""
    for dialog in _iter_dialogs(quest):
        value = getattr(dialog, "preconditions", None)
        if isinstance(value, list):
            yield value
        for phrase in _walk_phrases(dialog):
            value = getattr(phrase, "conditions", None)
            if isinstance(value, list):
                yield value
    for stage in getattr(quest, "stages", None) or []:
        for field_name in ("transition_conditions", "fail_conditions"):
            value = getattr(stage, field_name, None)
            if isinstance(value, list):
                yield value
        for variant_field in ("descr_variants", "target_variants"):
            for variant in getattr(stage, variant_field, None) or []:
                if isinstance(variant, dict) and isinstance(
                    variant.get("when"), list
                ):
                    yield variant["when"]
    for condlist in getattr(quest, "extra_condlists", None) or []:
        if isinstance(condlist, dict) and isinstance(
            condlist.get("when"), list
        ):
            yield condlist["when"]


def _action_target(action: dict) -> str:
    """ID квеста, на который ссылается действие."""
    return str(
        action.get("target_quest_id")
        or action.get("task_id")
        or action.get("quest_id")
        or ""
    ).strip()


# ---------------------------------------------------------------------------
# Инфопоршни
# ---------------------------------------------------------------------------


def collect_quest_own_infos(quest: QuestDraft) -> set[str]:
    """Поршни, которые порождает сам квест (без чужих ссылок)."""
    infos: set[str] = set()
    for value in (
        quest.effective_complete_info(),
        str(getattr(quest, "complete_info", "") or "").strip(),
        str(getattr(quest, "done_info", "") or "").strip(),
        str(getattr(quest, "taken_info", "") or "").strip(),
    ):
        if value:
            infos.add(value)
    for value in getattr(quest, "cleanup_infos", None) or []:
        text = str(value or "").strip()
        if text:
            infos.add(text)

    for action in iter_quest_actions(quest):
        kind = str(action.get("type") or "")
        if kind == "give_info":
            value = str(action.get("info") or "").strip()
            if value:
                infos.add(value)
        elif kind == "start_next_quest":
            bridge_info = str(
                action.get("bridge_ready_info")
                or action.get("bridge_info")
                or ""
            ).strip()
            if bridge_info:
                infos.add(bridge_info)
            elif action.get("add_bridge_stage"):
                infos.add(f"{quest.id}_bridge_ready")
    return infos


def collect_dialog_own_infos(dialog: DialogDraft) -> set[str]:
    """Поршни свободного диалога: GiveInfo и служебные ``_done/_active``."""
    infos: set[str] = set()
    dialog_id = str(getattr(dialog, "id", "") or "").strip()
    if dialog_id:
        infos.update(
            {
                f"{dialog_id}_done",
                f"{dialog_id}_active",
                f"{dialog_id}_task",
            }
        )
        limit = max(1, int(getattr(dialog, "max_completions", 0) or 0))
        for index in range(1, limit + 1):
            infos.add(f"{dialog_id}_done_{index}")
        task_id = f"{dialog_id}_task"
        infos.update(
            {
                f"{task_id}_done",
                f"{task_id}_active",
            }
        )
        for index in range(1, limit + 1):
            infos.add(f"{task_id}_done_{index}")
    for phrase in _walk_phrases(dialog):
        for action in getattr(phrase, "actions", None) or []:
            if not isinstance(action, dict):
                continue
            if str(action.get("type") or "") == "give_info":
                value = str(action.get("info") or "").strip()
                if value:
                    infos.add(value)
    return infos


def _collect_squad_death_infos(
    workspace: WorkspaceProject, quest: QuestDraft
) -> set[str]:
    """``death_infos`` отрядов, которые использует удаляемый квест."""
    infos: set[str] = set()
    squad_ids: set[str] = set()
    custom = {
        str(record.get("id") or ""): record
        for record in getattr(workspace, "custom_squads", None) or []
        if isinstance(record, dict)
    }
    for stage in getattr(quest, "stages", None) or []:
        target = str(getattr(stage, "target_squad_id", "") or "").strip()
        if target:
            squad_ids.add(target)
        for condition in getattr(stage, "transition_conditions", None) or []:
            if not isinstance(condition, dict):
                continue
            for key in ("death_info", "info"):
                if str(condition.get("type") or "") == "squad_dead":
                    value = str(condition.get(key) or "").strip()
                    if value:
                        infos.add(value)
            for key in ("squad_id", "squad_alias"):
                value = str(condition.get(key) or "").strip()
                if value:
                    squad_ids.add(value)
        for action in getattr(stage, "start_actions", None) or []:
            if not isinstance(action, dict):
                continue
            for key in ("squad_alias", "squad_id"):
                value = str(action.get(key) or "").strip()
                if value:
                    squad_ids.add(value)
    for squad_id in squad_ids:
        record = custom.get(squad_id)
        if record is None:
            continue
        for value in record.get("death_infos") or []:
            text = str(value or "").strip()
            if text:
                infos.add(text)
    return infos


def _collect_free_dialog_infos(workspace: WorkspaceProject) -> set[str]:
    infos: set[str] = set()
    for dialog in getattr(workspace, "free_dialogs", None) or []:
        infos.update(collect_dialog_own_infos(dialog))
    return infos


# ---------------------------------------------------------------------------
# Граф зависимостей
# ---------------------------------------------------------------------------


def _build_edges(
    workspace: WorkspaceProject,
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Возвращает ``(children, parents)`` по всем видам связей."""
    quests = list(workspace.quests)
    by_id = {str(quest.id): quest for quest in quests}
    children: dict[str, set[str]] = {quest.id: set() for quest in quests}
    parents: dict[str, set[str]] = {quest.id: set() for quest in quests}

    produced_by: dict[str, set[str]] = {}
    for quest in quests:
        for info in collect_quest_own_infos(quest):
            produced_by.setdefault(info, set()).add(quest.id)

    def link(parent_id: str, child_id: str) -> None:
        if parent_id == child_id:
            return
        if parent_id not in by_id or child_id not in by_id:
            return
        children[parent_id].add(child_id)
        parents[child_id].add(parent_id)

    for quest in quests:
        for action in iter_quest_actions(quest):
            if str(action.get("type") or "") != "start_next_quest":
                continue
            link(quest.id, _action_target(action))

        available = str(getattr(quest, "available_info", "") or "").strip()
        if available:
            for parent_id in produced_by.get(available, set()):
                link(parent_id, quest.id)

        for condition in iter_quest_conditions(quest):
            if str(condition.get("type") or "") != "has_info":
                continue
            info = str(condition.get("info") or "").strip()
            if not info:
                continue
            for parent_id in produced_by.get(info, set()):
                link(parent_id, quest.id)
    return children, parents


def _deletable_subgraph(
    target_id: str,
    children: dict[str, set[str]],
    parents: dict[str, set[str]],
) -> tuple[set[str], set[str]]:
    """Каскад с greatest fixed point: узел удаляем, только если все родители тоже удаляемы."""
    reachable: set[str] = {target_id}
    queue = [target_id]
    while queue:
        node = queue.pop()
        for child in children.get(node, set()):
            if child not in reachable:
                reachable.add(child)
                queue.append(child)

    deletable = set(reachable)
    changed = True
    while changed:
        changed = False
        for node in list(deletable):
            if node == target_id:
                continue
            outside = {
                parent for parent in parents.get(node, set())
                if parent not in deletable
            }
            if outside:
                deletable.discard(node)
                changed = True
    return deletable, reachable - deletable


def analyze_cascade_delete(
    workspace: WorkspaceProject, target_quest_id: str
) -> CascadeDeletePlan:
    """Строит план каскадного удаления квеста и его подграфа."""
    target_id = str(target_quest_id or "").strip()
    by_id = {str(quest.id): quest for quest in workspace.quests}
    if target_id not in by_id:
        raise ValueError(f"Квест не найден: {target_id!r}")

    children, parents = _build_edges(workspace)
    deletable, detached = _deletable_subgraph(target_id, children, parents)
    ordered = [
        str(quest.id) for quest in workspace.quests if str(quest.id) in deletable
    ]

    parent_ids: set[str] = set()
    for deleted_id in deletable:
        for parent_id in parents.get(deleted_id, set()):
            if parent_id not in deletable:
                parent_ids.add(parent_id)

    produced: set[str] = set()
    for deleted_id in deletable:
        quest = by_id[deleted_id]
        produced.update(collect_quest_own_infos(quest))
        produced.update(_collect_squad_death_infos(workspace, quest))

    protected: set[str] = set()
    for quest in workspace.quests:
        if quest.id not in deletable:
            protected.update(collect_quest_own_infos(quest))
    protected.update(_collect_free_dialog_infos(workspace))

    infos = sorted(info for info in produced - protected if info)
    remaining = [
        str(quest.id) for quest in workspace.quests if quest.id not in deletable
    ]
    return CascadeDeletePlan(
        target_quest_id=target_id,
        target_title=str(getattr(by_id[target_id], "title_ru", "") or target_id),
        cascade_quest_ids=ordered,
        parent_quest_ids=[
            str(quest.id) for quest in workspace.quests
            if str(quest.id) in parent_ids
        ],
        detached_quest_ids=[
            str(quest.id) for quest in workspace.quests
            if str(quest.id) in detached
        ],
        cascade_info_portions=infos,
        remaining_quest_ids=remaining,
    )


def _remove_actions_to(
    quest: QuestDraft, deleted_ids: set[str]
) -> None:
    for actions in iter_quest_action_lists(quest):
        actions[:] = [
            action
            for action in actions
            if not (
                isinstance(action, dict)
                and str(action.get("type") or "")
                in {"start_next_quest", "give_task"}
                and _action_target(action) in deleted_ids
            )
        ]


def _remove_info_conditions(
    quest: QuestDraft, infos: set[str]
) -> None:
    if not infos:
        return
    for conditions in iter_quest_condition_lists(quest):
        conditions[:] = [
            condition
            for condition in conditions
            if not (
                isinstance(condition, dict)
                and str(condition.get("type") or "") in _INFO_CONDITION_TYPES
                and str(condition.get("info") or "").strip() in infos
            )
        ]


def _remove_from_workspace_infos(
    workspace: WorkspaceProject, infos: set[str]
) -> None:
    if not infos:
        return
    workspace.info_portions[:] = [
        info for info in workspace.info_portions if info not in infos
    ]
    palette_infos = workspace.palette.get("info_portions")
    if isinstance(palette_infos, list):
        workspace.palette["info_portions"] = [
            record
            for record in palette_infos
            if not (
                isinstance(record, dict)
                and str(record.get("id") or "") in infos
            )
        ]


def execute_cascade_delete(
    workspace: WorkspaceProject, plan: CascadeDeletePlan
) -> None:
    """Выполняет план: удаляет квесты, чистит ссылки и поршни Палитры."""
    deleted_ids = set(plan.cascade_quest_ids)
    if not deleted_ids:
        return
    if len(deleted_ids) >= len(workspace.quests):
        raise ValueError(
            "Нельзя удалить все квесты проекта: должен остаться минимум один."
        )

    workspace.quests[:] = [
        quest for quest in workspace.quests if quest.id not in deleted_ids
    ]
    for quest in workspace.quests:
        _remove_actions_to(quest, deleted_ids)
        _remove_info_conditions(
            quest, set(plan.cascade_info_portions)
        )
    _remove_from_workspace_infos(
        workspace, set(plan.cascade_info_portions)
    )
    if workspace.quests:
        workspace.active_quest_index = max(
            0, min(workspace.active_quest_index, len(workspace.quests) - 1)
        )
        active = workspace.quests[workspace.active_quest_index]
        workspace.active_step_index = max(
            0, min(workspace.active_step_index, len(active.stages) + 1)
        )
    else:  # pragma: no cover - защищено выше
        workspace.active_quest_index = 0
        workspace.active_step_index = 0


__all__ = [
    "CascadeDeletePlan",
    "analyze_cascade_delete",
    "collect_dialog_own_infos",
    "collect_quest_own_infos",
    "execute_cascade_delete",
    "iter_quest_action_lists",
    "iter_quest_actions",
    "iter_quest_condition_lists",
    "iter_quest_conditions",
]
