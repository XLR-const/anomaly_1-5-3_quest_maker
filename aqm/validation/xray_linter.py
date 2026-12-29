"""Семантический линтер X-Ray/Anomaly для квестовых проектов.

Модуль реализует правила ``XRAY-*`` из ``docs/VALIDATION_SPEC.md`` (§4.5).
Он не читает ``_unpacked/`` и не пишет в ``examples/``: единственные
источники данных — :class:`~aqm.core.models.ModProject` и необязательная
:class:`~aqm.db.repository.GameDatabase`.

Линтер намеренно не бросает исключений: все замечания складываются в
:class:`~aqm.validation.report.ValidationReport`.
"""

from __future__ import annotations

import inspect
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterator

from aqm.core.models import (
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
    Quest,
    QuestCondlist,
    RemoveInfo,
    RemoveSquad,
    SetTarget,
    SmartOwner,
    SpawnNpcItem,
    SpawnSquad,
)
from aqm.db.repository import GameDatabase
from aqm.paths import find_workspace_root, get_default_vanilla_dir
from aqm.validation.base import BaseValidator
from aqm.validation.report import (
    Severity,
    ValidationIssue,
    ValidationReport,
)

#: Небезопасные/технические ID ``start_dialog`` для кастомного NPC.
_UNSAFE_START_DIALOGS = frozenset({"hello_dialog", "dm_hello_dialog"})

#: Роли NPC из БД, для которых ``meet``-диалог может перекрыть ``actor_dialog``.
_UNIQUE_MEET_ROLES = frozenset(
    {"trader", "barmen", "barman", "mechanic", "leader", "unique"}
)

#: Подстроки id/имени, указывающие на уникального торговца/лидера.
_UNIQUE_MEET_MARKERS = (
    "trader",
    "barmen",
    "barman",
    "mechanic",
    "leader",
    "торгов",
    "бармен",
    "механик",
    "лидер",
)


class XrayLinter:
    """Проверяет проект на типичные ошибки рантайма X-Ray/Anomaly.

    Args:
        db (GameDatabase | None): База ассетов для data-driven проверок
            (уникальные ``meet``-NPC). ``None`` отключает только те правила,
            которым нужна БД.
        report (ValidationReport): Накопительный отчёт валидации.
    """

    def __init__(
        self, db: GameDatabase | None, report: ValidationReport
    ) -> None:
        self.db = db
        self.report = report
        self._project: ModProject | None = None
        self._custom_npc_aliases: set[str] = set()
        self._custom_npc_spawn_smarts: set[str] = set()
        self._custom_npc_spawn_by_alias: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Публичная точка входа
    # ------------------------------------------------------------------

    def validate(self, project: ModProject) -> None:
        """Добавляет в отчёт все замечания ``XRAY-*`` для проекта.

        Args:
            project (ModProject): Проверяемый проект мода.
        """
        self._project = project
        self._custom_npc_aliases: set[str] = set()
        self._custom_npc_spawn_smarts: set[str] = set()
        self._custom_npc_spawn_by_alias: dict[str, str] = {}
        for npc in (getattr(project, "npcs", None) or {}).values():
            aliases: set[str] = set()
            for value in (
                getattr(npc, "id", None),
                getattr(npc, "character_profile", None),
                getattr(npc, "story_id", None),
            ):
                name = str(value or "").strip()
                if name:
                    self._custom_npc_aliases.add(name)
                    aliases.add(name)
            spawn_smart = str(
                getattr(npc, "spawn_smart", None) or ""
            ).strip()
            if spawn_smart:
                self._custom_npc_spawn_smarts.add(spawn_smart)
                for name in aliases:
                    self._custom_npc_spawn_by_alias[name] = spawn_smart
        self._check_names(project)

        for quest in project.quests.values():
            self._check_quest(quest)

        for dialog in project.dialogs.values():
            self._check_dialog(dialog)

        self._check_custom_npc_dialogs(project)
        self._check_bridge_rewards(project)
        self._check_localization(project)

    # ------------------------------------------------------------------
    # Общие помощники
    # ------------------------------------------------------------------

    @staticmethod
    def _dialog_id(dialog: Dialog) -> str:
        """Возвращает канонический ID диалога."""
        return str(
            getattr(dialog, "dialog_id", None)
            or getattr(dialog, "id", None)
            or "<dialog>"
        )

    @staticmethod
    def _role(dialog: Dialog) -> str:
        """Возвращает нормализованную роль диалога."""
        role = str(getattr(dialog, "role", None) or "").strip().lower()
        if role:
            return role
        dialog_id = XrayLinter._dialog_id(dialog).lower()
        if "turnin" in dialog_id or "turn_in" in dialog_id:
            return "turnin"
        if "take" in dialog_id:
            return "take"
        return ""

    def _find_squad(self, alias: str | None) -> CustomSquad | None:
        """Ищет ``CustomSquad`` проекта по id, story_id или ключу карты."""
        if not alias or self._project is None:
            return None
        value = str(alias).strip()
        if not value:
            return None
        for key, squad in self._project.squads.items():
            if value in (
                str(key),
                str(getattr(squad, "id", "") or ""),
                str(getattr(squad, "story_id", "") or ""),
            ):
                return squad
        return None

    def _linked_quest(self, dialog: Dialog) -> Quest | None:
        """Находит квест, связанный с диалогом."""
        if self._project is None:
            return None
        task_id = getattr(dialog, "task_id", None)
        if task_id and task_id in self._project.quests:
            return self._project.quests[task_id]
        dialog_id = self._dialog_id(dialog)
        for quest in self._project.quests.values():
            linked = [quest.dialog_id, *quest.dialog_ids]
            if dialog_id in linked:
                return quest
        return None

    def _linked_dialogs(self, quest: Quest) -> Iterator[Dialog]:
        """Итерирует диалоги, связанные с квестом."""
        if self._project is None:
            return
        ids = {quest.dialog_id, *quest.dialog_ids}
        for dialog in self._project.dialogs.values():
            if self._dialog_id(dialog) in ids or getattr(
                dialog, "task_id", None
            ) == quest.id:
                yield dialog

    @staticmethod
    def _quest_action_lists(
        quest: Quest,
    ) -> Iterator[tuple[str, list[Any]]]:
        """Итерирует списки действий квеста с человекочитаемым владельцем."""
        yield (
            f"{quest.id}.on_init_actions",
            list(getattr(quest, "on_init_actions", None) or []),
        )
        yield (
            f"{quest.id}.on_complete_actions",
            list(getattr(quest, "on_complete_actions", None) or []),
        )
        yield (
            f"{quest.id}.on_fail_actions",
            list(getattr(quest, "on_fail_actions", None) or []),
        )
        for stage_id, stage in sorted(
            (getattr(quest, "stages", None) or {}).items()
        ):
            yield (
                f"{quest.id}.stage_{stage_id}.on_start_actions",
                list(getattr(stage, "on_start_actions", None) or []),
            )

    def _giver_smarts(self, quest: Quest) -> set[str]:
        """Возвращает смарты только самого NPC-квестодателя.

        Смарты цели этапа здесь намеренно не учитываются: ``ClearSmart`` на
        смарте цели — штатный сценарий и не должен давать
        ``XRAY-SPAWN-001``.

        Args:
            quest (Quest): Проверяемый квест.

        Returns:
            set[str]: ``spawn_smart`` квестодателя (если он кастомный NPC).
        """
        values: set[str] = set()
        giver_ids = [
            str(value or "").strip()
            for value in (
                getattr(quest, "npc_id", None),
                getattr(quest, "giver_npc_id", None),
            )
            if str(value or "").strip()
        ]
        for name in giver_ids:
            smart = self._custom_npc_spawn_by_alias.get(name)
            if smart:
                values.add(smart)

        # Обратная совместимость для проектов без явного NPC-квестодателя:
        # только в этом случае цель этапа считается единственным маркером.
        if not values and not giver_ids and not self._custom_npc_spawn_by_alias:
            for stage in (getattr(quest, "stages", None) or {}).values():
                target = str(getattr(stage, "target_alias", "") or "").strip()
                if target:
                    values.add(target)
        return values

    def _has_completion_path(self, quest: Quest) -> bool:
        """True, если у квеста есть явный путь завершения."""
        if getattr(quest, "return_to_giver_stage", None) is not None:
            return True
        for condlist in getattr(quest, "extra_condlists", None) or []:
            if isinstance(condlist, QuestCondlist) and condlist.result == "complete":
                return True
        last_stage = max(quest.stages) if quest.stages else 0
        rules = (getattr(quest, "transfer_conditions", None) or {}).get(
            last_stage, {}
        )
        if rules.get("complete"):
            return True
        for dialog in self._linked_dialogs(quest):
            for phrase in (getattr(dialog, "phrases", None) or {}).values():
                if any(
                    isinstance(action, CompleteTask)
                    for action in (getattr(phrase, "actions", None) or [])
                ):
                    return True
        return False

    # ------------------------------------------------------------------
    # Проверки квестов
    # ------------------------------------------------------------------

    def _check_quest(self, quest: Quest) -> None:
        """Запускает все проверки, относящиеся к одному квесту."""
        self._check_clear_smart(quest)
        self._check_spawn_squad(quest)
        self._check_spawn_npc_item(quest)
        self._check_cleanup(quest)
        self._check_modes(quest)
        self._check_warfare(quest)
        self._check_task_transfer(quest)
        self._check_set_target_order(quest)

    def _check_clear_smart(self, quest: Quest) -> None:
        """``XRAY-SPAWN-001``: очистка смарта квестодателя и порядок действий."""
        giver_smarts = self._giver_smarts(quest)
        for owner, actions in self._quest_action_lists(quest):
            spawned_smarts: set[str] = set()
            for index, action in enumerate(actions):
                if isinstance(action, SpawnSquad):
                    spawned_smarts.add(str(action.smart_alias))
                    continue
                if not isinstance(action, ClearSmart):
                    continue
                smart = str(action.smart_alias)
                if not action.allow_giver_smart and smart in giver_smarts:
                    self.report.add(
                        "XRAY-SPAWN-001",
                        Severity.ERROR,
                        f"{owner}.clear_smart[{index}]",
                        (
                            f"ClearSmart очищает смарт '{smart}', который "
                            "используется как смарт квестодателя."
                        ),
                        hint=(
                            "Разведите точку спавна и смарт квестодателя либо "
                            "явно задайте allow_giver_smart=True."
                        ),
                        owner="quest",
                        smart=smart,
                    )
                if smart in spawned_smarts:
                    self.report.add(
                        "XRAY-SPAWN-001",
                        Severity.ERROR,
                        f"{owner}.clear_smart[{index}]",
                        (
                            f"ClearSmart стоит после SpawnSquad для смарта "
                            f"'{smart}' в одном списке действий."
                        ),
                        hint=(
                            "Перенесите ClearSmart перед SpawnSquad: иначе он "
                            "удалит только что созданный квестовый отряд."
                        ),
                        owner="quest",
                        smart=smart,
                    )

    def _check_spawn_squad(self, quest: Quest) -> None:
        """``XRAY-SPAWN-002``: отряд появляется прямо на точке назначения."""
        for owner, actions in self._quest_action_lists(quest):
            for index, action in enumerate(actions):
                if not isinstance(action, SpawnSquad):
                    continue
                squad = self._find_squad(action.squad_alias)
                if squad is None:
                    continue
                target_smart = str(
                    getattr(squad, "target_smart", None) or ""
                ).strip()
                if (
                    getattr(action, "mode", "warfare") == "story"
                    and not target_smart
                ):
                    self.report.add(
                        "XRAY-SPAWN-004",
                        Severity.WARNING,
                        f"{owner}.spawn_squad[{index}]",
                        (
                            f"SpawnSquad(mode='story') для CustomSquad "
                            f"'{squad.id}' без target_smart: A-Life может "
                            "переназначить отряд на другой смарт, и он уйдёт "
                            "с точки спавна."
                        ),
                        hint=(
                            "Задайте CustomSquad.target_smart: тот же смарт, "
                            "что и точка спавна, для удержания, либо другой "
                            "смарт для марша."
                        ),
                        owner="squad",
                        squad=squad.id,
                    )
                if target_smart and target_smart == str(action.smart_alias):
                    self.report.add(
                        "XRAY-SPAWN-002",
                        Severity.WARNING,
                        f"{owner}.spawn_squad[{index}]",
                        (
                            f"SpawnSquad.smart_alias совпадает с "
                            f"CustomSquad.target_smart ('{target_smart}'): "
                            "отряд появляется прямо на точке назначения."
                        ),
                        hint=(
                            "Спавните отряд на отдельном смарте, чтобы он "
                            "дошёл до цели маршем."
                        ),
                        owner="stage",
                        smart=target_smart,
                        squad=squad.id,
                    )

    def _check_spawn_npc_item(self, quest: Quest) -> None:
        """``XRAY-SPAWNITEM-001/002``: порядок и адресация предмета."""
        for owner, actions in self._quest_action_lists(quest):
            saw_spawn = False
            for index, action in enumerate(actions):
                if isinstance(action, SpawnSquad):
                    saw_spawn = True
                    continue
                if not isinstance(action, SpawnNpcItem):
                    continue
                if not saw_spawn:
                    self.report.add(
                        "XRAY-SPAWNITEM-001",
                        Severity.ERROR,
                        f"{owner}.spawn_npc_item[{index}]",
                        (
                            "SpawnNpcItem стоит раньше SpawnSquad в одном "
                            "списке действий."
                        ),
                        hint=(
                            "Сначала заспавните отряд, затем кладите предмет "
                            "в инвентарь его командира."
                        ),
                        owner="stage",
                    )
                squad = self._find_squad(action.target_alias)
                if squad is not None and not str(
                    getattr(squad, "story_id", None) or ""
                ).strip():
                    self.report.add(
                        "XRAY-SPAWNITEM-002",
                        Severity.ERROR,
                        f"{owner}.spawn_npc_item[{index}]",
                        (
                            f"SpawnNpcItem.target_alias ссылается на "
                            f"CustomSquad '{squad.id}' без story_id."
                        ),
                        hint=(
                            "Задайте CustomSquad.story_id, иначе командир "
                            "отряда не будет надёжно найден."
                        ),
                        owner="squad",
                        squad=squad.id,
                    )

    def _check_cleanup(self, quest: Quest) -> None:
        """``XRAY-CLEAN-003``: удаление отряда без story_id при провале."""
        for index, action in enumerate(
            getattr(quest, "on_fail_actions", None) or []
        ):
            if not isinstance(action, RemoveSquad):
                continue
            squad = self._find_squad(action.squad_alias)
            if squad is None:
                continue
            if str(getattr(squad, "story_id", None) or "").strip():
                continue
            self.report.add(
                "XRAY-CLEAN-003",
                Severity.ERROR,
                f"{quest.id}.on_fail_actions.remove_squad[{index}]",
                (
                    f"RemoveSquad адресует CustomSquad '{squad.id}' без "
                    "story_id."
                ),
                hint="Добавьте story_id: get_story_squad иначе не найдёт отряд.",
                owner="squad",
                squad=squad.id,
            )

    def _check_modes(self, quest: Quest) -> None:
        """``XRAY-MODE-001/002/003``: смешение Warfare и Story-режимов."""
        has_capture = any(
            getattr(stage, "warfare_capture", None) is not None
            for stage in (quest.stages or {}).values()
        )
        story_spawns: list[str] = []
        warfare_spawns: list[str] = []
        for owner, actions in self._quest_action_lists(quest):
            for action in actions:
                if not isinstance(action, SpawnSquad):
                    continue
                if getattr(action, "mode", "warfare") == "story":
                    story_spawns.append(owner)
                else:
                    warfare_spawns.append(owner)

        if has_capture and story_spawns:
            self.report.add(
                "XRAY-MODE-001",
                Severity.ERROR,
                f"{quest.id}.warfare_capture",
                (
                    "В одном квесте смешаны WarfareCapture и "
                    "SpawnSquad(mode='story')."
                ),
                hint="Warfare-квест должен использовать только Warfare-спавн.",
                owner="quest",
            )
        if getattr(quest, "requires_warfare", False) and story_spawns:
            self.report.add(
                "XRAY-MODE-002",
                Severity.ERROR,
                f"{quest.id}.requires_warfare",
                (
                    "requires_warfare=True сочетается со "
                    "SpawnSquad(mode='story')."
                ),
                hint=(
                    "Уберите requires_warfare или замените Story-спавн на "
                    "Warfare-спавн."
                ),
                owner="quest",
            )
        if (
            warfare_spawns
            and not getattr(quest, "requires_warfare", False)
            and not has_capture
        ):
            self.report.add(
                "XRAY-MODE-003",
                Severity.WARNING,
                f"{quest.id}.spawn_squad",
                (
                    "SpawnSquad(mode='warfare') используется без "
                    "requires_warfare и без WarfareCapture."
                ),
                hint=(
                    "В Story/freeplay такой спавн может не работать: "
                    "добавьте requires_warfare или используйте mode='story'."
                ),
                owner="quest",
            )

    def _check_warfare(self, quest: Quest) -> None:
        """``XRAY-WARFARE-003/004``: несовместимые условия и completion-путь."""
        for index, condlist in enumerate(
            getattr(quest, "extra_condlists", None) or []
        ):
            if not isinstance(condlist, QuestCondlist):
                self.report.add(
                    "XRAY-WARFARE-003",
                    Severity.ERROR,
                    f"{quest.id}.extra_condlists[{index}]",
                    "extra_condlists содержит не QuestCondlist.",
                    hint="Передайте QuestCondlist(when=[...], result=...).",
                    owner="quest",
                )
                continue
            for condition in condlist.when:
                if isinstance(condition, (SmartOwner, HasMoney)):
                    self.report.add(
                        "XRAY-WARFARE-003",
                        Severity.ERROR,
                        f"{quest.id}.extra_condlists[{index}]",
                        (
                            f"Условие {type(condition).__name__} не "
                            "поддерживается в extra_condlists."
                        ),
                        hint=(
                            "Используйте HasInfo/DontHasInfo/HasItem или "
                            "перенесите проверку в status_functor."
                        ),
                        owner="quest",
                    )

        has_capture = any(
            getattr(stage, "warfare_capture", None) is not None
            for stage in (quest.stages or {}).values()
        )
        if (
            getattr(quest, "requires_warfare", False)
            and not has_capture
            and not self._has_completion_path(quest)
        ):
            self.report.add(
                "XRAY-WARFARE-004",
                Severity.WARNING,
                f"{quest.id}.requires_warfare",
                (
                    "requires_warfare=True без WarfareCapture и без "
                    "completion-пути."
                ),
                hint=(
                    "Добавьте WarfareCapture или завершение через "
                    "CompleteTask/return_to_giver_stage/extra_condlists."
                ),
                owner="quest",
            )

    def _check_task_transfer(self, quest: Quest) -> None:
        """``XRAY-TASK-005``: переход этапа только по ``HasItem``.

        В X-Ray статус этапа надёжнее продвигать по инфопоршню: предмет
        может быть потерян или переложен, а ``*_status`` вызывается по
        таймеру. Предупреждение не блокирует сборку.
        """
        stages = quest.stages or {}
        if not stages:
            return
        last_stage = max(stages)
        for stage_id in sorted(stages):
            if stage_id >= last_stage:
                continue
            rules = (quest.transfer_conditions or {}).get(stage_id) or {}
            conditions = [
                condition
                for values in rules.values()
                for condition in (values or [])
            ]
            has_item = any(isinstance(c, HasItem) for c in conditions)
            has_info = any(isinstance(c, HasInfo) for c in conditions)
            if has_item and not has_info:
                self.report.add(
                    "XRAY-TASK-005",
                    Severity.WARNING,
                    f"{quest.id}.stage_{stage_id}.transfer_conditions",
                    (
                        "Переход с нефинального этапа привязан только к "
                        "HasItem, без HasInfo."
                    ),
                    hint=(
                        "Добавьте HasInfo(info): в X-Ray переходы через "
                        "*_status надёжнее проверять по инфопоршню."
                    ),
                    owner="stage",
                )

    # ------------------------------------------------------------------
    # Проверки диалогов
    # ------------------------------------------------------------------

    def _check_dialog(self, dialog: Dialog) -> None:
        """Запускает проверки одного диалога."""
        dialog_id = self._dialog_id(dialog)
        role = self._role(dialog)
        linked_quest = self._linked_quest(dialog)

        self._check_meet(dialog, dialog_id)
        self._check_reward(dialog, dialog_id, role, linked_quest)
        self._check_dialog_gate(dialog, dialog_id, role, linked_quest)
        self._check_dialog_turnin_preconditions(dialog, dialog_id, role)
        self._check_dialog_level_info_gate(dialog, dialog_id, role)
        self._check_phrase_parity(dialog, dialog_id)

    def _check_custom_npc_dialogs(self, project: ModProject) -> None:
        """``XRAY-DLG-006..011``: контракт диалогов ``CustomNpc``.

        Проверяет явный безопасный ``start_dialog``, отсутствие его дубля в
        ``<actor_dialog>``, безусловный одноразовый скелет приветствия и
        наличие корневых условий у остальных тем ``actor_dialog``.
        """
        dialogs = {
            self._dialog_id(dialog): dialog
            for dialog in (getattr(project, "dialogs", None) or {}).values()
        }
        npcs = list((getattr(project, "npcs", None) or {}).values())
        for npc in npcs:
            if not isinstance(npc, CustomNpc):
                continue
            npc_id = str(getattr(npc, "id", "") or "").strip() or "<npc>"
            target = f"npc:{npc_id}"
            start_dialog = str(
                getattr(npc, "start_dialog", None) or ""
            ).strip()
            if not start_dialog or start_dialog in _UNSAFE_START_DIALOGS:
                self.report.add(
                    "XRAY-DLG-006",
                    Severity.WARNING,
                    target,
                    (
                        f"CustomNpc '{npc_id}' не задаёт явный безопасный "
                        f"start_dialog (пусто или '{start_dialog or 'hello_dialog'}')."
                    ),
                    hint=(
                        "Задайте CustomNpc.start_dialog="
                        "'<npc_id>_initial_greeting' с безусловным "
                        "одноразовым приветствием; не полагайтесь на hello_dialog."
                    ),
                    owner="npc",
                )
            elif start_dialog not in dialogs:
                self.report.add(
                    "XRAY-DLG-007",
                    Severity.ERROR,
                    target,
                    (
                        f"CustomNpc '{npc_id}': start_dialog '{start_dialog}' "
                        "не найден в project.dialogs."
                    ),
                    hint=(
                        "Добавьте Dialog с этим id в project.dialogs или "
                        "исправьте CustomNpc.start_dialog."
                    ),
                    owner="npc",
                    dialog_id=start_dialog,
                )
            else:
                dialog = dialogs[start_dialog]
                self._check_start_dialog_contract(
                    npc, dialog, start_dialog
                )

            profiles = {
                value
                for value in (
                    npc_id,
                    str(getattr(npc, "character_profile", None) or "").strip(),
                )
                if value
            }
            for dialog_id, dialog in dialogs.items():
                if dialog_id == start_dialog:
                    continue
                if dialog_id.endswith("_default_talk"):
                    continue
                linked_npc = str(
                    getattr(dialog, "npc_id", None) or ""
                ).strip()
                if linked_npc not in profiles:
                    continue
                if not list(getattr(dialog, "preconditions", None) or []):
                    self.report.add(
                        "XRAY-DLG-011",
                        Severity.WARNING,
                        dialog_id,
                        (
                            f"Тема actor_dialog '{dialog_id}' для CustomNpc "
                            f"'{npc_id}' не имеет корневых preconditions: "
                            "она всегда видна и смешивается с сюжетными темами."
                        ),
                        hint=(
                            "Добавьте корневой HasInfo/DontHasInfo нужной фазы "
                            "(для свободных тем — HasInfo('<quest>_done')); "
                            "default_talk уже безусловен по умолчанию."
                        ),
                        owner="dialog",
                        npc_id=npc_id,
                    )

    def _check_start_dialog_contract(
        self,
        npc: CustomNpc,
        dialog: Dialog,
        dialog_id: str,
    ) -> None:
        """Проверяет ``start_dialog`` кастомного NPC на контракт v3."""
        npc_id = str(getattr(npc, "id", "") or "").strip() or "<npc>"
        profiles = {
            value
            for value in (
                npc_id,
                str(getattr(npc, "character_profile", None) or "").strip(),
            )
            if value
        }
        linked_npc = str(getattr(dialog, "npc_id", None) or "").strip()
        if linked_npc and linked_npc in profiles:
            self.report.add(
                "XRAY-DLG-008",
                Severity.WARNING,
                dialog_id,
                (
                    f"start_dialog '{dialog_id}' кастомного NPC '{npc_id}' "
                    "одновременно попадает в <actor_dialog> (задан npc_id)."
                ),
                hint=(
                    "Для initial_greeting оставьте Dialog.npc_id=None и "
                    "включите id в Quest.dialog_ids связанного квеста."
                ),
                owner="dialog",
                npc_id=npc_id,
            )

        role = self._role(dialog)
        root_conditions = list(getattr(dialog, "preconditions", None) or [])
        bad_root = [
            condition
            for condition in root_conditions
            if not isinstance(condition, DontHasInfo)
        ]
        if (
            role.startswith("take")
            or role in ("turnin", "turn_in")
            or bad_root
            or len(root_conditions) > 1
        ):
            self.report.add(
                "XRAY-DLG-009",
                Severity.WARNING,
                dialog_id,
                (
                    f"start_dialog '{dialog_id}' содержит сюжетные/лишние "
                    "preconditions или имеет роль take/turnin: разговор может "
                    "скрыться до условий."
                ),
                hint=(
                    "В корне start_dialog допустим только один одноразовый "
                    "DontHasInfo(<npc>_greeted); take/turnin и условия фаз "
                    "вынесите в отдельные темы actor_dialog."
                ),
                owner="dialog",
                npc_id=npc_id,
            )

        phrase_conditions = [
            phrase_id
            for phrase_id, phrase in sorted(
                (getattr(dialog, "phrases", None) or {}).items()
            )
            for condition in (getattr(phrase, "preconditions", None) or [])
            if condition is not None
        ]
        if phrase_conditions:
            self.report.add(
                "XRAY-DLG-009",
                Severity.WARNING,
                dialog_id,
                (
                    f"start_dialog '{dialog_id}' содержит Phrase.preconditions "
                    f"в репликах {sorted(set(phrase_conditions))}: условия "
                    "внутри приветствия могут скрыть разговор."
                ),
                hint=(
                    "У всех реплик initial_greeting Phrase.preconditions "
                    "должны быть пустыми; условия ставьте на корневые "
                    "preconditions тем actor_dialog."
                ),
                owner="dialog",
                npc_id=npc_id,
            )

        quest_actions: list[tuple[int, str]] = []
        for phrase_id, phrase in sorted(
            (getattr(dialog, "phrases", None) or {}).items()
        ):
            for action in getattr(phrase, "actions", None) or []:
                if isinstance(action, (GiveTask, CompleteTask)):
                    quest_actions.append((phrase_id, type(action).__name__))
        if quest_actions:
            self.report.add(
                "XRAY-DLG-009",
                Severity.WARNING,
                dialog_id,
                (
                    f"start_dialog '{dialog_id}' выдаёт/завершает квест "
                    f"({quest_actions}): взятие и сдача должны быть в "
                    "role=take/turnin диалогах."
                ),
                hint=(
                    "Уберите GiveTask/CompleteTask из initial_greeting; "
                    "используйте отдельные take/turnin темы с info-гейтами."
                ),
                owner="dialog",
                npc_id=npc_id,
            )

        if not root_conditions:
            self.report.add(
                "XRAY-DLG-010",
                Severity.WARNING,
                dialog_id,
                (
                    f"start_dialog '{dialog_id}' безусловен и будет "
                    "показываться при каждом разговоре."
                ),
                hint=(
                    "Сделайте приветствие одноразовым: корневой "
                    "DontHasInfo('<npc>_greeted') и GiveInfo('<npc>_greeted') "
                    "на реплике Игрока."
                ),
                owner="dialog",
                npc_id=npc_id,
            )
        elif (
            len(root_conditions) == 1
            and isinstance(root_conditions[0], DontHasInfo)
        ):
            gate_info = str(root_conditions[0].info or "").strip()
            has_give = any(
                isinstance(action, GiveInfo)
                and str(action.info or "").strip() == gate_info
                for phrase in (getattr(dialog, "phrases", None) or {}).values()
                for action in (getattr(phrase, "actions", None) or [])
            )
            if gate_info and not has_give:
                self.report.add(
                    "XRAY-DLG-010",
                    Severity.WARNING,
                    dialog_id,
                    (
                        f"Корневой DontHasInfo('{gate_info}') в start_dialog "
                        f"'{dialog_id}' не закрывается GiveInfo('{gate_info}') "
                        "в этом диалоге."
                    ),
                    hint=(
                        "Выдайте GiveInfo('<npc>_greeted') на реплике Игрока, "
                        "иначе приветствие повторится или заблокирует вход."
                    ),
                    owner="dialog",
                    npc_id=npc_id,
                )

    def _check_bridge_rewards(self, project: ModProject) -> None:
        """``XRAY-REWARD-004``: награда квеста при внешнем completion."""
        for quest in (getattr(project, "quests", None) or {}).values():
            has_reward = bool(
                getattr(quest, "reward_money", None)
                or getattr(quest, "reward_item_alias", None)
            )
            if not has_reward:
                continue
            extra = list(getattr(quest, "extra_condlists", None) or [])
            completed_by_extra = any(
                str(getattr(entry, "result", "") or "").strip().lower()
                == "complete"
                for entry in extra
            )
            if not completed_by_extra:
                continue
            self.report.add(
                "XRAY-REWARD-004",
                Severity.WARNING,
                f"quest:{quest.id}",
                (
                    f"Квест '{quest.id}' имеет Quest.reward_* и завершается "
                    "через extra_condlists: награда выдастся при срабатывании "
                    "внешнего условия, а не на реплике сдачи."
                ),
                hint=(
                    "Если награда нужна в конкретный момент, перенесите её в "
                    "GiveMoney/GiveItem на последнюю реплику сдачи и очистите "
                    "Quest.reward_money/reward_item_alias."
                ),
                owner="quest",
            )

    def _check_dialog_level_info_gate(
        self, dialog: Dialog, dialog_id: str, role: str
    ) -> None:
        """``XRAY-DIALOG-002``: info-гейт сдачи обязан быть на ``<dialog>``.

        X-Ray строит пункт меню разговора по условиям уровня ``<dialog>``
        (``<has_info>``/``<dont_has_info>``/``<precondition>``). Условия на
        ``<phrase>`` фильтруют только реплики уже открытого диалога, поэтому
        сдача без info-гейта на уровне диалога остаётся видимой до взятия
        квеста или после выдачи закрывающего инфопоршня.

        Args:
            dialog (Dialog): Модель диалога.
            dialog_id (str): Идентификатор диалога для отчёта.
            role (str): Нормализованная роль диалога.
        """
        is_turnin = role in ("turnin", "turn_in") or any(
            isinstance(action, CompleteTask)
            for phrase in (getattr(dialog, "phrases", None) or {}).values()
            for action in (getattr(phrase, "actions", None) or [])
        )
        if not is_turnin:
            return
        root_conditions = list(getattr(dialog, "preconditions", None) or [])
        if any(
            isinstance(condition, (HasInfo, DontHasInfo))
            for condition in root_conditions
        ):
            return
        self.report.add(
            "XRAY-DIALOG-002",
            Severity.WARNING,
            dialog_id,
            (
                "Диалог сдачи не имеет info-гейта на уровне <dialog> "
                "(HasInfo/DontHasInfo)."
            ),
            hint=(
                "Добавьте HasInfo(taken_info) и DontHasInfo(ready/closed_info) "
                "в Dialog.preconditions; HasItem оставьте на Phrase.preconditions."
            ),
            owner="dialog",
        )

    def _check_set_target_order(self, quest: Quest) -> None:
        """``XRAY-SQUAD-002``: SetTarget не должен идти раньше SpawnSquad.

        Args:
            quest (Quest): Модель проверяемого квеста.
        """
        for owner, actions in self._quest_action_lists(quest):
            spawned: set[str] = set()
            for index, action in enumerate(actions):
                if isinstance(action, SpawnSquad):
                    spawned.add(str(action.squad_alias))
                    continue
                if not isinstance(action, SetTarget):
                    continue
                alias = str(action.squad_alias)
                if alias in spawned:
                    continue
                # SetTarget на отряд, который спавнится позже в этом же
                # списке, гарантированно не найдёт отряд.
                if any(
                    isinstance(later, SpawnSquad)
                    and str(later.squad_alias) == alias
                    for later in actions[index + 1 :]
                ):
                    self.report.add(
                        "XRAY-SQUAD-002",
                        Severity.WARNING,
                        f"{owner}.set_target[{index}]",
                        (
                            f"SetTarget для '{alias}' стоит раньше "
                            "SpawnSquad в одном списке действий."
                        ),
                        hint=(
                            "Сначала выполните SpawnSquad, затем "
                            "SetTarget для того же отряда."
                        ),
                        owner="squad",
                        squad=alias,
                    )

    def _check_meet(
        self, dialog: Dialog, dialog_id: str
    ) -> None:
        """``XRAY-MEET-001``: уникальный ``meet``-NPC и ``actor_dialog``."""
        npc_id = str(getattr(dialog, "npc_id", None) or "").strip()
        if not npc_id:
            return
        # Диалог кастомного NPC привязан через файлы мода, а не через
        # ванильный meet/actor_dialog.
        if npc_id in self._custom_npc_aliases:
            return
        if not self._is_unique_meet_npc(npc_id):
            return
        self.report.add(
            "XRAY-MEET-001",
            Severity.WARNING,
            dialog_id,
            (
                f"Диалог привязан к уникальному meet-NPC '{npc_id}': "
                "actor_dialog может не появиться в игре."
            ),
            hint=(
                "Проверьте стартовый диалог на чистом сохранении; при "
                "необходимости патчите meet или используйте неуникального NPC."
            ),
            owner="dialog",
            npc=npc_id,
        )

    def _check_reward(
        self,
        dialog: Dialog,
        dialog_id: str,
        role: str,
        linked_quest: Quest | None,
    ) -> None:
        """``XRAY-REWARD-002/003``: награда и неверные реплики."""
        reward_money = (
            getattr(linked_quest, "reward_money", None)
            if linked_quest is not None
            else None
        )
        reward_item = (
            getattr(linked_quest, "reward_item_alias", None)
            if linked_quest is not None
            else None
        )
        empty_rewards = not reward_money and not reward_item

        for phrase_id, phrase in sorted(
            (getattr(dialog, "phrases", None) or {}).items()
        ):
            actions = list(getattr(phrase, "actions", None) or [])
            has_complete = any(
                isinstance(action, CompleteTask) for action in actions
            )
            has_give_task = any(
                isinstance(action, GiveTask) for action in actions
            )
            inline_reward = any(
                isinstance(action, (GiveMoney, GiveItem))
                for action in actions
            )

            if role.startswith("take") and has_complete:
                self.report.add(
                    "XRAY-REWARD-003",
                    Severity.ERROR,
                    f"{dialog_id}.phrase_{phrase_id}",
                    "CompleteTask находится в take-диалоге.",
                    hint="Завершайте квест только в turnin-диалоге.",
                    owner="dialog",
                )
            if role.startswith("turnin") and has_give_task:
                self.report.add(
                    "XRAY-REWARD-003",
                    Severity.ERROR,
                    f"{dialog_id}.phrase_{phrase_id}",
                    "GiveTask находится в turnin-диалоге.",
                    hint="Выдавайте задачу в take-диалоге, а не при сдаче.",
                    owner="dialog",
                )
            if has_complete and inline_reward and empty_rewards:
                self.report.add(
                    "XRAY-REWARD-002",
                    Severity.WARNING,
                    f"{dialog_id}.phrase_{phrase_id}",
                    (
                        "GiveMoney/GiveItem стоят рядом с CompleteTask, а "
                        "Quest.reward_money/reward_item_alias пусты."
                    ),
                    hint=(
                        "Перенесите награду в Quest.reward_* или "
                        "Quest.on_complete_actions."
                    ),
                    owner="dialog",
                )

    def _check_dialog_gate(
        self,
        dialog: Dialog,
        dialog_id: str,
        role: str,
        linked_quest: Quest | None,
    ) -> None:
        """``XRAY-DIALOG-001``: turnin без гейта готовности."""
        if not role.startswith("turnin"):
            return

        def is_readiness_gate(condition: Any) -> bool:
            """Проверяет HasInfo/HasItem/HasMoney/TaskStage-условие."""
            if isinstance(condition, (HasInfo, HasItem, HasMoney)):
                return True
            return type(condition).__name__ in {
                "TaskStage",
                "TaskActive",
            } or str(getattr(condition, "type", "")) in {
                "task_stage",
                "task_active",
            }

        dialog_conditions = list(
            getattr(dialog, "preconditions", None) or []
        )
        phrase_conditions = [
            condition
            for phrase in (getattr(dialog, "phrases", None) or {}).values()
            for condition in (getattr(phrase, "preconditions", None) or [])
        ]
        has_readiness_gate = any(
            is_readiness_gate(condition)
            for condition in (*dialog_conditions, *phrase_conditions)
        )
        has_stage_gate = (
            linked_quest is not None
            and getattr(linked_quest, "return_to_giver_stage", None) is not None
        )
        if has_readiness_gate or has_stage_gate:
            return
        self.report.add(
            "XRAY-DIALOG-001",
            Severity.WARNING,
            dialog_id,
            "Turnin-диалог не имеет гейта готовности.",
            hint=(
                "Добавьте HasInfo/HasItem/HasMoney/TaskStage-условие в "
                "Dialog.preconditions или стартовые фразы, либо задайте "
                "Quest.return_to_giver_stage."
            ),
            owner="dialog",
        )

    def _check_dialog_turnin_preconditions(
        self, dialog: Dialog, dialog_id: str, role: str
    ) -> None:
        """``XRAY-DLG-005``: item/info-гейт на корне диалога сдачи.

        ``Dialog.preconditions`` с ``HasItem``/``HasInfo``/``HasMoney`` (без
        ``TaskStage``) заставляют генератор повесить ``_can_take`` на корень
        диалога. При активном квесте такой диалог блокируется, и
        ``_can_turn_in`` не получает управления.
        """
        is_turnin = role in ("turnin", "turn_in")
        if not is_turnin:
            is_turnin = any(
                isinstance(action, CompleteTask)
                for phrase in (getattr(dialog, "phrases", None) or {}).values()
                for action in (getattr(phrase, "actions", None) or [])
            )
        if not is_turnin:
            return
        root_conditions = list(getattr(dialog, "preconditions", None) or [])
        if not root_conditions:
            return
        has_task_gate = any(
            type(condition).__name__ in {"TaskStage", "TaskActive"}
            or str(getattr(condition, "type", "")) in {
                "task_stage",
                "task_active",
            }
            for condition in root_conditions
        )
        if has_task_gate:
            return
        # HasInfo/DontHasInfo рендерятся нативными тегами и не включают
        # _can_take; опасны только не-info условия (HasItem/HasMoney/SmartOwner),
        # которые заставляют генератор выбрать общий _can_take.
        non_info_conditions = [
            condition
            for condition in root_conditions
            if not isinstance(condition, (HasInfo, DontHasInfo))
        ]
        if not non_info_conditions:
            return
        self.report.add(
            "XRAY-DLG-005",
            Severity.WARNING,
            dialog_id,
            (
                "Dialog.preconditions содержит HasItem/HasMoney/SmartOwner "
                "без TaskStage: компилятор повесит _can_take на корень "
                "диалога и заблокирует сдачу при активном квесте."
            ),
            hint=(
                "Перенесите предметное условие на реплику "
                "(DialogPhrase.preconditions), а на Dialog.preconditions "
                "оставьте только HasInfo/DontHasInfo."
            ),
            owner="dialog",
        )

    def _check_phrase_parity(self, dialog: Dialog, dialog_id: str) -> None:
        """``XRAY-LOC-002``: чётные ID — Игрок, нечётные — NPC."""
        for phrase_id, phrase in sorted(
            (getattr(dialog, "phrases", None) or {}).items()
        ):
            for next_id in getattr(phrase, "next_phrases", None) or []:
                if (int(phrase_id) % 2) == (int(next_id) % 2):
                    self.report.add(
                        "XRAY-LOC-002",
                        Severity.WARNING,
                        f"{dialog_id}.phrase_{phrase_id}.next_{next_id}",
                        (
                            f"Нарушена чётность говорящих: фраза {phrase_id} "
                            f"ведёт на фразу {next_id} с тем же говорящим."
                        ),
                        hint=(
                            "Чётные ID — реплики Игрока, нечётные — NPC; "
                            "соседние реплики должны чередоваться."
                        ),
                        owner="dialog",
                    )

    # ------------------------------------------------------------------
    # Имена и локализация
    # ------------------------------------------------------------------

    def _check_names(self, project: ModProject) -> None:
        """``XRAY-NAME-001``: дубли story_id и коллизии ID между типами."""
        story_owners: dict[str, list[str]] = {}
        for squad in project.squads.values():
            story_id = str(getattr(squad, "story_id", None) or "").strip()
            if story_id:
                story_owners.setdefault(story_id, []).append(str(squad.id))
        for story_id, owners in story_owners.items():
            if len(owners) > 1:
                self.report.add(
                    "XRAY-NAME-001",
                    Severity.ERROR,
                    f"squad.{story_id}",
                    (
                        f"Дублирующийся CustomSquad.story_id '{story_id}' "
                        f"у отрядов: {', '.join(sorted(owners))}."
                    ),
                    hint="story_id обязан быть уникальным в проекте.",
                    owner="squad",
                )

        namespaces: dict[str, set[str]] = {}

        def register(value: Any, kind: str) -> None:
            text = str(value or "").strip()
            if text:
                namespaces.setdefault(text, set()).add(kind)

        for quest in project.quests.values():
            register(quest.id, "quest")
            for info in self._quest_infos(quest):
                register(info, "info")
        for dialog in project.dialogs.values():
            register(self._dialog_id(dialog), "dialog")
            for info in self._dialog_infos(dialog):
                register(info, "info")
        for squad in project.squads.values():
            register(squad.id, "squad")
            register(getattr(squad, "story_id", None), "squad")
            for info in getattr(squad, "death_infos", None) or []:
                register(info, "info")

        for value, kinds in namespaces.items():
            if len(kinds) > 1:
                self.report.add(
                    "XRAY-NAME-001",
                    Severity.ERROR,
                    f"name.{value}",
                    (
                        f"ID '{value}' используется в разных пространствах "
                        f"имён: {', '.join(sorted(kinds))}."
                    ),
                    hint="Переименуйте один из объектов, чтобы ID был уникален.",
                    owner="project",
                )

        dialog_ids = [self._dialog_id(dialog) for dialog in project.dialogs.values()]
        duplicates = {
            dialog_id
            for dialog_id in dialog_ids
            if dialog_ids.count(dialog_id) > 1
        }
        for dialog_id in duplicates:
            self.report.add(
                "XRAY-NAME-001",
                Severity.ERROR,
                f"dialog.{dialog_id}",
                f"Несколько диалогов используют один ID '{dialog_id}'.",
                hint="ID диалога должен быть уникальным.",
                owner="dialog",
            )

    @staticmethod
    def _quest_infos(quest: Quest) -> Iterator[str]:
        """Итерирует все информационные поршни, объявленные квестом."""
        for field in (
            "taken_info",
            "complete_info",
            "available_info",
            "done_info",
        ):
            value = getattr(quest, field, None)
            if value:
                yield str(value)
        for info in getattr(quest, "cleanup_infos", None) or []:
            yield str(info)
        for actions in (
            getattr(quest, "on_init_actions", None) or [],
            getattr(quest, "on_complete_actions", None) or [],
            getattr(quest, "on_fail_actions", None) or [],
        ):
            for action in actions:
                if isinstance(action, (GiveInfo, RemoveInfo)):
                    yield str(action.info)

    @staticmethod
    def _dialog_infos(dialog: Dialog) -> Iterator[str]:
        """Итерирует информационные поршни, упомянутые в диалоге."""
        for phrase in (getattr(dialog, "phrases", None) or {}).values():
            for action in getattr(phrase, "actions", None) or []:
                if isinstance(action, (GiveInfo, RemoveInfo)):
                    yield str(action.info)

    def _check_localization(self, project: ModProject) -> None:
        """``XRAY-LOC-001/003``: пустые тексты и слишком длинные заголовки."""
        for quest in project.quests.values():
            if not str(getattr(quest, "title_ru", "") or "").strip():
                self._add_empty_text(
                    f"{quest.id}.title_ru", "title_ru", "quest"
                )
            if not str(getattr(quest, "descr_ru", "") or "").strip():
                self._add_empty_text(
                    f"{quest.id}.descr_ru", "descr_ru", "quest"
                )
            title = str(getattr(quest, "title_ru", "") or "")
            if len(title) > 64:
                self.report.add(
                    "XRAY-LOC-003",
                    Severity.INFO,
                    f"{quest.id}.title_ru",
                    (
                        f"Заголовок квеста длиннее 64 символов "
                        f"({len(title)})."
                    ),
                    hint="Сократите заголовок, чтобы он поместился в КПК.",
                    owner="quest",
                )

            for stage_id, stage in sorted((quest.stages or {}).items()):
                owner_id = f"{quest.id}.stage_{stage_id}"
                if not str(getattr(stage, "title_ru", "") or "").strip():
                    self._add_empty_text(
                        f"{owner_id}.title_ru", "title_ru", "stage"
                    )
                if not str(getattr(stage, "descr_ru", "") or "").strip():
                    self._add_empty_text(
                        f"{owner_id}.descr_ru", "descr_ru", "stage"
                    )
                for variant_index, variant in enumerate(
                    getattr(stage, "descr_variants", None) or []
                ):
                    if not str(
                        getattr(variant, "text_ru", "") or ""
                    ).strip():
                        self._add_empty_text(
                            f"{owner_id}.descr_variant_{variant_index}",
                            "text_ru",
                            "stage",
                        )

        for dialog in project.dialogs.values():
            dialog_id = self._dialog_id(dialog)
            for phrase_id, phrase in sorted(
                (getattr(dialog, "phrases", None) or {}).items()
            ):
                if not str(getattr(phrase, "text_ru", "") or "").strip():
                    self._add_empty_text(
                        f"{dialog_id}.phrase_{phrase_id}.text_ru",
                        "text_ru",
                        "dialog",
                    )

        self._check_fully_empty_texts(project)

    def _check_fully_empty_texts(self, project: ModProject) -> None:
        """``XRAY-TEXT-001``: оба языка пусты — недопустимый ``<text>``.

        Правило проверяет только случай, когда пусты и ``rus``, и ``eng``.
        Частично пустой перевод остаётся зоной ``XRAY-LOC-*`` и
        обрабатывается fallback-генератором.
        """

        def check(
            target_id: str,
            field_ru: str,
            field_en: str,
            source: Any,
            owner: str,
        ) -> None:
            ru = str(getattr(source, field_ru, "") or "")
            en = str(getattr(source, field_en, "") or "")
            if ru.strip() or en.strip():
                return
            self.report.add(
                "XRAY-TEXT-001",
                Severity.ERROR,
                target_id,
                (
                    f"Оба языка пусты ({field_ru}/{field_en}): в игре "
                    "будет пустая строка <text></text>."
                ),
                hint="Заполните хотя бы один язык: fallback подставит его во второй.",
                owner=owner,
                field=field_ru,
            )

        for quest in project.quests.values():
            check(f"{quest.id}.title", "title_ru", "title_en", quest, "quest")
            check(f"{quest.id}.descr", "descr_ru", "descr_en", quest, "quest")
            for stage_id, stage in sorted((quest.stages or {}).items()):
                owner_id = f"{quest.id}.stage_{stage_id}"
                check(f"{owner_id}.title", "title_ru", "title_en", stage, "stage")
                check(f"{owner_id}.descr", "descr_ru", "descr_en", stage, "stage")
                for index, variant in enumerate(
                    getattr(stage, "descr_variants", None) or []
                ):
                    check(
                        f"{owner_id}.descr_variant_{index}",
                        "text_ru",
                        "text_en",
                        variant,
                        "stage",
                    )

        for dialog in project.dialogs.values():
            dialog_id = self._dialog_id(dialog)
            for phrase_id, phrase in sorted(
                (getattr(dialog, "phrases", None) or {}).items()
            ):
                check(
                    f"{dialog_id}.phrase_{phrase_id}.text",
                    "text_ru",
                    "text_en",
                    phrase,
                    "dialog",
                )

    def _add_empty_text(
        self, target_id: str, field: str, owner: str
    ) -> None:
        """Добавляет ``XRAY-LOC-001`` для пустого русского текста."""
        self.report.add(
            "XRAY-LOC-001",
            Severity.WARNING,
            target_id,
            f"Пустой текст локализации: {field}.",
            hint="Заполните русский текст, иначе в игре будет пустая строка.",
            owner=owner,
            field=field,
        )

    # ------------------------------------------------------------------
    # Data-driven уникальные meet-NPC
    # ------------------------------------------------------------------

    def _lookup_npc(self, npc_id: str) -> dict[str, Any] | None:
        """Ищет строку NPC в БД по id или алиасу."""
        if self.db is None or not npc_id:
            return None

        finder = getattr(self.db, "find_npc_by_alias", None)
        if callable(finder):
            try:
                row = finder(npc_id)
            except Exception:  # noqa: BLE001 - БД не должна ронять линтер
                row = None
            if isinstance(row, dict) and row:
                return row

        search = getattr(self.db, "search_assets", None)
        if callable(search):
            try:
                rows = search(npc_id, "npc")
            except Exception:  # noqa: BLE001
                rows = []
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                if str(row.get("id") or "") == npc_id or str(
                    row.get("alias") or ""
                ) == npc_id:
                    return row

        conn = getattr(self.db, "conn", None)
        if conn is not None:
            try:
                cursor = conn.execute(
                    "SELECT * FROM npcs WHERE id = ? LIMIT 1", (npc_id,)
                )
                row = cursor.fetchone()
            except Exception:  # noqa: BLE001
                row = None
            if row is not None:
                return dict(row) if not isinstance(row, dict) else row
        return None

    def _is_unique_meet_npc(self, npc_id: str) -> bool:
        """True, если NPC — уникальный торговец/лидер/механик из БД."""
        row = self._lookup_npc(npc_id)
        if not row:
            return False
        role = str(row.get("role") or "").strip().lower()
        if role in _UNIQUE_MEET_ROLES:
            return True
        marker = f"{npc_id} {row.get('name_ru') or ''}".lower()
        return any(token in marker for token in _UNIQUE_MEET_MARKERS)


# ---------------------------------------------------------------------------
# Валидатор сгенерированных артефактов
# ---------------------------------------------------------------------------

_CUSTOM_DOC_REFERENCE = "docs/API_v3.md §4.5 CustomNpc Dialog Contract"
_VANILLA_DOC_REFERENCE = "docs/API_v3.md §4.5 Vanilla NPC Inheritance"
_VANILLA_FIX_EXAMPLE = "examples/build_golden_test.py (строка 66)"
_CUSTOM_FIX_EXAMPLE = (
    "# ПРАВИЛЬНО: явный безусловный start_dialog "
    "(пример из examples/test_sdk_v3.py)\n"
    "NPC_FANAT = CustomNpc(\n"
    '    id="story_mod_for_guide_custom_fanat_liaison",\n'
    '    faction="stalker",\n'
    '    template_npc_id="esc_2_12_stalker_fanat",\n'
    '    spawn_smart="esc_smart_terrain_2_12",\n'
    '    spawn_point="fanat_liaison_spawn_point",\n'
    '    story_id="story_mod_for_guide_custom_fanat_liaison",\n'
    "    immortal=True,\n"
    '    name_ru="Связной Фанат",\n'
    '    name_en="Fanat Liaison",\n'
    "    start_dialog=FANAT_INITIAL_GREETING,  "
    "# 'fanat_initial_greeting' — ОБЯЗАТЕЛЕН для CustomNpc\n"
    ")\n\n"
    'FANAT_INITIAL_GREETING = "fanat_initial_greeting"\n'
    "fanat_initial_greeting = Dialog(\n"
    "    id=FANAT_INITIAL_GREETING,\n"
    "    npc_location=LOCATION,\n"
    "    task_id=Q_DOLG,\n"
    '    role="branch",\n'
    "    preconditions=[DontHasInfo(info=INFO_FANAT_GREETED)],\n"
    "    phrases={\n"
    '        0: Phrase(id=0, text_ru="Здравствуй. Что-то нужно?", '
    "next_phrases=[1]),\n"
    '        1: Phrase(id=1, text_ru="Привет, Фанат.", next_phrases=[2],\n'
    "                  actions=[GiveInfo(info=INFO_FANAT_GREETED)]),\n"
    '        2: Phrase(id=2, text_ru="Слушаю."),\n'
    "    },\n"
    ")\n\n"
    "# НЕПРАВИЛЬНО: отсутствие start_dialog, условный или take-диалог\n"
    "NPC_FANAT = CustomNpc(\n"
    '    id="story_mod_for_guide_custom_fanat_liaison",\n'
    '    template_npc_id="esc_2_12_stalker_fanat",\n'
    "    # start_dialog не задан → hello_dialog "
    "(НЕДОПУСТИМО для сюжетных NPC)\n"
    ")"
)


class GeneratedArtifactValidator(BaseValidator):
    """Проверяет соответствие сгенерированных XML-профилей модели проекта.

    Контракт ``CustomNpc`` (``ARTIFACT-CUSTOM-*``) требует явного
    безусловного ``start_dialog``, не являющегося ``hello_dialog`` и не
    имеющего роли ``take``/``turnin``. Для ванильных NPC
    (``ARTIFACT-VANILLA-*``) мод не имеет права переопределять
    ``<start_dialog>``: ванильный профиль должен сохранять исходное значение.
    """

    def __init__(
        self,
        db: GameDatabase | None = None,
        report: ValidationReport | None = None,
        *,
        vanilla_root: Path | str | None = None,
    ) -> None:
        """Сохраняет необязательные источники данных.

        Args:
            db (GameDatabase | None): Клиент БД (резерв для совместимости с
                остальными валидаторами).
            report (ValidationReport | None): Необязательный отчёт, куда
                дублируются найденные замечания.
            vanilla_root (Path | str | None): Корень ванильной игры для
                сверки исходных ``start_dialog``.
        """
        self.db = db
        self.report = report
        self.vanilla_root = (
            Path(vanilla_root) if vanilla_root is not None else None
        )
        self._vanilla_cache: dict[str, str] | None = None
        self._workspace_root = find_workspace_root()
        self._package_root = Path(__file__).resolve().parents[2]

    # ------------------------------------------------------------------
    # Публичная точка входа
    # ------------------------------------------------------------------

    def validate(
        self, mod_root: Path, project: ModProject
    ) -> list[ValidationIssue]:
        """Проверяет ``character_desc_*.xml`` в каталоге сборки.

        Args:
            mod_root (Path): Каталог ``output/<slug>`` либо непосредственно
                ``gamedata``.
            project (ModProject): Модель проекта.

        Returns:
            list[ValidationIssue]: Найденные замечания
            ``ARTIFACT-CUSTOM-*`` / ``ARTIFACT-VANILLA-*``.
        """
        root = Path(mod_root)
        issues: list[ValidationIssue] = []
        characters = self._read_character_descriptions(root)
        dialogs_xml = self._read_dialogs_xml(root)

        custom_npcs = [
            npc
            for npc in (getattr(project, "npcs", None) or {}).values()
            if isinstance(npc, CustomNpc)
        ]
        for npc in custom_npcs:
            issues.extend(
                self._validate_custom_npc(npc, project, characters, dialogs_xml)
            )

        issues.extend(
            self._validate_vanilla_npcs(project, characters, custom_npcs)
        )
        if self.report is not None:
            self.report.extend(issues)
        return issues

    # ------------------------------------------------------------------
    # Чтение сгенерированных артефактов
    # ------------------------------------------------------------------

    @staticmethod
    def _gamedata_root(root: Path) -> Path:
        """Возвращает каталог ``gamedata`` для переданного ``mod_root``."""
        if (root / "gamedata").is_dir():
            return root / "gamedata"
        return root

    def _artifact_files(self, root: Path, pattern: str) -> list[Path]:
        """Ищет файлы в ``configs/gameplay`` с поддержкой обоих уровней."""
        gameplay = self._gamedata_root(root) / "configs" / "gameplay"
        if gameplay.is_dir():
            return sorted(gameplay.glob(pattern))
        if root.is_dir():
            return sorted(root.rglob(pattern))
        return []

    @staticmethod
    def _parse_cp1251_xml(path: Path) -> ET.Element | None:
        """Читает XML в windows-1251, возвращая ``None`` при ошибке."""
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        try:
            text = raw.decode("windows-1251")
            return ET.fromstring(text)
        except (UnicodeError, ET.ParseError):
            return None

    def _read_character_descriptions(
        self, root: Path
    ) -> dict[str, tuple[ET.Element, Path]]:
        """Собирает карту ``specific_character id -> (element, file)``."""
        result: dict[str, tuple[ET.Element, Path]] = {}
        for path in self._artifact_files(root, "character_desc_*.xml"):
            xml_root = self._parse_cp1251_xml(path)
            if xml_root is None:
                continue
            for character in xml_root.iter("specific_character"):
                character_id = str(character.get("id") or "").strip()
                if character_id and character_id not in result:
                    result[character_id] = (character, path)
        return result

    def _read_dialogs_xml(self, root: Path) -> dict[str, ET.Element]:
        """Собирает карту ``dialog id -> element`` из ``dialogs_*.xml``."""
        result: dict[str, ET.Element] = {}
        for path in self._artifact_files(root, "dialogs_*.xml"):
            xml_root = self._parse_cp1251_xml(path)
            if xml_root is None:
                continue
            for dialog in xml_root.iter("dialog"):
                dialog_id = str(dialog.get("id") or "").strip()
                if dialog_id and dialog_id not in result:
                    result[dialog_id] = dialog
        return result

    # ------------------------------------------------------------------
    # Диагностика: файл/строка модели, путь, fix_example
    # ------------------------------------------------------------------

    def _display_path(self, raw_path: str) -> str:
        """Преобразует абсолютный путь к файлу модели в относительный."""
        absolute = Path(raw_path).resolve()
        candidates = [
            self._workspace_root,
            Path.cwd().resolve(),
            self._package_root,
        ]
        for base in candidates:
            try:
                return absolute.relative_to(base.resolve()).as_posix()
            except ValueError:
                continue
        return absolute.as_posix()

    def _model_location(self, model: object) -> tuple[str, int]:
        """Возвращает ``(file_path, line_number)`` места создания модели."""
        raw_file = getattr(model, "_definition_file", None)
        raw_line = getattr(model, "_definition_line", None)
        if raw_file:
            return (
                self._display_path(str(raw_file)),
                int(raw_line or 0),
            )
        # Резерв: для классов/моделей без приватной метки используем
        # inspect.getsourcelines, чтобы line_number всегда был осмысленным.
        target = model if inspect.isclass(model) or inspect.isfunction(
            model
        ) else type(model)
        try:
            _, start_line = inspect.getsourcelines(target)
        except (OSError, TypeError):
            return "", 0
        module = inspect.getmodule(target)
        module_file = getattr(module, "__file__", "") if module else ""
        return (self._display_path(str(module_file)) if module_file else "", start_line)

    @staticmethod
    def _start_dialog_of(character: ET.Element) -> str:
        """Возвращает текст ``<start_dialog>`` профиля или пустую строку."""
        return str(character.findtext("start_dialog") or "").strip()

    @staticmethod
    def _find_project_dialog(
        project: ModProject, dialog_id: str
    ) -> Dialog | None:
        """Ищет диалог проекта по каноническому ID."""
        for key, dialog in (getattr(project, "dialogs", None) or {}).items():
            canonical = str(
                getattr(dialog, "dialog_id", None)
                or getattr(dialog, "id", None)
                or key
            ).strip()
            if canonical == dialog_id:
                return dialog
        return None

    @staticmethod
    def _dialog_role(dialog: Dialog) -> str:
        """Возвращает нормализованную роль диалога."""
        role = str(getattr(dialog, "role", None) or "").strip().lower()
        if role:
            return role
        dialog_id = str(
            getattr(dialog, "dialog_id", None)
            or getattr(dialog, "id", None)
            or ""
        ).lower()
        if "turnin" in dialog_id or "turn_in" in dialog_id:
            return "turnin"
        if "take" in dialog_id:
            return "take"
        return ""

    @staticmethod
    def _has_disallowed_preconditions(dialog: Dialog) -> bool:
        """True, если корень приветствия содержит запрещённые условия.

        Единственное допустимое корневое условие ``start_dialog`` —
        одноразовый гейт ``DontHasInfo(<npc>_greeted)``. Любые другие
        условия или условия на репликах нарушают контракт.
        """
        root_conditions = list(getattr(dialog, "preconditions", None) or [])
        allowed_one_shot = (
            len(root_conditions) == 1
            and isinstance(root_conditions[0], DontHasInfo)
        )
        if root_conditions and not allowed_one_shot:
            return True
        for phrase in (
            getattr(dialog, "phrases", None) or {}
        ).values():
            if list(getattr(phrase, "preconditions", None) or []):
                return True
        return False

    @staticmethod
    def _xml_start_dialog_violation(
        dialog_element: ET.Element | None,
    ) -> str:
        """Проверяет корневые условия сгенерированного ``<dialog>``."""
        if dialog_element is None:
            return ""
        dont_has_info = 0
        for child in list(dialog_element):
            tag = str(child.tag or "")
            if tag == "dont_has_info":
                dont_has_info += 1
            elif tag in {
                "precondition",
                "has_info",
                "has_item",
                "has_money",
                "smart_owner",
            }:
                return f"preconditions:XML <{tag}>"
        if dont_has_info > 1:
            return "preconditions:несколько <dont_has_info>"
        phrase_list = dialog_element.find("phrase_list")
        if phrase_list is not None:
            for phrase in phrase_list.findall("phrase"):
                for tag in (
                    "precondition",
                    "has_info",
                    "dont_has_info",
                ):
                    if phrase.find(tag) is not None:
                        return f"preconditions:XML phrase <{tag}>"
        return ""

    # ------------------------------------------------------------------
    # CustomNpc: ARTIFACT-CUSTOM-001..003
    # ------------------------------------------------------------------

    def _custom_issue(
        self,
        code: str,
        npc: CustomNpc,
        message: str,
        *,
        hint: str,
        details: dict[str, Any],
    ) -> ValidationIssue:
        """Создаёт ``ValidationIssue`` контракта CustomNpc."""
        file_path, line_number = self._model_location(npc)
        details = {
            **details,
            "file_path": file_path,
            "line_number": line_number,
            "doc_reference": _CUSTOM_DOC_REFERENCE,
            "fix_example": _CUSTOM_FIX_EXAMPLE,
        }
        return ValidationIssue(
            code=code,
            severity=Severity.ERROR,
            target_id=f"npc:{npc.id}",
            message=message,
            hint=hint,
            owner="npc",
            details=details,
            file_path=file_path,
            line_number=line_number,
            doc_reference=_CUSTOM_DOC_REFERENCE,
            fix_example=_CUSTOM_FIX_EXAMPLE,
        )

    def _validate_custom_npc(
        self,
        npc: CustomNpc,
        project: ModProject,
        characters: dict[str, tuple[ET.Element, Path]],
        dialogs_xml: dict[str, ET.Element],
    ) -> list[ValidationIssue]:
        """Проверяет сгенерированный профиль одного ``CustomNpc``."""
        issues: list[ValidationIssue] = []
        npc_id = str(getattr(npc, "id", "") or "").strip()
        profiles = [
            value
            for value in (
                npc_id,
                str(getattr(npc, "character_profile", "") or "").strip(),
            )
            if value
        ]
        entry = next(
            (characters[name] for name in profiles if name in characters),
            None,
        )
        actual_start = (
            self._start_dialog_of(entry[0]) if entry is not None else ""
        )
        expected_start = str(getattr(npc, "start_dialog", None) or "").strip()
        profile_path = (
            str(entry[1]) if entry is not None else ""
        )

        if not actual_start or actual_start.lower() in _UNSAFE_START_DIALOGS:
            issues.append(
                self._custom_issue(
                    "ARTIFACT-CUSTOM-002",
                    npc,
                    (
                        f"CustomNpc '{npc_id}': start_dialog в XML "
                        f"'{actual_start or '<отсутствует>'}' недопустим "
                        "(отсутствует или равен hello_dialog/dm_hello_dialog)."
                    ),
                    hint=(
                        "Задайте CustomNpc.start_dialog='<npc_id>_initial_"
                        "greeting' с явным безусловным диалогом."
                    ),
                    details={
                        "npc_id": npc_id,
                        "actual_start_dialog": actual_start,
                        "expected_start_dialog": expected_start,
                        "character_desc": profile_path,
                    },
                )
            )
        elif expected_start != actual_start:
            issues.append(
                self._custom_issue(
                    "ARTIFACT-CUSTOM-001",
                    npc,
                    (
                        f"start_dialog '{actual_start}' не соответствует "
                        f"модели CustomNpc '{npc_id}'"
                    ),
                    hint=(
                        f"Синхронизируйте CustomNpc.start_dialog "
                        f"('{expected_start or 'пусто'}') и сгенерированный "
                        f"<start_dialog> ('{actual_start}')."
                    ),
                    details={
                        "npc_id": npc_id,
                        "actual_start_dialog": actual_start,
                        "expected_start_dialog": expected_start,
                        "character_desc": profile_path,
                    },
                )
            )

        target_dialog_id = actual_start or expected_start
        if target_dialog_id and target_dialog_id.lower() not in _UNSAFE_START_DIALOGS:
            reasons: list[str] = []
            dialog = self._find_project_dialog(project, target_dialog_id)
            if dialog is not None:
                role = self._dialog_role(dialog)
                if role.startswith("take") or role in ("turnin", "turn_in"):
                    reasons.append(f"role='{role}'")
                if self._has_disallowed_preconditions(dialog):
                    reasons.append("preconditions")
            xml_reason = self._xml_start_dialog_violation(
                dialogs_xml.get(target_dialog_id)
            )
            if xml_reason:
                reasons.append(xml_reason)
            if reasons:
                issues.append(
                    self._custom_issue(
                        "ARTIFACT-CUSTOM-003",
                        npc,
                        (
                            f"start_dialog '{target_dialog_id}' CustomNpc "
                            f"'{npc_id}' запрещён: {', '.join(reasons)}."
                        ),
                        hint=(
                            "start_dialog обязан быть role='branch' и не "
                            "иметь сюжетных preconditions/role take/turnin; "
                            "допустим только одноразовый "
                            "DontHasInfo(<npc>_greeted)."
                        ),
                        details={
                            "npc_id": npc_id,
                            "start_dialog": target_dialog_id,
                            "violations": reasons,
                        },
                    )
                )
        return issues

    # ------------------------------------------------------------------
    # Ванильные NPC: ARTIFACT-VANILLA-001..002
    # ------------------------------------------------------------------

    def _vanilla_issue(
        self,
        code: str,
        npc_id: str,
        model: object,
        message: str,
        *,
        hint: str,
        details: dict[str, Any],
    ) -> ValidationIssue:
        """Создаёт стандартный ``ValidationIssue`` ванильного NPC."""
        file_path, line_number = self._model_location(model)
        details = {
            **details,
            "file_path": file_path,
            "line_number": line_number,
            "doc_reference": _VANILLA_DOC_REFERENCE,
            "fix_example": _VANILLA_FIX_EXAMPLE,
        }
        return ValidationIssue(
            code=code,
            severity=Severity.ERROR,
            target_id=f"npc:{npc_id}",
            message=message,
            hint=hint,
            owner="npc",
            details=details,
            file_path=file_path,
            line_number=line_number,
            doc_reference=_VANILLA_DOC_REFERENCE,
            fix_example=_VANILLA_FIX_EXAMPLE,
        )

    def _collect_vanilla_references(
        self, project: ModProject, custom_npcs: list[CustomNpc]
    ) -> dict[str, object]:
        """Собирает ``npc_id -> модель`` для ванильных NPC проекта."""
        custom_aliases: set[str] = set()
        for npc in custom_npcs:
            for value in (
                getattr(npc, "id", None),
                getattr(npc, "character_profile", None),
                getattr(npc, "story_id", None),
            ):
                cleaned = str(value or "").strip()
                if cleaned:
                    custom_aliases.add(cleaned)

        references: dict[str, object] = {}
        for quest in (getattr(project, "quests", None) or {}).values():
            for value in (
                getattr(quest, "npc_id", None),
                getattr(quest, "giver_npc_id", None),
                getattr(quest, "owner_profile_id", None),
            ):
                npc_id = str(value or "").strip()
                if npc_id and npc_id not in custom_aliases:
                    references.setdefault(npc_id, quest)
        for dialog in (getattr(project, "dialogs", None) or {}).values():
            for value in (
                getattr(dialog, "npc_id", None),
                getattr(dialog, "owner_profile_id", None),
            ):
                npc_id = str(value or "").strip()
                if npc_id and npc_id not in custom_aliases:
                    references.setdefault(npc_id, dialog)
        return references

    def _vanilla_roots(self) -> list[Path]:
        """Возвращает доступные корни ванильных ``configs``."""
        roots: list[Path] = []
        seen: set[str] = set()
        candidates: list[Path] = []
        if self.vanilla_root is not None:
            candidates.append(self.vanilla_root)
        candidates.extend(
            [
                Path.cwd() / "_unpacked",
                self._workspace_root / "_unpacked",
                get_default_vanilla_dir(),
            ]
        )
        for candidate in candidates:
            if candidate is None:
                continue
            path = Path(candidate)
            key = str(path.resolve()) if path.exists() else str(path)
            if key in seen or not path.is_dir():
                continue
            seen.add(key)
            roots.append(path)
        return roots

    def _vanilla_start_dialogs(self) -> dict[str, str]:
        """Читает ``specific_character id -> start_dialog`` ванильной игры."""
        if self._vanilla_cache is not None:
            return self._vanilla_cache
        cache: dict[str, str] = {}
        for root in self._vanilla_roots():
            gameplay = root / "configs" / "gameplay"
            if not gameplay.is_dir():
                gameplay = root / "gameplay"
            if not gameplay.is_dir():
                continue
            for path in sorted(gameplay.glob("character_desc_*.xml")):
                xml_root = self._parse_cp1251_xml(path)
                if xml_root is None:
                    continue
                for character in xml_root.iter("specific_character"):
                    npc_id = str(character.get("id") or "").strip()
                    if npc_id and npc_id not in cache:
                        cache[npc_id] = self._start_dialog_of(character)
        self._vanilla_cache = cache
        return cache

    def _validate_vanilla_npcs(
        self,
        project: ModProject,
        characters: dict[str, tuple[ET.Element, Path]],
        custom_npcs: list[CustomNpc],
    ) -> list[ValidationIssue]:
        """Проверяет неизменность ``start_dialog`` у ванильных NPC."""
        references = self._collect_vanilla_references(project, custom_npcs)
        if not references:
            return []
        vanilla_start_dialogs = self._vanilla_start_dialogs()
        project_dialog_ids = {
            str(
                getattr(dialog, "dialog_id", None)
                or getattr(dialog, "id", None)
                or key
            ).strip()
            for key, dialog in (getattr(project, "dialogs", None) or {}).items()
        }
        issues: list[ValidationIssue] = []
        for npc_id, model_ref in sorted(references.items()):
            entry = characters.get(npc_id)
            if entry is None:
                continue
            actual = self._start_dialog_of(entry[0])
            profile_path = str(entry[1])
            if npc_id in vanilla_start_dialogs:
                expected = vanilla_start_dialogs[npc_id]
                if expected and not actual:
                    issues.append(
                        self._vanilla_issue(
                            "ARTIFACT-VANILLA-001",
                            npc_id,
                            model_ref,
                            (
                                f"Ванильный NPC '{npc_id}': start_dialog "
                                f"потерян (в эталоне '{expected}', в "
                                "сгенерированном профиле отсутствует)."
                            ),
                            hint=(
                                "Не изменяйте start_dialog ванильного NPC; "
                                "патчьте только <actor_dialog>."
                            ),
                            details={
                                "npc_id": npc_id,
                                "expected_start_dialog": expected,
                                "actual_start_dialog": actual,
                                "character_desc": profile_path,
                            },
                        )
                    )
                elif expected != actual:
                    issues.append(
                        self._vanilla_issue(
                            "ARTIFACT-VANILLA-002",
                            npc_id,
                            model_ref,
                            (
                                f"Ванильный NPC '{npc_id}': start_dialog "
                                f"изменён с '{expected or '<отсутствует>'}' "
                                f"на '{actual or '<отсутствует>'}'."
                            ),
                            hint=(
                                "Мод не должен переопределять start_dialog "
                                "ванильных NPC; используйте ванильные "
                                "unconditional-диалоги и <actor_dialog>."
                            ),
                            details={
                                "npc_id": npc_id,
                                "expected_start_dialog": expected,
                                "actual_start_dialog": actual,
                                "character_desc": profile_path,
                            },
                        )
                    )
            elif actual and (
                actual in project_dialog_ids
                or actual.lower() in _UNSAFE_START_DIALOGS
                or npc_id not in vanilla_start_dialogs
            ):
                issues.append(
                    self._vanilla_issue(
                        "ARTIFACT-VANILLA-002",
                        npc_id,
                        model_ref,
                        (
                            f"Ванильный NPC '{npc_id}': start_dialog "
                            f"изменён/добавлен ('{actual or '<отсутствует>'}')."
                        ),
                        hint=(
                            "Сохраните ванильный start_dialog; эталон — "
                            "examples/build_golden_test.py."
                        ),
                        details={
                            "npc_id": npc_id,
                            "expected_start_dialog": "",
                            "actual_start_dialog": actual,
                            "character_desc": profile_path,
                        },
                    )
                )
        return issues


__all__ = ["BaseValidator", "GeneratedArtifactValidator", "XrayLinter"]
