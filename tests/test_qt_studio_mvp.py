"""MVP-тесты Qt Studio: модели, компиляция и headless-интерфейс."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import (  # noqa: E402
    DontHasInfo,
    GiveInfo,
    ModBuilder,
    ModProject,
    SpawnNpcItem,
    SpawnSquad,
    get_default_vanilla_root,
)
from aqm.core.validator import ProjectValidator as ModValidator  # noqa: E402
from qt_studio.core.compiler import build_mod_project, generate_python_code  # noqa: E402
from qt_studio.core.io_project import (  # noqa: E402
    load_workspace_json,
    save_workspace_json,
    workspace_from_dict,
)
from qt_studio.core.models import (  # noqa: E402
    DialogDraft,
    PhraseNode,
    StageDraft,
    make_default_workspace,
)


class WorkspaceModelTests(unittest.TestCase):
    """Черновики, этапы и ветвление реплик."""

    def test_default_workspace_is_ready(self) -> None:
        workspace = make_default_workspace("demo_mod")
        self.assertEqual(workspace.workspace_name, "demo_mod")
        self.assertEqual(len(workspace.quests), 1)
        quest = workspace.quests[0]
        self.assertEqual(quest.id, "starter_quest")
        self.assertEqual(quest.take_dialog.id, "starter_quest_take")
        self.assertTrue(quest.stages)
        self.assertTrue(quest.take_dialog.phrases)
        self.assertEqual(quest.take_dialog.phrases[0].speaker, "actor")
        offer = quest.take_dialog.phrases[0].children[0]
        self.assertEqual(offer.actions, [])
        yes_node = next(
            child for child in offer.children if child.text_ru == "Да"
        )
        no_node = next(
            child for child in offer.children if child.text_ru == "Нет"
        )
        self.assertEqual(yes_node.actions, [{"type": "give_task"}])
        self.assertEqual(no_node.actions, [])
        self.assertEqual(
            [dialog.id for dialog in quest.stages[0].dialogs],
            ["starter_quest_turnin"],
        )

    def test_edit_and_reorder_stages(self) -> None:
        workspace = make_default_workspace()
        quest = workspace.quests[0]
        quest.title_ru = "Новый сюжет"
        quest.giver_npc = "esc_3_16_military_trader"
        quest.reward_money = 5000

        first = quest.stages[0]
        second = quest.add_stage("Второй этап")
        self.assertEqual(len(quest.stages), 2)
        self.assertIs(quest.stages[1], second)

        new_index = quest.move_stage(1, -1)
        self.assertEqual(new_index, 0)
        self.assertEqual(quest.stages[0].title_ru, "Второй этап")
        self.assertIs(quest.stages[1], first)

        project = build_mod_project(workspace)
        built = project.quests["starter_quest"]
        self.assertEqual(built.title_ru, "Новый сюжет")
        self.assertEqual(built.reward_money, 5000)
        self.assertEqual(built.stages[0].title_ru, "Второй этап")

    def test_phrase_node_branching_and_bfs(self) -> None:
        workspace = make_default_workspace()
        take = workspace.quests[0].take_dialog
        root = take.phrases[0]
        self.assertEqual(len(root.children), 1)

        root.children[0].children.append(
            PhraseNode(id="p9", speaker="actor", text_ru="Ветка игрока")
        )
        project = build_mod_project(workspace)
        dialog = project.dialogs["starter_quest_take"]

        self.assertEqual(dialog.phrases[0].next_phrases, [1])
        self.assertEqual(dialog.phrases[1].next_phrases, [2, 4, 6])
        self.assertEqual(dialog.phrases[6].text_ru, "Ветка игрока")
        self.assertTrue(all(key == phrase.id for key, phrase in dialog.phrases.items()))

    def test_start_next_quest_is_direct_give_task(self) -> None:
        from aqm import CompleteTask, GiveInfo, GiveTask, HasInfo

        workspace = make_default_workspace("direct_next_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        first.title_ru = "Первый квест"
        first.complete_info = "quest_1_done"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"
        second.title_ru = "Второй квест"

        root = first.take_dialog.phrases[0]
        root.actions.append(
            {"type": "complete_task", "task_id": "quest_1"}
        )
        root.actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "quest_2",
                "add_bridge_stage": False,
            }
        )

        project = build_mod_project(workspace)
        first_quest = project.quests["quest_1"]
        second_quest = project.quests["quest_2"]

        self.assertEqual(len(first_quest.stages), 1)
        all_actions = [
            action
            for dialog_id in first_quest.dialog_ids
            for phrase in project.dialogs[dialog_id].phrases.values()
            for action in phrase.actions
        ]
        self.assertTrue(
            any(
                isinstance(action, CompleteTask)
                and action.task_id == "quest_1"
                for action in all_actions
            )
        )
        self.assertTrue(
            any(
                isinstance(action, GiveTask)
                and action.task_id == "quest_2"
                for action in all_actions
            )
        )
        self.assertFalse(
            any(
                isinstance(action, GiveInfo)
                and action.info.endswith("_bridge_ready")
                for action in all_actions
            )
        )
        self.assertFalse(second_quest.on_init_actions)
        take_dialog = project.dialogs[second_quest.dialog_id]
        self.assertFalse(
            any(
                isinstance(condition, HasInfo)
                for phrase in take_dialog.phrases.values()
                for condition in phrase.preconditions
            )
        )

    def test_validate_workspace_reports_missing_guards(self) -> None:
        from qt_studio.core.compiler import validate_workspace

        workspace = make_default_workspace("warnings_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"
        first.take_dialog.phrases[0].actions.append(
            {"type": "start_next_quest", "target_quest_id": "quest_2"}
        )

        warnings = validate_workspace(workspace)
        self.assertTrue(
            any(
                "quest_2" in warning and "HasInfo" in warning
                for warning in warnings
            ),
            warnings,
        )
        self.assertTrue(
            any("не имеет предусловий" in warning for warning in warnings),
            warnings,
        )

        dialog = workspace.add_free_dialog("Одноразовая реплика")
        dialog.mode = "one_time"
        warnings = validate_workspace(workspace)
        self.assertTrue(
            any(
                dialog.id in warning and "DontHasInfo" in warning
                for warning in warnings
            ),
            warnings,
        )

    def test_phrase_ids_follow_speaker_parity_and_links(self) -> None:
        """actor всегда получает чётный ID, npc — нечётный."""
        workspace = make_default_workspace("parity_mod")
        project = build_mod_project(workspace)
        dialog = project.dialogs["starter_quest_take"]
        by_text = {phrase.text_ru: phrase for phrase in dialog.phrases.values()}

        self.assertEqual(by_text["Есть работёнка для сталкера?"].id % 2, 0)
        self.assertEqual(by_text["Есть. Возьмёшься?"].id % 2, 1)
        self.assertEqual(by_text["Да"].id % 2, 0)
        self.assertEqual(by_text["Нет"].id % 2, 0)
        root = by_text["Есть работёнка для сталкера?"]
        offer = by_text["Есть. Возьмёшься?"]
        self.assertEqual(root.next_phrases, [offer.id])
        self.assertEqual(
            sorted(offer.next_phrases),
            sorted([by_text["Да"].id, by_text["Нет"].id]),
        )

    def test_dialog_role_requires_complete_task(self) -> None:
        """Роль turnin задаёт только CompleteTask, а не суффикс *_turnin."""
        workspace = make_default_workspace("role_mod")
        stage = workspace.quests[0].stages[0]
        stage.transition_conditions = [
            {"type": "has_info", "info": "stage_ready"}
        ]
        stage.dialogs = [
            DialogDraft(
                id="stage_handover_turnin",
                npc_id="esc_3_16_military_trader",
                phrases=[
                    PhraseNode(
                        id="p0",
                        speaker="actor",
                        text_ru="Всё готово",
                        actions=[{"type": "give_info", "info": "stage_ready"}],
                    )
                ],
            ),
            DialogDraft(
                id="plain_stage_branch",
                npc_id="esc_3_16_military_trader",
                phrases=[
                    PhraseNode(
                        id="p0",
                        speaker="actor",
                        text_ru="Просто ветка",
                        actions=[{"type": "give_info", "info": "flavor"}],
                    )
                ],
            ),
            DialogDraft(
                id="stage_handover_real",
                npc_id="esc_3_16_military_trader",
                phrases=[
                    PhraseNode(
                        id="p0",
                        speaker="actor",
                        text_ru="Сдаю квест",
                        actions=[{"type": "complete_task"}],
                    )
                ],
            ),
        ]

        project = build_mod_project(workspace)
        self.assertEqual(
            project.dialogs["stage_handover_turnin"].role, "branch"
        )
        self.assertEqual(project.dialogs["plain_stage_branch"].role, "branch")
        self.assertEqual(
            project.dialogs["stage_handover_real"].role, "turnin"
        )
        self.assertIsNone(
            project.quests["starter_quest"].return_to_giver_stage
        )

    def test_start_next_quest_keeps_user_complete_action(self) -> None:
        """Без bridge CompleteTask автора остаётся в диалоге сдачи."""
        from aqm import CompleteTask, GiveTask

        workspace = make_default_workspace("direct_complete_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"

        leaf = next(
            node
            for root in first.stages[0].dialogs[0].phrases
            for node in root.walk()
            if any(item.get("type") == "complete_task" for item in node.actions)
        )
        leaf.actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "quest_2",
                "add_bridge_stage": False,
            }
        )

        project = build_mod_project(workspace)
        dialog_completes = [
            action
            for dialog in project.dialogs.values()
            for phrase in dialog.phrases.values()
            for action in phrase.actions
            if isinstance(action, CompleteTask)
            and action.task_id == "quest_1"
        ]
        self.assertTrue(dialog_completes)
        self.assertTrue(
            any(
                isinstance(action, GiveTask)
                and action.task_id == "quest_2"
                for dialog in project.dialogs.values()
                for phrase in dialog.phrases.values()
                for action in phrase.actions
            )
        )
        self.assertFalse(project.quests["quest_2"].on_init_actions)
        self.assertEqual(len(project.quests["quest_1"].stages), 1)

    def test_start_next_quest_without_bridge_compiles_as_give_task(self) -> None:
        """start_next_quest без этапа-связки транслируется в GiveTask."""
        from aqm import GiveTask

        workspace = make_default_workspace("no_bridge_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"
        first.take_dialog.phrases[0].actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "quest_2",
                "add_bridge_stage": False,
            }
        )

        project = build_mod_project(workspace)
        actions = [
            action
            for dialog in project.dialogs.values()
            for phrase in dialog.phrases.values()
            for action in phrase.actions
        ]
        actions.extend(project.quests["quest_1"].on_init_actions)
        self.assertTrue(
            any(
                isinstance(action, GiveTask) and action.task_id == "quest_2"
                for action in actions
            )
        )

    def test_start_next_quest_from_on_complete_actions_is_give_task(self) -> None:
        """start_next_quest без bridge в on_complete_actions — это GiveTask."""
        from aqm import GiveTask

        workspace = make_default_workspace("direct_complete_actions_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"
        first.on_complete_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "quest_2",
                "add_bridge_stage": False,
            }
        )

        project = build_mod_project(workspace)
        first_quest = project.quests["quest_1"]
        self.assertTrue(
            any(
                isinstance(action, GiveTask)
                and action.task_id == "quest_2"
                for action in first_quest.on_complete_actions
            )
        )
        self.assertFalse(first_quest.transfer_conditions)
        self.assertEqual(len(first_quest.stages), 1)

    def test_legacy_custom_entity_ids_get_mod_prefix_and_alias_references(
        self,
    ) -> None:
        """Старые кастомные ID нормализуются до <mod_id>_ во всех ссылках."""
        from aqm import RemoveSquad, SetTarget, SpawnNpcItem, SpawnSquad

        workspace = make_default_workspace("prefmod")
        workspace.add_custom_npc(
            {
                "id": "envoy",
                "name_ru": "Связной",
                "faction": "stalker",
                "template_npc_id": "esc_2_12_stalker_wolf",
            }
        )
        workspace.add_custom_squad(
            {
                "id": "crew",
                "faction": "bandit",
                "template_squad_id": "bandit_squad",
            }
        )
        quest = workspace.quests[0]
        quest.giver_npc = "envoy"
        quest.take_dialog.npc_id = "envoy"
        stage = quest.stages[0]
        stage.target_squad_id = "crew"
        stage.start_actions.extend(
            [
                {
                    "type": "spawn_squad",
                    "squad_alias": "crew",
                    "smart_alias": "zat_b7",
                },
                {"type": "set_target", "squad_alias": "crew", "smart_alias": "zat_b7"},
                {"type": "remove_squad", "squad_alias": "crew"},
                {
                    "type": "spawn_npc_item",
                    "item_alias": "itm_pda_common",
                    "target_alias": "envoy",
                },
            ]
        )

        project = build_mod_project(workspace)
        self.assertIn("prefmod_envoy", project.npcs)
        self.assertIn("prefmod_crew", project.squads)
        built = project.quests["starter_quest"]
        self.assertEqual(built.npc_id, "prefmod_envoy")
        self.assertEqual(built.giver_npc_id, "prefmod_envoy")
        self.assertEqual(built.stages[0].target_squad_id, "prefmod_crew")
        self.assertEqual(
            project.dialogs[built.dialog_id].npc_id, "prefmod_envoy"
        )
        actions = built.stages[0].on_start_actions
        spawn = next(item for item in actions if isinstance(item, SpawnSquad))
        target = next(item for item in actions if isinstance(item, SetTarget))
        removed = next(item for item in actions if isinstance(item, RemoveSquad))
        item = next(item for item in actions if isinstance(item, SpawnNpcItem))
        self.assertEqual(spawn.squad_alias, "prefmod_crew")
        self.assertEqual(target.squad_alias, "prefmod_crew")
        self.assertEqual(removed.squad_alias, "prefmod_crew")
        self.assertEqual(item.target_alias, "prefmod_envoy")

    def test_squad_dead_without_death_info_gets_default_and_aliases(self) -> None:
        """squad_dead без поршня получает <squad_id>_dead и подмену отряда."""
        from aqm import RemoveSquad, SetTarget, SpawnSquad

        workspace = make_default_workspace("squad_default_mod")
        stage = workspace.quests[0].stages[0]
        stage.start_actions.extend(
            [
                {
                    "type": "spawn_squad",
                    "squad_alias": "bandit_squad",
                    "smart_alias": "zat_b7",
                },
                {
                    "type": "set_target",
                    "squad_alias": "bandit_squad",
                    "smart_alias": "zat_b7",
                },
                {"type": "remove_squad", "squad_alias": "bandit_squad"},
            ]
        )
        stage.transition_conditions.append(
            {"type": "squad_dead", "squad_id": "bandit_squad"}
        )

        built = build_mod_project(workspace).quests["starter_quest"].stages[0]
        self.assertNotEqual(built.target_squad_id, "bandit_squad")
        squad = build_mod_project(workspace).squads[built.target_squad_id]
        self.assertEqual(squad.death_infos, ["bandit_squad_dead"])
        actions = built.on_start_actions
        self.assertEqual(
            next(item for item in actions if isinstance(item, SpawnSquad)).squad_alias,
            built.target_squad_id,
        )
        self.assertEqual(
            next(item for item in actions if isinstance(item, SetTarget)).squad_alias,
            built.target_squad_id,
        )
        self.assertEqual(
            next(item for item in actions if isinstance(item, RemoveSquad)).squad_alias,
            built.target_squad_id,
        )

    def test_refusal_leaf_does_not_get_done_info_on_one_time_dialog(self) -> None:
        """Пустая ветка отказа не блокирует one_time-диалог поршнем _done."""
        from aqm import GiveInfo

        workspace = make_default_workspace("refusal_mod")
        workspace.free_dialogs.append(
            DialogDraft(
                id="refusal_dialog",
                npc_id="esc_2_12_stalker_wolf",
                mode="one_time",
                phrases=[
                    PhraseNode(
                        id="p0",
                        speaker="npc",
                        text_ru="Возьмёшься?",
                        children=[
                            PhraseNode(
                                id="p1",
                                speaker="actor",
                                text_ru="Да",
                                actions=[{"type": "complete_task"}],
                            ),
                            PhraseNode(
                                id="p2",
                                speaker="actor",
                                text_ru="Нет",
                            ),
                        ],
                    )
                ],
            )
        )

        dialog = build_mod_project(workspace).dialogs["refusal_dialog"]
        by_text = {phrase.text_ru: phrase for phrase in dialog.phrases.values()}
        self.assertTrue(
            any(
                isinstance(action, GiveInfo)
                and action.info == "refusal_dialog_done"
                for action in by_text["Да"].actions
            )
        )
        self.assertFalse(
            any(
                isinstance(action, GiveInfo)
                and action.info == "refusal_dialog_done"
                for action in by_text["Нет"].actions
            )
        )

    def test_give_task_can_target_selected_quest(self) -> None:
        from aqm import GiveTask

        workspace = make_default_workspace("give_target_mod")
        first = workspace.quests[0]
        first.id = "quest_a"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_b"

        node = next(
            node
            for root in first.take_dialog.phrases
            for node in root.walk()
            if any(
                item.get("type") == "give_task" for item in node.actions
            )
        )
        node.actions = [{"type": "give_task", "task_id": "quest_b"}]

        project = build_mod_project(workspace)
        take_dialog = project.dialogs[project.quests["quest_a"].dialog_id]
        give = next(
            action
            for phrase in take_dialog.phrases.values()
            for action in phrase.actions
            if isinstance(action, GiveTask)
        )
        self.assertEqual(give.task_id, "quest_b")

    def test_squad_death_condition_registers_custom_squad(self) -> None:
        workspace = make_default_workspace("squad_mod")
        stage = workspace.quests[0].stages[0]
        stage.start_actions.append(
            {
                "type": "spawn_squad",
                "squad_alias": "bandit_squad",
                "smart_alias": "zat_b7",
            }
        )
        stage.transition_conditions.append(
            {
                "type": "squad_dead",
                "squad_id": "bandit_squad",
                "death_info": "bandits_dead",
            }
        )

        project = build_mod_project(workspace)
        built = project.quests["starter_quest"].stages[0]
        self.assertIsNotNone(built.target_squad_id)
        self.assertNotEqual(built.target_squad_id, "bandit_squad")
        self.assertNotIn("complete", project.quests["starter_quest"].transfer_conditions.get(0, {}))

        squad = project.squads[built.target_squad_id]
        self.assertEqual(squad.template_squad_id, "bandit_squad")
        self.assertEqual(squad.death_infos, ["bandits_dead"])

        spawn = built.on_start_actions[0]
        self.assertIsInstance(spawn, SpawnSquad)
        self.assertEqual(spawn.squad_alias, built.target_squad_id)

    def test_spawn_npc_item_action_compiles(self) -> None:
        workspace = make_default_workspace("npc_item_mod")
        stage = workspace.quests[0].stages[0]
        stage.start_actions.append(
            {
                "type": "spawn_npc_item",
                "item_alias": "itm_pda_common",
                "target_alias": "esc_2_12_stalker_wolf",
                "count": 3,
            }
        )

        project = build_mod_project(workspace)
        action = project.quests["starter_quest"].stages[0].on_start_actions[0]
        self.assertIsInstance(action, SpawnNpcItem)
        self.assertEqual(action.item_alias, "itm_pda_common")
        self.assertEqual(action.target_alias, "esc_2_12_stalker_wolf")
        self.assertEqual(action.count, 3)

    def test_custom_npc_and_squad_roundtrip_and_compile(self) -> None:
        workspace = make_default_workspace("custom_mod")
        npc_data = {
            "id": "custom_mod_envoy",
            "name_ru": "Связной",
            "faction": "stalker",
            "template_npc_id": "esc_2_12_stalker_wolf",
            "spawn_smart": "zat_b7",
            "immortal": True,
            "supplies": ["itm_pda_common"],
        }
        squad_data = {
            "id": "custom_mod_squad",
            "faction": "bandit",
            "template_squad_id": "bandit_squad",
            "target_smart": "zat_b7",
            "npc_in_squad": [3, 3],
            "death_infos": ["custom_mod_squad_dead"],
        }
        self.assertTrue(workspace.add_custom_npc(npc_data))
        self.assertTrue(workspace.add_custom_squad(squad_data))
        self.assertTrue(
            any(
                "[Custom]" in record["label"]
                for record in workspace.palette["npcs"]
            )
        )

        project = build_mod_project(workspace)
        self.assertEqual(project.npcs["custom_mod_envoy"].name_ru, "Связной")
        self.assertTrue(project.npcs["custom_mod_envoy"].immortal)
        self.assertEqual(
            project.squads["custom_mod_squad"].npc_in_squad, [3, 3]
        )
        self.assertEqual(
            project.squads["custom_mod_squad"].death_infos,
            ["custom_mod_squad_dead"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.json"
            save_workspace_json(workspace, path)
            loaded = load_workspace_json(path)

        self.assertEqual(loaded.custom_npcs[0]["id"], "custom_mod_envoy")
        self.assertEqual(loaded.custom_squads[0]["id"], "custom_mod_squad")
        npc_index = next(
            index
            for index, record in enumerate(loaded.palette["npcs"])
            if record["id"] == "custom_mod_envoy"
        )
        self.assertTrue(loaded.remove_from_palette("npcs", npc_index))
        self.assertEqual(loaded.custom_npcs, [])
        squad_index = next(
            index
            for index, record in enumerate(loaded.palette["squads"])
            if record["id"] == "custom_mod_squad"
        )
        self.assertTrue(loaded.remove_from_palette("squads", squad_index))
        self.assertEqual(loaded.custom_squads, [])

    def test_generated_code_executes_and_validates(self) -> None:
        workspace = make_default_workspace("code_mod")
        quest = workspace.quests[0]
        quest.stages[0].start_actions.append(
            {"type": "give_info", "info": "code_mod_started"}
        )
        quest.stages[0].transition_conditions.append(
            {"type": "has_item", "item_alias": "itm_pda_common", "count": 1}
        )

        code = generate_python_code(workspace)
        self.assertIn("from aqm import", code)
        self.assertIn("def create_project() -> ModProject:", code)
        compile(code, "<qt_studio_generated>", "exec")

        namespace: dict[str, object] = {}
        exec(code, namespace)  # noqa: S102 - проверяем именно исполняемость
        factory = namespace["create_project"]
        project = factory()

        self.assertIsInstance(project, ModProject)
        built = project.quests["starter_quest"]
        self.assertEqual(built.id, "starter_quest")
        self.assertEqual(len(built.stages), 1)
        self.assertEqual(built.stages[0].on_start_actions[0].info, "code_mod_started")

        validator = ModValidator(None)  # type: ignore[arg-type]
        self.assertTrue(validator.validate_project(project))

    def test_dialog_rewards_use_vanilla_relocation_helpers(self) -> None:
        from aqm.compiler.lua_gen import LuaGenerator

        workspace = make_default_workspace("relocate_lua_mod")
        turnin = workspace.quests[0].stages[0].dialogs[0]
        leaf = next(
            node
            for root in turnin.phrases
            for node in root.walk()
            if any(item.get("type") == "complete_task" for item in node.actions)
        )
        leaf.actions.extend(
            [
                {
                    "type": "give_item",
                    "item_alias": "itm_pda_common",
                    "count": 2,
                },
                {"type": "give_money", "amount": 1500},
            ]
        )

        project = build_mod_project(workspace)
        script = LuaGenerator().generate_quests_script(
            project,
            script_name="relocate_lua_mod",
            mod_prefix="relocate_lua_mod",
        )
        self.assertIn("dialogs.relocate_item_section_to_actor", script)
        self.assertIn("dialogs.relocate_money_to_actor", script)
        self.assertIn(
            "give_item_dialog(spec.item, spec.count, actor or db.actor, npc)",
            script,
        )
        self.assertIn(
            "give_money_dialog(spec.amount, actor or db.actor, npc)", script
        )

    def test_dialog_max_completions_chain(self) -> None:
        from aqm import GiveInfo, RemoveInfo

        workspace = make_default_workspace("limit_mod")
        root = PhraseNode(
            id="p0",
            speaker="npc",
            text_ru="Есть работа?",
            children=[
                PhraseNode(
                    id="p1",
                    speaker="actor",
                    text_ru="Беру",
                    actions=[{"type": "give_task"}],
                ),
                PhraseNode(
                    id="p2",
                    speaker="actor",
                    text_ru="Сдаю",
                    actions=[{"type": "complete_task"}],
                ),
            ],
        )
        workspace.free_dialogs.append(
            DialogDraft(
                id="limit_dialog",
                npc_id="esc_3_16_military_trader",
                phrases=[root],
                mode="side_task_repeatable",
                max_completions=3,
                task_title_ru="Лимит",
                task_descr_ru="Сдать три раза",
                task_target_alias="",
            )
        )

        project = build_mod_project(workspace)
        task_id = next(
            quest_id
            for quest_id in project.quests
            if quest_id.startswith("limit_dialog")
        )
        dialog = project.dialogs["limit_dialog"]
        guard_infos = {
            condition.info
            for condition in dialog.preconditions
            if isinstance(condition, DontHasInfo)
        }
        self.assertIn("limit_dialog_done_3", guard_infos)

        actions = [
            action
            for phrase in dialog.phrases.values()
            for action in phrase.actions
        ]
        given_infos = {
            action.info for action in actions if isinstance(action, GiveInfo)
        }
        for index in (1, 2, 3):
            self.assertIn(f"limit_dialog_done_{index}", given_infos)

        self.assertNotIn(f"{task_id}_active", given_infos)
        self.assertFalse(
            any(
                isinstance(action, RemoveInfo)
                and action.info == f"{task_id}_active"
                for action in actions
            )
        )
        self.assertFalse(project.quests[task_id].stages[0].target_alias)

    def test_start_next_quest_with_bridge_uses_existing_trigger(self) -> None:
        from aqm import CompleteTask, GiveInfo, GiveTask, HasInfo

        workspace = make_default_workspace("bridge_stage_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        first.complete_info = "quest_1_done"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"
        second.giver_npc = "esc_2_12_stalker_wolf"
        second.complete_info = "quest_2_done"

        turnin = first.stages[0].dialogs[0]
        leaf = next(
            node
            for root in turnin.phrases
            for node in root.walk()
            if any(item.get("type") == "complete_task" for item in node.actions)
        )
        leaf.actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "quest_2",
                "add_bridge_stage": True,
                "bridge_title": "Найти связного",
                "bridge_descr": "Дойти до нового квестодателя.",
                "bridge_target_alias": "esc_2_12_stalker_wolf",
            }
        )

        project = build_mod_project(workspace)
        first_quest = project.quests["quest_1"]
        second_quest = project.quests["quest_2"]
        trigger_info = "quest_1_done"

        self.assertEqual(len(first_quest.stages), 2)
        bridge = first_quest.stages[max(first_quest.stages)]
        self.assertEqual(bridge.title_ru, "Найти связного")
        self.assertEqual(bridge.descr_ru, "Дойти до нового квестодателя.")
        self.assertEqual(bridge.title_en, "")
        self.assertEqual(bridge.descr_en, "")
        self.assertEqual(bridge.target_alias, "esc_2_12_stalker_wolf")

        turnin_dialog = project.dialogs[turnin.id]
        turnin_actions = [
            action
            for phrase in turnin_dialog.phrases.values()
            for action in phrase.actions
        ]
        self.assertTrue(
            any(
                isinstance(action, CompleteTask)
                and action.task_id == "quest_1"
                for action in turnin_actions
            )
        )
        self.assertFalse(
            any(
                isinstance(action, GiveInfo)
                and action.info.endswith("_bridge_ready")
                for action in turnin_actions
            )
        )
        self.assertTrue(
            any(
                isinstance(condition, HasInfo)
                and condition.info == trigger_info
                for condition in first_quest.transfer_conditions[0][
                    "complete"
                ]
            )
        )
        self.assertEqual(second_quest.on_init_actions, [])
        target_take = project.dialogs[second_quest.dialog_id]
        self.assertTrue(
            any(
                isinstance(condition, HasInfo)
                and condition.info == trigger_info
                for condition in target_take.phrases[0].preconditions
            )
        )
        self.assertFalse(
            any(
                isinstance(action, GiveTask)
                and action.task_id == "quest_2"
                for action in turnin_actions
            )
        )

    def test_start_next_quest_with_bridge_keeps_complete(self) -> None:
        from aqm import CompleteTask, GiveInfo, HasInfo, HasItem

        workspace = make_default_workspace("bridge_defer_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        first.complete_info = "quest_1_done"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_2"
        second.complete_info = "quest_2_done"

        turnin = first.stages[0].dialogs[0]
        leaf = next(
            node
            for root in turnin.phrases
            for node in root.walk()
            if any(item.get("type") == "complete_task" for item in node.actions)
        )
        leaf.actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "quest_2",
                "add_bridge_stage": True,
            }
        )
        turnin.preconditions.append(
            {"type": "has_item", "item_alias": "itm_pda_common", "count": 1}
        )

        project = build_mod_project(workspace)
        first_quest = project.quests["quest_1"]
        second_quest = project.quests["quest_2"]
        first_turnin = next(
            project.dialogs[dialog_id]
            for dialog_id in first_quest.dialog_ids
            if project.dialogs[dialog_id].role == "turnin"
        )
        turnin_actions = [
            action
            for phrase in first_turnin.phrases.values()
            for action in phrase.actions
        ]
        self.assertTrue(
            any(
                isinstance(action, CompleteTask)
                and action.task_id == "quest_1"
                for action in turnin_actions
            )
        )
        self.assertFalse(
            any(
                isinstance(action, GiveInfo)
                and action.info.endswith("_bridge_ready")
                for action in turnin_actions
            )
        )
        self.assertTrue(
            any(
                isinstance(condition, HasItem)
                for condition in first_turnin.preconditions
            )
        )
        self.assertEqual(len(first_quest.stages), 2)
        self.assertTrue(
            any(
                isinstance(condition, HasInfo)
                and condition.info == "quest_1_done"
                for condition in first_quest.transfer_conditions[0][
                    "complete"
                ]
            )
        )
        self.assertEqual(second_quest.on_init_actions, [])

        second_turnin = next(
            project.dialogs[dialog_id]
            for dialog_id in second_quest.dialog_ids
            if project.dialogs[dialog_id].role == "turnin"
        )
        self.assertTrue(
            any(
                isinstance(action, CompleteTask)
                and action.task_id == "quest_2"
                for phrase in second_turnin.phrases.values()
                for action in phrase.actions
            )
        )

    def test_story_mod_validates_without_errors(self) -> None:
        """Эталонный story_mod_for_guide проходит build_project(validate=True)."""
        from aqm.validation import Severity, validate_project

        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "story_mod_for_guide.json"
        )
        project = build_mod_project(load_workspace_json(path))
        with tempfile.TemporaryDirectory() as tmp:
            builder = ModBuilder(output_dir=Path(tmp), vanilla_root=None)
            try:
                self.assertTrue(builder.build_project(project, validate=True))
                report = validate_project(project, db=builder.db_client)
            finally:
                builder.close()
        errors = [
            issue
            for issue in report.sorted()
            if issue.severity == Severity.ERROR
        ]
        self.assertEqual(errors, [])

    def test_story_mod_custom_npc_profile_and_spawn_are_talkable(self) -> None:
        """Профиль NPC наследует голос/анимацию и получает рабочий story_id."""
        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "story_mod_for_guide.json"
        )
        project = build_mod_project(load_workspace_json(path))
        with tempfile.TemporaryDirectory() as tmp:
            builder = ModBuilder(output_dir=Path(tmp), vanilla_root=None)
            try:
                self.assertTrue(builder.build_project(project, validate=True))
            finally:
                builder.close()
            gamedata = (
                Path(tmp) / "story_mod_for_guide" / "gamedata"
            )
            desc = (
                gamedata
                / "configs"
                / "gameplay"
                / "character_desc_story_mod_for_guide.xml"
            ).read_text(encoding="cp1251")
            spawn = (
                gamedata
                / "configs"
                / "creatures"
                / "spawn_sections_story_mod_for_guide.ltx"
            ).read_text(encoding="cp1251")
            script = (
                gamedata
                / "scripts"
                / "story_mod_for_guide_quests.script"
            ).read_text(encoding="cp1251")

        for npc_id in (
            "story_mod_for_guide_custom_wolf_liaison",
            "story_mod_for_guide_custom_fanat_liaison",
        ):
            self.assertIn(
                f'<specific_character id="{npc_id}" no_random="1">',
                desc,
            )
            self.assertIn(
                f"character_profile          = {npc_id}", spawn
            )
            self.assertIn(f"story_id                   = {npc_id}", spawn)
        self.assertIn(
            "<snd_config>characters_voice\\human\\stalker_1\\</snd_config>",
            desc,
        )
        self.assertIn("<crouch_type>-1</crouch_type>", desc)
        self.assertIn("<start_dialog>dm_hello_dialog</start_dialog>", desc)
        for dialog_id in (
            "starter_quest_take",
            "dolg_pered_derevney_take",
            "dolg_pered_derevney_turnin",
            "s2_dialog1",
        ):
            self.assertIn(
                f"<actor_dialog>{dialog_id}</actor_dialog>", desc
            )
        self.assertIn(
            "story_objects.register(k.id, item.npc_story_id)", script
        )
        self.assertNotIn("register_story_id", script)

    def test_story_mod_bridge_and_remove_item_compile_directly(self) -> None:
        from aqm import (
            CompleteTask,
            GiveInfo,
            GiveMoney,
            HasInfo,
            RemoveItem,
            TakeItem,
        )

        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "story_mod_for_guide.json"
        )
        project = build_mod_project(load_workspace_json(path))
        quest = project.quests["starter_quest"]
        turnin = project.dialogs["starter_quest_turnin"]
        actions = [
            action
            for phrase in turnin.phrases.values()
            for action in phrase.actions
        ]

        removed = {
            (action.item_alias, action.count)
            for action in actions
            if isinstance(action, RemoveItem)
        }
        self.assertIn(("medkit", 1), removed)
        self.assertIn(("bandage", 1), removed)
        self.assertFalse(any(isinstance(action, TakeItem) for action in actions))
        self.assertTrue(
            any(
                isinstance(action, CompleteTask)
                and action.task_id == "starter_quest"
                for action in actions
            )
        )
        self.assertFalse(
            any(isinstance(action, GiveMoney) for action in actions)
        )
        self.assertFalse(
            any(
                isinstance(action, GiveInfo)
                and action.info.endswith("_bridge_ready")
                for action in actions
            )
        )
        self.assertEqual(quest.reward_money, 5000)

        self.assertEqual(quest.return_to_giver_stage, 0)
        self.assertEqual(len(quest.stages), 2)
        self.assertEqual(
            quest.stages[max(quest.stages)].target_alias,
            "story_mod_for_guide_custom_fanat_liaison",
        )
        self.assertTrue(
            any(
                isinstance(condition, HasInfo)
                and condition.info == "wolf_supplies_reported"
                for condition in quest.transfer_conditions[0]["complete"]
            )
        )

        second = project.quests["dolg_pered_derevney"]
        self.assertEqual(second.on_init_actions, [])
        self.assertIsNone(second.return_to_giver_stage)
        self.assertTrue(
            any(
                isinstance(action, RemoveItem)
                and action.item_alias == "zat_b40_sarge_pda"
                for action in second.on_fail_actions
            )
        )
        self.assertEqual(
            project.dialogs["dolg_pered_derevney_turnin"].role, "branch"
        )
        self.assertEqual(project.dialogs["s2_dialog1"].role, "turnin")

    def test_story_mod_turnin_conditions_stay_on_phrases(self) -> None:
        """Условия сдачи остаются у реплик и не дублируются на Dialog."""
        from aqm import DontHasInfo, HasInfo, HasItem

        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "story_mod_for_guide.json"
        )
        project = build_mod_project(load_workspace_json(path))
        starter = project.dialogs["starter_quest_turnin"]
        dolg = project.dialogs["dolg_pered_derevney_turnin"]
        final = project.dialogs["s2_dialog1"]

        for dialog in (starter, dolg, final):
            self.assertEqual(dialog.preconditions, [])

        starter_items = {
            condition.item_alias
            for condition in starter.phrases[0].preconditions
            if isinstance(condition, HasItem)
        }
        self.assertTrue({"medkit", "bandage"} <= starter_items)
        dolg_conditions = dolg.phrases[0].preconditions
        dolg_items = {
            condition.item_alias
            for condition in dolg_conditions
            if isinstance(condition, HasItem)
        }
        self.assertTrue({"medkit", "bandage"} <= dolg_items)
        final_items = {
            condition.item_alias
            for condition in final.phrases[0].preconditions
            if isinstance(condition, HasItem)
        }
        self.assertIn("zat_b40_sarge_pda", final_items)
        self.assertTrue(
            any(
                isinstance(condition, HasInfo)
                and condition.info == "loner_fanat_taken"
                for condition in dolg_conditions
            )
        )
        self.assertTrue(
            any(
                isinstance(condition, DontHasInfo)
                and condition.info == "fanat_supplies_reported"
                for condition in dolg_conditions
            )
        )
        self.assertFalse(
            any(
                isinstance(condition, HasInfo)
                and condition.info == "fanat_supplies_reported"
                for condition in dolg_conditions
            )
        )

        with tempfile.TemporaryDirectory() as tmp:
            builder = ModBuilder(output_dir=Path(tmp), vanilla_root=None)
            try:
                self.assertTrue(builder.build_project(project, validate=False))
            finally:
                builder.close()
            xml = (
                Path(tmp)
                / "story_mod_for_guide"
                / "gamedata"
                / "configs"
                / "gameplay"
                / "dialogs_story_mod_for_guide.xml"
            ).read_text(encoding="cp1251")
            script = (
                Path(tmp)
                / "story_mod_for_guide"
                / "gamedata"
                / "scripts"
                / "story_mod_for_guide_quests.script"
            ).read_text(encoding="cp1251")

        dolg_xml = re.search(
            r'<dialog id="dolg_pered_derevney_turnin".*?</dialog>',
            xml,
            re.S,
        )
        assert dolg_xml is not None
        self.assertIn(
            "<dont_has_info>fanat_supplies_reported</dont_has_info>",
            dolg_xml.group(0),
        )
        self.assertNotIn(
            "<has_info>fanat_supplies_reported</has_info>",
            dolg_xml.group(0),
        )
        self.assertNotIn(
            '<precondition>dialogs.dolg_pered_derevney_turnin_can_take</precondition>',
            dolg_xml.group(0),
        )
        self.assertIn(
            "<precondition>dialogs.starter_quest_turnin_can_turn_in</precondition>",
            xml,
        )

        for function_name in (
            "starter_quest_turnin_can_take",
            "dolg_pered_derevney_turnin_can_take",
            "s2_dialog1_can_take",
        ):
            block = re.search(
                rf"(?ms)^(?:local )?function {function_name}\(.*?^end$",
                script,
            )
            assert block is not None
            self.assertNotIn('kind = "has_item"', block.group(0))

        for function_name, item in (
            ("starter_quest_turnin_phrase_0_precondition", "medkit"),
            ("starter_quest_turnin_phrase_0_precondition", "bandage"),
            ("dolg_pered_derevney_turnin_phrase_0_precondition", "medkit"),
            ("dolg_pered_derevney_turnin_phrase_0_precondition", "bandage"),
            ("s2_dialog1_phrase_0_precondition", "zat_b40_sarge_pda"),
        ):
            block = re.search(
                rf"(?ms)^(?:local )?function {function_name}\(.*?^end$",
                script,
            )
            assert block is not None
            self.assertIn('kind = "has_item"', block.group(0))
            self.assertIn(f'item = "{item}"', block.group(0))

    def test_dialog_lua_never_uses_actor_neq_db_actor_hack(self) -> None:
        """В Lua нет запрещённого сравнения actor ~= db.actor (краш Luabind)."""
        from aqm.compiler.lua_gen import LuaGenerator

        workspace = make_default_workspace("no_neq_mod")
        npc_node = workspace.quests[0].take_dialog.phrases[0].children[0]
        npc_node.actions.append(
            {"type": "give_money", "amount": 5000}
        )
        project = build_mod_project(workspace)
        script = LuaGenerator().generate_quests_script(
            project,
            script_name="no_neq_mod",
            mod_prefix="no_neq_mod",
        )

        self.assertNotIn("actor ~= db.actor", script)
        self.assertNotIn("npc_obj", script)
        self.assertIn("run_actions(", script)
        self.assertIn("actor or db.actor, npc", script)

    def test_load_workspace_json_moves_npc_rules_to_actor_parent(self) -> None:
        """Загрузка JSON переносит правила NPC на ближайшего родителя-игрока."""
        workspace = make_default_workspace("migrate_json_mod")
        root = workspace.quests[0].take_dialog.phrases[0]
        npc = PhraseNode(
            id="p10",
            speaker="npc",
            text_ru="Ответ NPC",
            conditions=[{"type": "has_item", "item_alias": "medkit", "count": 1}],
            actions=[{"type": "take_item", "item_alias": "medkit", "count": 1}],
        )
        root.children.append(npc)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "migrate.json"
            save_workspace_json(workspace, path)
            loaded = load_workspace_json(path)

        loaded_root = loaded.quests[0].take_dialog.phrases[0]
        loaded_npc = loaded_root.children[-1]
        self.assertEqual(loaded_npc.speaker, "npc")
        self.assertEqual(loaded_npc.conditions, [])
        self.assertEqual(loaded_npc.actions, [])
        self.assertIn(
            {"type": "has_item", "item_alias": "medkit", "count": 1},
            loaded_root.conditions,
        )
        self.assertIn(
            {"type": "take_item", "item_alias": "medkit", "count": 1},
            loaded_root.actions,
        )

    def test_build_mod_project_moves_npc_rules_to_actor_parent(self) -> None:
        """Сборка переносит правила NPC на родительскую реплику игрока."""
        from aqm import HasItem, TakeItem

        workspace = make_default_workspace("migrate_build_mod")
        root = workspace.quests[0].take_dialog.phrases[0]
        root.children.append(
            PhraseNode(
                id="p11",
                speaker="npc",
                text_ru="Спасибо, держи",
                conditions=[
                    {"type": "has_item", "item_alias": "medkit", "count": 1}
                ],
                actions=[
                    {"type": "take_item", "item_alias": "medkit", "count": 1}
                ],
            )
        )

        project = build_mod_project(workspace)
        dialog = project.dialogs["starter_quest_take"]
        by_text = {phrase.text_ru: phrase for phrase in dialog.phrases.values()}
        npc_phrase = by_text["Спасибо, держи"]
        actor_phrase = by_text[root.text_ru]
        self.assertFalse(npc_phrase.preconditions)
        self.assertFalse(npc_phrase.actions)
        self.assertTrue(
            any(isinstance(item, HasItem) for item in actor_phrase.preconditions)
        )
        self.assertTrue(
            any(isinstance(item, TakeItem) for item in actor_phrase.actions)
        )

    def test_project_json_files_have_no_rules_on_npc_phrases(self) -> None:
        """Все файлы qt_studio/projects/*.json лежат в каноне actor-only."""
        projects_dir = PROJECT_ROOT / "qt_studio" / "projects"
        files = sorted(projects_dir.glob("*.json"))
        self.assertTrue(files)
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            workspace = workspace_from_dict(data)

            def assert_dialog(dialog) -> None:
                for phrase in dialog.phrases:
                    for node in phrase.walk():
                        if node.speaker == "npc":
                            self.assertEqual(
                                node.conditions, [], f"{path.name}: {node.id}"
                            )
                            self.assertEqual(
                                node.actions, [], f"{path.name}: {node.id}"
                            )

            for quest in workspace.quests:
                assert_dialog(quest.take_dialog)
                for stage in quest.stages:
                    for dialog in stage.dialogs:
                        assert_dialog(dialog)
            for dialog in workspace.free_dialogs:
                assert_dialog(dialog)

    def test_stage_dialog_uses_explicit_user_conditions(self) -> None:
        """Промежуточный диалог этапа скрыт только условиями своей реплики."""
        from aqm import DontHasInfo, HasInfo

        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "story_mod_for_guide.json"
        )
        project = build_mod_project(load_workspace_json(path))
        dialog = project.dialogs["dolg_pered_derevney_turnin"]
        self.assertEqual(dialog.preconditions, [])
        root = dialog.phrases[0]

        has_infos = {
            condition.info
            for condition in root.preconditions
            if isinstance(condition, HasInfo)
        }
        dont_infos = {
            condition.info
            for condition in root.preconditions
            if isinstance(condition, DontHasInfo)
        }
        self.assertIn("loner_fanat_taken", has_infos)
        self.assertIn("fanat_supplies_reported", dont_infos)
        self.assertNotIn("loner_fanat_done", dont_infos)

    def test_long_chain_has_return_stages_before_turnin(self) -> None:
        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "long_chain_stress_test.json"
        )
        project = build_mod_project(load_workspace_json(path))
        for quest_id in ("ch2_recon", "ch3_intercept", "ch7_lab", "ch8_final"):
            quest = project.quests[quest_id]
            self.assertTrue(
                any(
                    project.dialogs[dialog_id].role == "turnin"
                    for dialog_id in quest.dialog_ids
                ),
                quest_id,
            )
            self.assertTrue(
                any(
                    "Вернуться" in stage.title_ru
                    for stage in quest.stages.values()
                ),
                quest_id,
            )
        side_task_id = next(
            quest_id
            for quest_id in project.quests
            if quest_id.startswith("major_pda_side")
        )
        self.assertFalse(project.quests[side_task_id].stages[0].target_alias)

    def test_english_fields_roundtrip_and_compile_fallback(self) -> None:
        workspace = make_default_workspace("en_mod")
        quest = workspace.quests[0]
        stage = quest.stages[0]
        phrase = quest.take_dialog.phrases[0]
        quest.title_en = "English title"
        quest.descr_en = "English quest description"
        stage.title_en = "English stage"
        stage.descr_en = "English stage description"
        phrase.text_en = "Do you have a job?"

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "en.json"
            save_workspace_json(workspace, path)
            loaded = load_workspace_json(path)

        self.assertEqual(loaded.quests[0].title_en, "English title")
        self.assertEqual(
            loaded.quests[0].descr_en, "English quest description"
        )
        self.assertEqual(
            loaded.quests[0].stages[0].title_en, "English stage"
        )
        self.assertEqual(
            loaded.quests[0].stages[0].descr_en,
            "English stage description",
        )
        self.assertEqual(
            loaded.quests[0].take_dialog.phrases[0].text_en,
            "Do you have a job?",
        )

        project = build_mod_project(workspace)
        built = project.quests["starter_quest"]
        self.assertEqual(built.title_en, "English title")
        self.assertEqual(built.descr_en, "English quest description")
        self.assertEqual(built.stages[0].title_en, "English stage")
        self.assertEqual(
            built.stages[0].descr_en, "English stage description"
        )
        self.assertEqual(
            project.dialogs["starter_quest_take"].phrases[0].text_en,
            "Do you have a job?",
        )

        # Пустые EN-поля сохраняются пустыми, без подмены русским текстом.
        fallback = make_default_workspace("ru_only_mod")
        built_fallback = build_mod_project(fallback).quests["starter_quest"]
        self.assertEqual(built_fallback.title_en, "")
        self.assertEqual(built_fallback.descr_en, "")
        self.assertEqual(built_fallback.stages[0].title_en, "")
        self.assertEqual(built_fallback.stages[0].descr_en, "")
        self.assertEqual(
            build_mod_project(fallback)
            .dialogs["starter_quest_take"]
            .phrases[0]
            .text_en,
            "",
        )

    def test_squad_death_wrapper_syncs_spawn_npc_item_target(self) -> None:
        workspace = make_default_workspace("sync_squad_mod")
        stage = workspace.quests[0].stages[0]
        stage.start_actions.append(
            {
                "type": "spawn_npc_item",
                "item_alias": "itm_pda_common",
                "target_alias": "bandit_squad",
                "count": 1,
            }
        )
        stage.transition_conditions.append(
            {
                "type": "squad_dead",
                "squad_id": "bandit_squad",
                "death_info": "bandits_dead",
            }
        )

        built = build_mod_project(workspace).quests["starter_quest"].stages[0]
        action = next(
            item
            for item in built.on_start_actions
            if isinstance(item, SpawnNpcItem)
        )
        self.assertEqual(action.target_alias, built.target_squad_id)
        self.assertNotEqual(action.target_alias, "bandit_squad")

    def test_long_chain_script_stays_under_luajit_local_limit(self) -> None:
        """Крупный проект не превышает лимит LuaJIT по ``local``."""
        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "long_chain_stress_test.json"
        )
        project = build_mod_project(load_workspace_json(path))

        with tempfile.TemporaryDirectory() as tmp:
            builder = ModBuilder(output_dir=Path(tmp), vanilla_root=None)
            try:
                self.assertTrue(builder.build_project(project, validate=False))
            finally:
                builder.close()
            script_path = (
                Path(tmp)
                / "long_chain_stress_test"
                / "gamedata"
                / "scripts"
                / "long_chain_stress_test_quests.script"
            )
            script = script_path.read_text(encoding="cp1251")
            luac = shutil.which("luac")
            luajit = shutil.which("luajit")
            if luac:
                checked = subprocess.run(
                    [luac, "-p", str(script_path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(checked.returncode, 0, checked.stderr)
            elif luajit:
                checked = subprocess.run(
                    [
                        luajit,
                        "-b",
                        str(script_path),
                        str(Path(tmp) / "checked.luac"),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(checked.returncode, 0, checked.stderr)

        for invalid in ("local function M.", "local M.", ":M."):
            self.assertNotIn(invalid, script)

        top_level_locals = re.findall(r"(?m)^local\s", script)
        self.assertLess(len(top_level_locals), 30)

        starts = [
            match.start()
            for match in re.finditer(
                r"(?m)^(?:local\s+)?function\s+", script
            )
        ]
        starts.append(len(script))
        for index in range(len(starts) - 1):
            block = script[starts[index] : starts[index + 1]]
            local_count = len(re.findall(r"(?m)^\s*local\s", block))
            self.assertLessEqual(
                local_count, 30, block.split("(", 1)[0].strip()
            )

        public_names = re.findall(
            r'(?m)^\t(?:task_functor|task_status_functor|xr_effects|dialogs)'
            r'\["[^"]+"\]\s*=\s*([A-Za-z_]\w*)$',
            script,
        )
        self.assertTrue(public_names)
        for name in public_names:
            self.assertRegex(
                script, rf"(?m)^function {re.escape(name)}\s*\("
            )
            self.assertNotRegex(
                script, rf"(?m)^local function {re.escape(name)}\s*\("
            )

    def test_embedded_vanilla_root_is_used_by_default_and_on_fallback(
        self,
    ) -> None:
        from qt_studio.core.compiler import build_mod_project

        root = get_default_vanilla_root()
        self.assertIsNotNone(root)
        assert root is not None
        self.assertTrue((root / "configs" / "system.ltx").is_file())

        project = build_mod_project(make_default_workspace("embedded_mod"))
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "embedded"
            builder = ModBuilder(output_dir=output, vanilla_root=None)
            try:
                self.assertEqual(builder.vanilla_root, root)
                self.assertTrue(builder.build_project(project, validate=False))
            finally:
                builder.close()
            system = (
                output
                / "embedded_mod"
                / "gamedata"
                / "configs"
                / "system.ltx"
            )
            self.assertTrue(system.is_file())
            text = system.read_text(encoding="cp1251")
            self.assertIn("dialogs_embedded_mod", text)

            fallback_output = Path(tmp) / "fallback"
            builder = ModBuilder(
                output_dir=fallback_output,
                vanilla_root=Path(tmp) / "missing_vanilla",
            )
            try:
                self.assertNotEqual(builder.vanilla_root, root)
                self.assertTrue(builder.build_project(project, validate=False))
                self.assertEqual(builder.vanilla_root, root)
            finally:
                builder.close()


class QtStudioWindowTests(unittest.TestCase):
    """Headless-проверка окна и вкладки кода."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_and_code_tab(self) -> None:
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            self.assertEqual(window.quest_count, 1)
            self.assertEqual(window.tabs.count(), 2)
            self.assertEqual(window.tabs.tabText(window.plus_index), "+")
            tab_texts = {window.tabs.tabText(i) for i in range(window.tabs.count())}
            for mode, text in (
                ("quests", "Квесты"),
                ("story", "Карта сюжета"),
                ("free_dialogs", "Свободные диалоги"),
                ("code", "Код (.py)"),
                ("build", "Сборка"),
            ):
                self.assertIn(mode, window.mode_buttons)
                self.assertEqual(window.mode_buttons[mode].text(), text)
                self.assertNotIn(text, tab_texts)
            self.assertEqual(len(window.mode_buttons), 5)
            self.assertNotIn("merge", window.mode_buttons)
            self.assertFalse(
                any(
                    "Слияние" in button.text()
                    for button in window.mode_buttons.values()
                )
            )

            window.select_code_tab()
            self.assertIs(window.stack.currentWidget(), window.code_page)
            self.assertTrue(window.mode_buttons["code"].isChecked())
            code = window.code_page.editor.toPlainText()
            self.assertIn("def create_project", code)
            self.assertIn("ModProject(", code)
            self.assertTrue(window.code_page.editor.isReadOnly())

            window.mode_buttons["build"].click()
            self.assertIs(window.stack.currentWidget(), window.build_page)
            self.assertTrue(window.mode_buttons["build"].isChecked())
            self.assertIs(window.build_page.workspace, window.workspace)
            self.assertIs(window.build_page, window.build_panel)

            window.tabs.tabBarClicked.emit(0)
            self.assertIs(window.stack.currentWidget(), window.quest_editor(0))
            self.assertTrue(window.mode_buttons["quests"].isChecked())
        finally:
            window.close()

    def test_stage_buttons_and_phrase_tree_widget(self) -> None:
        from qt_studio.ui.app import MainWindow
        from qt_studio.core.models import DialogDraft

        window = MainWindow()
        try:
            editor = window.quest_editor(0)
            editor.add_stage()
            self.assertEqual(len(editor.quest.stages), 2)
            added_title = editor.quest.stages[-1].title_ru
            editor.move_stage(-1)
            self.assertEqual(editor.quest.stages[0].title_ru, added_title)
        finally:
            window.close()

        from qt_studio.ui.widgets.phrase_tree import PhraseTreeWidget

        dialog = DialogDraft(id="widget_dialog")
        tree = PhraseTreeWidget()
        tree.set_dialog(dialog)
        tree.tree.setCurrentItem(tree.tree.topLevelItem(0))
        branch = tree.add_branch()
        self.assertIsNotNone(branch)
        self.assertEqual(len(dialog.phrases[0].children), 1)
        self.assertEqual(dialog.phrases[0].children[0].speaker, "npc")

    def test_phrase_tree_hides_rules_for_npc_and_shows_for_actor(self) -> None:
        """Блоки условий/действий видны только на реплике игрока."""
        from qt_studio.ui.widgets.phrase_tree import PhraseTreeWidget

        workspace = make_default_workspace("rules_visibility_mod")
        actor = PhraseNode(
            id="p_actor",
            speaker="actor",
            text_ru="Реплика игрока",
            conditions=[{"type": "has_info", "info": "actor_rule"}],
            actions=[{"type": "give_info", "info": "actor_rule"}],
        )
        npc = PhraseNode(id="p_npc", speaker="npc", text_ru="Ответ NPC")
        tree = PhraseTreeWidget(workspace=workspace)
        try:
            tree.set_phrases([actor, npc])
            tree.tree.setCurrentItem(tree.tree.topLevelItem(0))
            self.app.processEvents()
            self.assertFalse(tree.conditions_section.isHidden())
            self.assertFalse(tree.actions_section.isHidden())
            self.assertTrue(tree.npc_rules_hint.isHidden())

            tree.tree.setCurrentItem(tree.tree.topLevelItem(1))
            self.app.processEvents()
            self.assertTrue(tree.conditions_section.isHidden())
            self.assertTrue(tree.actions_section.isHidden())
            self.assertFalse(tree.npc_rules_hint.isHidden())
            self.assertIn("репликах игрока", tree.npc_rules_hint.text())
        finally:
            tree.deleteLater()

    def test_phrase_tree_moves_rules_when_speaker_switches_to_npc(
        self,
    ) -> None:
        """Смена speaker actor→npc переносит правила на родителя-игрока."""
        from qt_studio.ui.widgets.phrase_tree import PhraseTreeWidget

        workspace = make_default_workspace("speaker_switch_mod")
        child = PhraseNode(
            id="p_child",
            speaker="actor",
            text_ru="Станет ответом NPC",
            conditions=[{"type": "has_info", "info": "child_rule"}],
            actions=[{"type": "give_info", "info": "child_rule"}],
        )
        root = PhraseNode(
            id="p_root",
            speaker="actor",
            text_ru="Корень игрока",
            children=[child],
        )
        tree = PhraseTreeWidget(workspace=workspace)
        try:
            tree.set_phrases([root])
            tree.tree.setCurrentItem(tree.tree.topLevelItem(0).child(0))
            self.app.processEvents()
            self.assertTrue(tree.set_speaker("npc"))

            self.assertEqual(child.speaker, "npc")
            self.assertEqual(child.conditions, [])
            self.assertEqual(child.actions, [])
            self.assertIn(
                {"type": "has_info", "info": "child_rule"}, root.conditions
            )
            self.assertIn(
                {"type": "give_info", "info": "child_rule"}, root.actions
            )
            self.assertTrue(tree.conditions_section.isHidden())
            self.assertTrue(tree.actions_section.isHidden())
        finally:
            tree.deleteLater()

    def test_story_map_cards_visible_after_reopening_twice(self) -> None:
        """Повторный клик по «Карте сюжета» не прячет карточки."""
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            window.resize(1280, 820)
            window.show()
            self.app.processEvents()
            for _ in range(2):
                window.mode_buttons["story"].click()
                self.app.processEvents()
                window.mode_buttons["quests"].click()
                self.app.processEvents()
            window.mode_buttons["story"].click()
            self.app.processEvents()

            story_map = window.story_map
            self.assertGreaterEqual(story_map.card_count, 1)
            for card in story_map.card_items:
                self.assertTrue(card.isVisible(), card.quest.id)
        finally:
            window.is_dirty = False
            window.close()

    def test_phrase_tree_switches_phrases_with_many_actions(self) -> None:
        """Переключение реплик с 6+ действиями создаёт все строки без ошибок."""
        from qt_studio.ui.widgets.phrase_tree import PhraseTreeWidget

        workspace = make_default_workspace("phrase_actions_mod")
        actions = [
            {"type": "give_info", "info": f"phrase_info_{index}"}
            for index in range(8)
        ]
        first = PhraseNode(
            id="p_many_0",
            speaker="actor",
            text_ru="Первая реплика",
            actions=[dict(item) for item in actions],
        )
        second = PhraseNode(
            id="p_many_1",
            speaker="npc",
            text_ru="Вторая реплика",
            actions=[dict(item) for item in actions],
        )
        tree = PhraseTreeWidget(workspace=workspace)
        try:
            tree.set_phrases([first, second])
            self.app.processEvents()
            for row_index in (1, 0, 1):
                tree.tree.setCurrentItem(
                    tree.tree.topLevelItem(row_index)
                )
                self.app.processEvents()
                self.assertEqual(tree.actions.row_count(), 8)
                self.assertTrue(tree.actions.updatesEnabled())
                self.assertTrue(tree.conditions.updatesEnabled())
            self.assertEqual(
                [row.data()["info"] for row in tree.actions._rows],
                [f"phrase_info_{index}" for index in range(8)],
            )
        finally:
            tree.deleteLater()

    def test_main_window_phrase_switch_is_fast_and_silent(self) -> None:
        """Переключение 8-действенных реплик в MainWindow < 40 мс без changed."""
        import time
        from unittest.mock import patch

        from PySide6.QtWidgets import QComboBox

        from qt_studio.core.models import PhraseNode
        from qt_studio.ui.app import MainWindow
        from qt_studio.ui.widgets.rule_rows import (
            PaletteComboBox,
            QuestComboBox,
        )

        project = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "long_chain_stress_test.json"
        )
        workspace = load_workspace_json(project)

        def make_actions(prefix: str) -> list[dict]:
            return [
                {
                    "type": "start_next_quest",
                    "target_quest_id": "ch8_final",
                    "link_role": "main_next",
                },
                {"type": "give_item", "item_alias": "medkit", "count": 2},
                {"type": "give_info", "info": f"{prefix}_info"},
                {
                    "type": "spawn_squad",
                    "squad_alias": "army_sim_squad_advanced",
                    "smart_alias": "esc_smart_terrain_2_12",
                },
                {"type": "give_money", "amount": 1000},
                {
                    "type": "take_item",
                    "item_alias": "itm_pda_common",
                    "count": 1,
                },
                {"type": "remove_info", "info": f"{prefix}_old"},
                {
                    "type": "clear_smart",
                    "smart_alias": "esc_smart_terrain_2_12",
                    "faction": "army",
                },
            ]

        host_quest = next(
            quest
            for quest in workspace.quests
            if any(stage.dialogs for stage in quest.stages)
        )
        stage_index = next(
            index
            for index, stage in enumerate(host_quest.stages)
            if stage.dialogs
        )
        dialog = host_quest.stages[stage_index].dialogs[0]
        first = PhraseNode(
            id="bench_a",
            speaker="actor",
            text_ru="Реплика A",
            actions=make_actions("bench_a"),
        )
        second = PhraseNode(
            id="bench_b",
            speaker="npc",
            text_ru="Реплика B",
            actions=make_actions("bench_b"),
        )
        dialog.phrases = [first, second]

        window = MainWindow()
        try:
            window.set_workspace(workspace)
            window.resize(1440, 900)
            window.show()
            self.app.processEvents()
            editor_index = workspace.quests.index(host_quest)
            editor = window.quest_editor(editor_index)
            editor.block_list.setCurrentRow(
                editor.row_for_stage(stage_index)
            )
            self.app.processEvents()
            form = editor._stage_form
            self.assertIsNotNone(form)
            assert form is not None
            tree = form._dialog_trees[0]
            item_a = tree.tree.topLevelItem(0)
            item_b = tree.tree.topLevelItem(1)
            self.assertEqual(tree.actions.row_count(), 8)
            self.assertEqual(len(tree.conditions._rows), 0)
            lazy_combos = [
                combo
                for combo in tree.findChildren(QComboBox)
                if isinstance(combo, (PaletteComboBox, QuestComboBox))
            ]
            self.assertTrue(lazy_combos)
            self.assertTrue(
                all(combo._completer is None for combo in lazy_combos)
            )

            emitted = []
            tree.changed.connect(lambda: emitted.append(True))

            # Прогрев: строки действий создаются один раз.
            tree.tree.setCurrentItem(item_b)
            self.app.processEvents()
            tree.tree.setCurrentItem(item_a)
            self.app.processEvents()
            row_ids = [id(row) for row in tree.actions._rows]

            with patch.object(window, "mark_dirty") as mark_dirty, patch.object(
                window, "refresh_code"
            ) as refresh_code, patch.object(
                window.story_page, "refresh"
            ) as story_refresh:
                timings: list[float] = []
                for index in range(20):
                    target = item_b if index % 2 == 0 else item_a
                    started = time.perf_counter()
                    tree.tree.setCurrentItem(target)
                    self.app.processEvents()
                    timings.append((time.perf_counter() - started) * 1000)

            average = sum(timings) / len(timings)
            self.assertLess(
                average,
                40.0,
                f"переключение реплик слишком медленное: {average:.2f} мс",
            )
            self.assertEqual(emitted, [])
            mark_dirty.assert_not_called()
            refresh_code.assert_not_called()
            story_refresh.assert_not_called()
            self.assertEqual(
                [id(row) for row in tree.actions._rows], row_ids
            )
            self.assertEqual(tree.actions.row_count(), 8)
            self.assertEqual(
                [row.data()["type"] for row in tree.actions._rows],
                [item["type"] for item in first.actions],
            )
            self.assertEqual(
                tree.actions.items()[2]["info"], "bench_a_info"
            )
            tree.tree.setCurrentItem(item_b)
            self.app.processEvents()
            self.assertEqual(
                tree.actions.items()[2]["info"], "bench_b_info"
            )
        finally:
            window.is_dirty = False
            window.close()

    def test_rule_rows_fit_center_scroll_without_hscrollbar(self) -> None:
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            window.resize(1440, 900)
            window.show()
            self.app.processEvents()
            editor = window.quest_editor(0)
            scroll = editor.scroll

            def assert_fits(label: str) -> None:
                self.app.processEvents()
                self.assertIsNotNone(scroll.widget())
                assert scroll.widget() is not None
                self.assertLessEqual(
                    scroll.widget().width(),
                    scroll.viewport().width(),
                    label,
                )
                self.assertFalse(
                    scroll.horizontalScrollBar().isVisible(), label
                )

            editor.block_list.setCurrentRow(0)
            self.app.processEvents()
            settings = editor._form
            settings.on_init_actions.add_row(
                {
                    "type": "clear_smart",
                    "smart_alias": "zat_b7",
                    "faction": "army",
                    "keep_story_ids": "squad_one,squad_two",
                    "allow_giver_smart": True,
                }
            )
            bridge_row = settings.on_init_actions.add_row(
                {
                    "type": "start_next_quest",
                    "target_quest_id": editor.quest.id,
                    "add_bridge_stage": True,
                    "bridge_title": "Подготовить снаряжение",
                    "bridge_descr": "Соберите вещи перед походом.",
                }
            )
            bridge_row._bridge_check.setChecked(True)
            assert_fits("settings")

            editor.block_list.setCurrentRow(1)
            assert_fits("take dialog")

            editor.block_list.setCurrentRow(2)
            self.app.processEvents()
            stage_form = editor._stage_form
            self.assertIsNotNone(stage_form)
            assert stage_form is not None
            stage_form.start_actions.add_row(
                {
                    "type": "clear_smart",
                    "smart_alias": "zat_b7",
                    "faction": "army",
                }
            )
            stage_bridge = stage_form.start_actions.add_row(
                {
                    "type": "start_next_quest",
                    "target_quest_id": editor.quest.id,
                    "add_bridge_stage": True,
                }
            )
            stage_bridge._bridge_check.setChecked(True)
            if stage_form._dialog_trees:
                tree = stage_form._dialog_trees[0]
                tree.tree.setCurrentItem(tree.tree.topLevelItem(0))
                tree.actions.add_row(
                    {
                        "type": "clear_smart",
                        "smart_alias": "zat_b7",
                        "faction": "army",
                    }
                )
            assert_fits("stage and dialog")
        finally:
            window.is_dirty = False
            window.close()

    def test_wheel_guard_blocks_closed_combo_and_spin(self) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox

        from qt_studio.ui.theme import install_wheel_guard

        install_wheel_guard(self.app)

        def wheel_event() -> QWheelEvent:
            return QWheelEvent(
                QPointF(1, 1),
                QPointF(1, 1),
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.NoButton,
                Qt.NoModifier,
                Qt.NoScrollPhase,
                False,
            )

        combo = QComboBox()
        combo.addItems(["a", "b"])
        combo.setCurrentIndex(0)
        QApplication.sendEvent(combo, wheel_event())
        self.assertEqual(combo.currentIndex(), 0)

        spin = QSpinBox()
        spin.setRange(0, 10)
        spin.setValue(5)
        QApplication.sendEvent(spin, wheel_event())
        self.assertEqual(spin.value(), 5)

    def test_remove_current_stage_dialog(self) -> None:
        from qt_studio.ui.widgets.forms import StageForm

        stage = StageDraft(
            id="s1",
            dialogs=[DialogDraft(id="d1"), DialogDraft(id="d2")],
        )
        form = StageForm(stage)
        form.dialog_tabs.setCurrentIndex(0)
        form.remove_dialog()
        self.assertEqual([dialog.id for dialog in stage.dialogs], ["d2"])
        self.assertEqual(form.dialog_tabs.count(), 1)
        form.remove_dialog()
        self.assertEqual(stage.dialogs, [])


    def test_palette_combo_keeps_cursor_during_manual_typing(self) -> None:
        """Ручной набор не должен инвертироваться сбросом курсора в 0."""
        from PySide6.QtTest import QTest

        from qt_studio.ui.widgets.rule_rows import (
            PaletteComboBox,
            QuestComboBox,
        )

        workspace = make_default_workspace("cursor_mod")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        combos = (
            PaletteComboBox("npcs", workspace),
            QuestComboBox(workspace),
        )
        for combo in combos:
            try:
                combo.resize(260, 30)
                combo.show()
                self.app.processEvents()
                editor = combo.lineEdit()
                self.assertIsNotNone(editor)
                editor.setFocus()
                editor.clear()
                editor.setCursorPosition(0)
                QTest.keyClicks(editor, "abc")
                self.app.processEvents()
                self.assertEqual(editor.text(), "abc")
                self.assertEqual(editor.cursorPosition(), 3)
            finally:
                combo.hide()
                combo.deleteLater()

    def test_start_next_quest_lists_other_quests_and_has_two_rows(self) -> None:
        """Список целей исключает текущий квест; виджеты не накладываются."""
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit

        from qt_studio.ui.widgets.rule_rows import ActionRuleRow, QuestComboBox

        workspace = make_default_workspace("next_quest_mod")
        first = workspace.quests[0]
        first.id = "quest_a"
        first.title_ru = "Первый квест"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_b"

        row = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            row.set_data({"type": "start_next_quest"})
            row.resize(900, 200)
            row.show()
            self.app.processEvents()

            editor = row._editors["start_next_quest.target_quest_id"]
            self.assertIsInstance(editor, QuestComboBox)
            self.assertIn(
                "Выберите следующий квест проекта",
                editor.lineEdit().placeholderText(),
            )
            labels = [
                editor.itemText(index) for index in range(editor.count())
            ]
            values = [
                editor.itemData(index) for index in range(editor.count())
            ]
            self.assertIn("Второй квест — quest_b", labels)
            self.assertNotIn("quest_a", values)

            target_pos = editor.mapTo(row, QPoint(0, 0))
            remove_pos = row.remove_button.mapTo(row, QPoint(0, 0))
            self.assertLessEqual(
                target_pos.x() + editor.width(), remove_pos.x()
            )

            role = row._editors["start_next_quest.link_role"]
            role_pos = role.mapTo(row, QPoint(0, 0))
            check_pos = row._bridge_check.mapTo(row, QPoint(0, 0))
            self.assertGreater(role_pos.y(), target_pos.y())
            self.assertGreater(check_pos.y(), role_pos.y())
            self.assertGreaterEqual(role.width(), 220)
            self.assertEqual(
                row._bridge_check.text(),
                "Промежуточный этап-связка",
            )
            self.assertGreaterEqual(
                row._bridge_check.width(),
                row._bridge_check.sizeHint().width(),
            )

            page = row._pages["start_next_quest"]
            page_widgets = []
            for widget_type in (QComboBox, QCheckBox, QLabel, QLineEdit):
                for widget in page.findChildren(widget_type):
                    if not widget.isVisible():
                        continue
                    if isinstance(widget, QLineEdit) and isinstance(
                        widget.parentWidget(), QComboBox
                    ):
                        continue  # внутренний редактор самого комбобокса
                    point = widget.mapTo(page, QPoint(0, 0))
                    page_widgets.append(
                        (
                            point.x(),
                            point.y(),
                            widget.width(),
                            widget.height(),
                        )
                    )
            for index, first_rect in enumerate(page_widgets):
                for second_rect in page_widgets[index + 1:]:
                    overlaps = (
                        first_rect[0] < second_rect[0] + second_rect[2]
                        and second_rect[0] < first_rect[0] + first_rect[2]
                        and first_rect[1] < second_rect[1] + second_rect[3]
                        and second_rect[1] < first_rect[1] + first_rect[3]
                    )
                    self.assertFalse(overlaps, (first_rect, second_rect))

            row.set_data({"type": "complete_task"})
            self.app.processEvents()
            type_pos = row.type_combo.mapTo(row, QPoint(0, 0))
            self.assertLessEqual(type_pos.x(), 24)
        finally:
            row.hide()
            row.deleteLater()

    def test_clear_smart_page_has_readable_vertical_layout(self) -> None:
        """Тип действия не обрезан, поля clear_smart идут строками и подписаны."""
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import (
            QCheckBox,
            QComboBox,
            QLabel,
            QLineEdit,
            QWidget,
        )

        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            PaletteComboBox,
        )

        workspace = make_default_workspace("clear_smart_layout_mod")
        workspace.quests[0].id = "quest_a"
        row = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            row.set_data(
                {
                    "type": "clear_smart",
                    "smart_alias": "esc_smart_terrain_2_12",
                    "faction": "",
                }
            )
            row.resize(1000, 220)
            row.show()
            self.app.processEvents()

            self.assertGreaterEqual(row.type_combo.width(), 220)
            self.assertGreaterEqual(
                row.type_combo.view().minimumWidth(), 340
            )

            page = row._pages["clear_smart"]
            smart = row._editors["clear_smart.smart_alias"]
            faction = row._editors["clear_smart.faction"]
            story_ids = row._editors["clear_smart.keep_story_ids"]
            giver = row._editors["clear_smart.allow_giver_smart"]

            self.assertIsInstance(smart, PaletteComboBox)
            self.assertGreaterEqual(smart.width(), 220)
            self.assertGreaterEqual(smart.height(), 30)

            self.assertIsInstance(faction, PaletteComboBox)
            self.assertGreaterEqual(faction.width(), 220)
            self.assertIn(
                "Все отряды", faction.lineEdit().placeholderText()
            )
            self.assertIn("bandit", faction.lineEdit().placeholderText())
            self.assertIn("все отряды", faction.toolTip())

            self.assertIsInstance(story_ids, QLineEdit)
            self.assertGreaterEqual(story_ids.width(), 220)
            self.assertIn(
                "esc_2_12_stalker_wolf", story_ids.placeholderText()
            )
            self.assertIn("нельзя удалять", story_ids.toolTip())

            self.assertIsInstance(giver, QCheckBox)
            self.assertIn(
                "домашнего смарта квестодателя", giver.text()
            )
            self.assertIn("защищает", giver.toolTip())
            self.assertGreaterEqual(
                giver.width(), giver.sizeHint().width()
            )

            smart_pos = smart.mapTo(page, QPoint(0, 0))
            faction_pos = faction.mapTo(page, QPoint(0, 0))
            story_pos = story_ids.mapTo(page, QPoint(0, 0))
            giver_pos = giver.mapTo(page, QPoint(0, 0))
            self.assertGreater(faction_pos.y(), smart_pos.y())
            self.assertGreater(story_pos.y(), faction_pos.y())
            self.assertGreater(giver_pos.y(), story_pos.y())

            for widget in page.findChildren(QWidget):
                if not widget.isVisible():
                    continue
                if isinstance(widget, QLineEdit) and isinstance(
                    widget.parentWidget(), QComboBox
                ):
                    continue  # внутренний редактор комбобокса
                self.assertGreaterEqual(widget.width(), 40, widget)
                if isinstance(widget, QLabel):
                    self.assertTrue(widget.text().strip(), widget)
        finally:
            row.hide()
            row.deleteLater()

    def test_multiparam_pages_have_tooltips_and_stay_readable(self) -> None:
        """Многопараметровые правила: тултипы у подписей/полей и ширина >=45."""
        from PySide6.QtWidgets import (
            QAbstractSpinBox,
            QCheckBox,
            QComboBox,
            QLabel,
            QLineEdit,
            QSpinBox,
            QWidget,
        )

        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            ConditionRuleRow,
            STAGE_CONDITION_TYPES,
        )

        workspace = make_default_workspace("multiparam_layout_mod")
        workspace.quests[0].id = "quest_a"
        cases = (
            (ActionRuleRow, "clear_smart"),
            (ActionRuleRow, "spawn_squad"),
            (ActionRuleRow, "spawn_npc_item"),
            (ActionRuleRow, "start_next_quest"),
            (ConditionRuleRow, "warfare_capture"),
        )
        for row_class, type_name in cases:
            kwargs = {"workspace": workspace, "task_id": "quest_a"}
            if row_class is ConditionRuleRow:
                kwargs["types"] = STAGE_CONDITION_TYPES
            row = row_class(**kwargs)
            try:
                row.set_data({"type": type_name})
                row.resize(1000, 320)
                row.show()
                self.app.processEvents()
                page = row._pages[type_name]
                visible = [
                    widget
                    for widget in page.findChildren(QWidget)
                    if widget.isVisible()
                ]
                labels = [
                    widget for widget in visible if isinstance(widget, QLabel)
                ]
                self.assertTrue(labels, type_name)
                for label in labels:
                    self.assertTrue(label.text().strip(), type_name)
                    self.assertTrue(label.toolTip().strip(), type_name)
                for widget in visible:
                    if isinstance(widget, QLineEdit) and isinstance(
                        widget.parentWidget(), (QComboBox, QAbstractSpinBox)
                    ):
                        continue  # внутренний редактор комбобокса/спинбокса
                    self.assertGreaterEqual(
                        widget.width(), 45, (type_name, widget)
                    )
                    if isinstance(
                        widget,
                        (QLineEdit, QSpinBox, QCheckBox, QComboBox),
                    ):
                        self.assertTrue(
                            widget.toolTip().strip(),
                            (type_name, widget),
                        )
            finally:
                row.hide()
                row.deleteLater()

    def test_actions_compact_cards_and_no_take_item_duplicate(self) -> None:
        """Нет дубля «Отнять предмет», set_target вертикален, карточки компактны."""
        from PySide6.QtCore import QPoint

        from qt_studio.ui.widgets.rule_rows import ActionRuleRow

        workspace = make_default_workspace("compact_cards_mod")
        workspace.quests[0].id = "quest_a"
        row = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            labels = [
                row.type_combo.itemText(index)
                for index in range(row.type_combo.count())
            ]
            self.assertIn("Забрать предмет", labels)
            self.assertNotIn("Отнять предмет", labels)
            self.assertEqual(
                [row.type_combo.itemData(index) for index in range(row.type_combo.count())]
                .count("remove_item"),
                1,
            )
            self.assertNotIn(
                "take_item",
                [
                    row.type_combo.itemData(index)
                    for index in range(row.type_combo.count())
                ],
            )

            row.set_data(
                {
                    "type": "take_item",
                    "item_alias": "itm_pda_common",
                    "count": 1,
                }
            )
            # Старый ключ по-прежнему загружается и сохраняется без потерь.
            self.assertEqual(row.to_item()["type"], "take_item")

            row.set_data({"type": "set_target"})
            row.resize(900, 240)
            row.show()
            self.app.processEvents()
            squad = row._editors["set_target.squad_alias"]
            smart = row._editors["set_target.smart_alias"]
            squad_pos = squad.mapTo(row, QPoint(0, 0))
            smart_pos = smart.mapTo(row, QPoint(0, 0))
            self.assertGreater(smart_pos.y(), squad_pos.y())
        finally:
            row.hide()
            row.deleteLater()

        heights = {}
        for type_name in ("give_money", "give_info", "clear_smart"):
            single = ActionRuleRow(workspace=workspace, task_id="quest_a")
            try:
                single.set_data({"type": type_name})
                single.resize(900, 320)
                single.show()
                self.app.processEvents()
                heights[type_name] = single.sizeHint().height()
            finally:
                single.hide()
                single.deleteLater()
        self.assertLess(heights["give_money"], heights["clear_smart"])
        self.assertLess(heights["give_info"], heights["clear_smart"])
        self.assertGreater(
            heights["clear_smart"] - heights["give_money"], 60
        )

    def test_rule_rows_create_type_pages_lazily(self) -> None:
        """Страницы типов создаются только при первом обращении."""
        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            ConditionRuleRow,
        )

        workspace = make_default_workspace("lazy_pages_mod")
        workspace.quests[0].id = "quest_a"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_b"

        action = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            self.assertEqual(action.stack.count(), 0)
            action.set_item(
                {
                    "type": "give_item",
                    "item_alias": "itm_pda_common",
                    "count": 2,
                }
            )
            self.assertEqual(action.stack.count(), 1)
            self.assertIn("give_item.item_alias", action._editors)
            item = action.to_item()
            self.assertEqual(item["type"], "give_item")
            self.assertEqual(item["item_alias"], "itm_pda_common")

            action.type_combo.setCurrentIndex(
                action.type_combo.findData("start_next_quest")
            )
            self.assertEqual(action.stack.count(), 2)
            self.assertIn(
                "start_next_quest.target_quest_id", action._editors
            )
            self.assertEqual(action.to_item()["type"], "start_next_quest")

            action.type_combo.setCurrentIndex(
                action.type_combo.findData("spawn_squad")
            )
            self.assertEqual(action.stack.count(), 3)
            action.set_item(
                {
                    "type": "spawn_squad",
                    "squad_alias": "army_sim_squad_advanced",
                    "smart_alias": "esc_smart_terrain_2_12",
                    "mode": "warfare",
                }
            )
            item = action.to_item()
            self.assertEqual(item["type"], "spawn_squad")
            self.assertEqual(
                item["squad_alias"], "army_sim_squad_advanced"
            )
            self.assertEqual(
                item["smart_alias"], "esc_smart_terrain_2_12"
            )
        finally:
            action.deleteLater()

        condition = ConditionRuleRow(workspace=workspace)
        try:
            self.assertEqual(condition.stack.count(), 0)
            condition.set_item(
                {"type": "has_info", "info": "lazy_pages_info"}
            )
            self.assertEqual(condition.stack.count(), 1)
            self.assertEqual(
                condition.to_item()["info"], "lazy_pages_info"
            )
            condition.type_combo.setCurrentIndex(
                condition.type_combo.findData("has_item")
            )
            self.assertEqual(condition.stack.count(), 2)
            condition.set_item(
                {
                    "type": "has_item",
                    "item_alias": "itm_pda_common",
                    "count": 1,
                }
            )
            item = condition.to_item()
            self.assertEqual(item["type"], "has_item")
            self.assertEqual(item["item_alias"], "itm_pda_common")
        finally:
            condition.deleteLater()

    def test_import_py_uses_overlay_and_dirty_switch_warns(self) -> None:
        """Импорт .py идёт под BusyOverlay, смена проекта спрашивает правки."""
        from unittest.mock import patch

        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            workspace = make_default_workspace("import_busy_mod")
            overlay = window._busy_overlay
            with patch(
                "qt_studio.ui.app.import_python_script",
                return_value=workspace,
            ), patch.object(overlay, "start") as start_mock, patch.object(
                overlay, "advance"
            ) as advance_mock, patch.object(
                overlay, "stop"
            ) as stop_mock:
                self.assertTrue(window.import_py_project("fake.py"))
                start_mock.assert_called_once()
                self.assertEqual(
                    [call.args[0] for call in advance_mock.call_args_list],
                    [15, 45, 75, 100],
                )
                stop_mock.assert_called_once()

            window.is_dirty = True
            with patch.object(
                window, "_confirm_discard_unsaved", return_value=False
            ) as confirm:
                self.assertFalse(window.open_project_from("ignored.json"))
                confirm.assert_called_once()

            with patch.object(
                window, "_confirm_discard_unsaved", return_value=False
            ) as confirm:
                window.new_project()
                confirm.assert_called_once()
            self.assertEqual(window.screen_stack.currentIndex(), 1)
        finally:
            window.is_dirty = False
            window.close()


class RightPanelAndPersistenceTests(unittest.TestCase):
    """Поиск по БД, палитра, инфопоршни, JSON и сборка gamedata."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_database_search_and_palette_add(self) -> None:
        from qt_studio.ui.widgets.db_search import DatabaseSearchWidget
        from qt_studio.ui.widgets.palette_panel import PalettePanel

        workspace = make_default_workspace("search_mod")
        search = DatabaseSearchWidget(workspace)
        palette = PalettePanel(workspace)
        queries = ("ак", "кордон", "волк", "оружие")
        try:
            self.assertIsNotNone(search.db)
            for query in queries:
                results = search.search(query)
                self.assertTrue(
                    results, f"Поиск «{query}» не нашёл ни одного ассета"
                )
                self.assertGreater(search.results_list.count(), 0)
                self.assertIn("score", results[0])
                self.assertGreaterEqual(int(results[0]["score"]), 0)

            self.assertTrue(search.add_result_to_palette(0))
            total = sum(len(items) for items in workspace.palette.values())
            self.assertGreaterEqual(total, 1)
            palette.refresh()
            self.assertEqual(
                total, sum(widget.count() for widget in palette.lists.values())
            )
        finally:
            search.close()

    def test_category_filter_returns_only_selected_entity_type(self) -> None:
        from qt_studio.ui.widgets.db_search import DatabaseSearchWidget

        workspace = make_default_workspace("filter_mod")
        search = DatabaseSearchWidget(workspace)
        checks = [
            ("smarts", "smart"),
            ("squads", "squad"),
            ("items", "item"),
            ("npcs", "npc"),
            ("factions", "faction"),
        ]
        try:
            self.assertEqual(search.category_combo.count(), 6)
            self.assertEqual(search.category_combo.currentData(), "all")
            for code, entity_type in checks:
                index = search.category_combo.findData(code)
                self.assertGreaterEqual(index, 0)
                search.category_combo.setCurrentIndex(index)
                self.assertEqual(search._category_type(), code)
                self.assertTrue(
                    search._results, f"Категория «{code}» пуста"
                )
                self.assertLessEqual(len(search._results), 50)
                self.assertEqual(
                    search.results_list.count(), len(search._results)
                )
                self.assertTrue(
                    all(
                        row.get("entity_type") == entity_type
                        for row in search._results
                    ),
                    f"В «{code}» попали чужие объекты",
                )

            search.category_combo.setCurrentIndex(
                search.category_combo.findData("all")
            )
            self.assertTrue(search._results)
            self.assertLessEqual(len(search._results), 50)
        finally:
            search.close()

    def test_db_results_render_as_cards(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel, QListWidget

        from qt_studio.ui.widgets.db_search import DatabaseSearchWidget

        workspace = make_default_workspace("cards_mod")
        search = DatabaseSearchWidget(workspace)
        try:
            results = search.search("волк")
            self.assertTrue(results)
            self.assertIsInstance(search.results_list, QListWidget)
            self.assertEqual(
                search.results_list.horizontalScrollBarPolicy(),
                Qt.ScrollBarAlwaysOff,
            )
            self.assertGreater(search.results_list.count(), 0)

            item = search.results_list.item(0)
            card = search.results_list.itemWidget(item)
            self.assertIsNotNone(card)
            self.assertGreater(item.sizeHint().height(), 0)
            title = card.findChild(QLabel, "dbCardTitle")
            subtitle = card.findChild(QLabel, "dbCardId")
            self.assertIsNotNone(title)
            self.assertIsNotNone(subtitle)
            self.assertIn("ID:", card.toolTip())

            button = card.add_button
            self.assertEqual(button.text(), "+")
            self.assertEqual(button.objectName(), "iconActionBtn")
            self.assertEqual(button.width(), 44)
            self.assertEqual(button.height(), 32)
        finally:
            search.close()

    def test_search_button_click_and_return_key(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from qt_studio.ui.widgets.db_search import DatabaseSearchWidget

        workspace = make_default_workspace("gui_search_mod")
        search = DatabaseSearchWidget(workspace)
        try:
            search.search_edit.setText("волк")
            search.find_button.click()
            self.assertGreater(search.results_list.count(), 0)
            self.assertTrue(search._results)

            search.search_edit.clear()
            search.search_edit.setText("кордон")
            QTest.keyClick(search.search_edit, Qt.Key_Return)
            self.assertGreater(search.results_list.count(), 0)
            self.assertTrue(search._results)
        finally:
            search.close()

    def test_palette_removal_syncs_db_table_button(self) -> None:
        from qt_studio.ui.widgets.right_panel import RightStudioPanel

        workspace = make_default_workspace("sync_palette_mod")
        panel = RightStudioPanel(workspace)
        try:
            results = panel.db_search.search("волк")
            self.assertTrue(results)
            row = results[0]
            category = panel.db_search._palette_category(row)
            self.assertIsNotNone(category)

            self.assertTrue(panel.db_search.add_result_to_palette(0))
            button = panel.db_search._card_button(0)
            self.assertIsNotNone(button)
            self.assertEqual(button.text(), "ОК")
            self.assertFalse(button.isEnabled())

            self.assertTrue(
                panel.palette_panel.remove_palette_item(category, 0)
            )
            self.assertEqual(button.text(), "+")
            self.assertTrue(button.isEnabled())
        finally:
            panel.close_databases()

    def test_right_panel_has_only_database_and_palette_tabs(self) -> None:
        from qt_studio.ui.widgets.right_panel import RightStudioPanel

        workspace = make_default_workspace("right_mod")
        panel = RightStudioPanel(workspace)
        try:
            self.assertEqual(panel.stack.count(), 2)
            self.assertEqual(
                [panel.db_button.text(), panel.palette_button.text()],
                ["База данных", "Палитра"],
            )
            self.assertFalse(hasattr(panel, "build_button"))
            self.assertFalse(hasattr(panel, "build_page"))
            self.assertFalse(hasattr(panel, "build_panel"))

            self.assertEqual(panel.current_mode, panel.MODE_DB)
            self.assertIs(panel.stack.currentWidget(), panel.db_page)
            self.assertTrue(panel.db_button.isChecked())

            panel.palette_button.click()
            self.assertEqual(panel.current_mode, panel.MODE_PALETTE)
            self.assertIs(panel.stack.currentWidget(), panel.palette_page)
            self.assertTrue(panel.palette_button.isChecked())
            self.assertFalse(panel.db_button.isChecked())

            panel.db_button.click()
            self.assertEqual(panel.current_mode, panel.MODE_DB)
            self.assertIs(panel.stack.currentWidget(), panel.db_page)

            panel.show_resources()
            self.assertEqual(panel.current_mode, panel.MODE_DB)
        finally:
            panel.close_databases()

    def test_main_window_build_mode_opens_fullscreen_panel(self) -> None:
        from qt_studio.ui.app import MainWindow
        from qt_studio.ui.widgets.build_panel import BuildPanel

        window = MainWindow()
        try:
            actions = [
                action.text()
                for menu in window.menuBar().actions()
                for action in (menu.menu().actions() if menu.menu() else [])
            ]
            self.assertIn("Сборка и проверка", actions)
            self.assertIn("build", window.mode_buttons)
            self.assertEqual(window.mode_buttons["build"].text(), "Сборка")

            window.show_build_panel()
            self.assertIs(window.stack.currentWidget(), window.build_page)
            self.assertIsInstance(window.build_page, BuildPanel)
            self.assertTrue(window.mode_buttons["build"].isChecked())
            self.assertIs(window.build_page.workspace, window.workspace)
            self.assertIs(
                window.build_page.project_path, window.current_project_path
            )
        finally:
            window.close()

    def test_palette_combo_populates_and_returns_clean_id(self) -> None:
        from qt_studio.ui.widgets.forms import SettingsForm, StageForm
        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            ConditionRuleRow,
            PaletteComboBox,
        )

        workspace = make_default_workspace("combo_mod")
        workspace.add_to_palette(
            "npcs", "esc_2_12_stalker_wolf", "Волк"
        )
        workspace.add_to_palette("items", "itm_pda_common", "ПДА")
        workspace.add_to_palette("squads", "bandit_squad", "Бандиты")
        workspace.add_info_portion("combo_started")

        form = SettingsForm(workspace.quests[0], workspace=workspace)
        try:
            self.assertIsInstance(form.giver_edit, PaletteComboBox)
            giver_texts = [
                form.giver_edit.itemText(index)
                for index in range(form.giver_edit.count())
            ]
            self.assertIn(
                "Волк — esc_2_12_stalker_wolf", giver_texts
            )
            index = form.giver_edit.findData("esc_2_12_stalker_wolf")
            form.giver_edit.setCurrentIndex(index)
            self.assertEqual(
                form.giver_edit.get_value(), "esc_2_12_stalker_wolf"
            )

            # Обновление списка не сбрасывает выбранное значение.
            workspace.add_to_palette(
                "npcs", "esc_3_16_military_trader", "Торговец"
            )
            form.giver_edit.refresh_items()
            self.assertEqual(
                form.giver_edit.get_value(), "esc_2_12_stalker_wolf"
            )
            self.assertIn(
                "Торговец — esc_3_16_military_trader",
                [
                    form.giver_edit.itemText(i)
                    for i in range(form.giver_edit.count())
                ],
            )

            item_texts = [
                form.item_edit.itemText(index)
                for index in range(form.item_edit.count())
            ]
            self.assertIn("ПДА — itm_pda_common", item_texts)
        finally:
            form.deleteLater()

        stage_form = StageForm(
            workspace.quests[0].stages[0], workspace=workspace
        )
        try:
            target_texts = [
                stage_form.target_edit.itemText(index)
                for index in range(stage_form.target_edit.count())
            ]
            self.assertIn("Бандиты — bandit_squad", target_texts)
            self.assertIn("Волк — esc_2_12_stalker_wolf", target_texts)
        finally:
            stage_form.deleteLater()

        condition = ConditionRuleRow(workspace=workspace)
        condition.set_data({"type": "has_info", "info": "combo_started"})
        self.assertIn(
            "combo_started",
            [
                condition._editors["has_info.info"].itemText(i)
                for i in range(condition._editors["has_info.info"].count())
            ],
        )
        self.assertEqual(
            condition.data()["info"], "combo_started"
        )

        action = ActionRuleRow(workspace=workspace)
        action.set_data(
            {"type": "give_item", "item_alias": "itm_pda_common", "count": 1}
        )
        item_editor = action._editors["give_item.item_alias"]
        self.assertIn(
            "ПДА — itm_pda_common",
            [item_editor.itemText(i) for i in range(item_editor.count())],
        )
        self.assertEqual(
            action.data()["item_alias"], "itm_pda_common"
        )

    def test_action_rule_row_quest_dropdown_selects_target(self) -> None:
        from qt_studio.ui.widgets.rule_rows import ActionRuleRow, QuestComboBox

        workspace = make_default_workspace("quest_combo_mod")
        workspace.quests[0].id = "quest_a"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_b"

        default_row = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            self.assertEqual(default_row.data()["task_id"], "quest_a")
            editor = default_row._editors["give_task.task_id"]
            self.assertIsInstance(editor, QuestComboBox)
            self.assertEqual(editor.findData("quest_b") >= 0, True)
            self.assertIn(
                "Второй квест — quest_b",
                [editor.itemText(i) for i in range(editor.count())],
            )
        finally:
            default_row.deleteLater()

        selected_row = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            selected_row.set_data(
                {"type": "give_task", "task_id": "quest_b"}
            )
            self.assertEqual(selected_row.data()["task_id"], "quest_b")
        finally:
            selected_row.deleteLater()

    def test_give_task_defaults_to_current_and_marks_complete_infos(self) -> None:
        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            PaletteComboBox,
        )

        workspace = make_default_workspace("give_task_context_mod")
        first = workspace.quests[0]
        first.id = "quest_a"
        first.title_ru = "Первый квест"
        first.complete_info = "quest_a_done"
        second = workspace.add_quest("Второй квест")
        second.id = "quest_b"
        second.complete_info = "quest_b_done"

        row = ActionRuleRow(workspace=workspace, task_id="quest_a")
        try:
            row.set_data({"type": "give_task"})
            editor = row._editors["give_task.task_id"]
            labels = [editor.itemText(i) for i in range(editor.count())]
            self.assertIn(
                "Текущий квест: Первый квест — quest_a", labels
            )
            self.assertEqual(
                labels[0], "Текущий квест: Первый квест — quest_a"
            )
            self.assertEqual(editor.currentData(), "quest_a")
            self.assertGreaterEqual(editor.currentIndex(), 0)
            self.assertTrue(editor.currentText().startswith("Текущий квест"))
            self.assertNotEqual(editor.currentText(), "Квест проекта")
            self.assertEqual(row.data()["task_id"], "quest_a")
        finally:
            row.deleteLater()

        combo = PaletteComboBox("info_portions", workspace)
        try:
            values = [combo.itemData(i) for i in range(combo.count())]
            labels = [combo.itemText(i) for i in range(combo.count())]
            self.assertIn("quest_a_done", values)
            self.assertIn("quest_b_done", values)
            self.assertTrue(
                any(
                    "[Квест]" in label and "quest_a_done" in label
                    for label in labels
                )
            )
        finally:
            combo.deleteLater()

    def test_palette_combo_popup_opens_on_line_edit_click(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from qt_studio.ui.widgets.rule_rows import PaletteComboBox

        workspace = make_default_workspace("combo_popup_mod")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        combo = PaletteComboBox("npcs", workspace)
        try:
            combo.resize(240, 30)
            combo.show()
            self.app.processEvents()
            self.assertFalse(combo.view().isVisible())

            line_edit = combo.lineEdit()
            self.assertIsNotNone(line_edit)
            QTest.mouseClick(line_edit, Qt.LeftButton)
            self.app.processEvents()
            self.assertTrue(combo.view().isVisible())
        finally:
            combo.hide()
            combo.deleteLater()

    def test_first_show_popup_stays_open(self) -> None:
        """Первый showPopup() не закрывается сам после инициализации модели."""
        from qt_studio.ui.widgets.rule_rows import (
            PaletteComboBox,
            QuestComboBox,
        )

        workspace = make_default_workspace("first_popup_mod")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        combos = (
            PaletteComboBox("npcs", workspace),
            QuestComboBox(workspace),
        )
        for combo in combos:
            try:
                combo.resize(240, 30)
                combo.show()
                self.app.processEvents()
                combo.showPopup()
                self.app.processEvents()
                self.assertTrue(combo.view().isVisible())
                self.app.processEvents()
                self.assertTrue(
                    combo.view().isVisible(), type(combo).__name__
                )
            finally:
                combo.hidePopup()
                combo.hide()
                combo.deleteLater()

    def test_palette_combo_compact_items_popup_filter_and_manual_id(self) -> None:
        from PySide6.QtCore import Qt

        from qt_studio.ui.widgets.rule_rows import (
            PaletteComboBox,
            QuestComboBox,
        )

        workspace = make_default_workspace("combo_clean_mod")
        workspace.add_to_palette(
            "npcs", "custom_envoy", "[Custom] Связной"
        )
        workspace.add_to_palette("npcs", "plain_id", "plain_id")
        workspace.palette["npcs"].append(
            {"id": "empty_label", "label": ""}
        )

        combo = PaletteComboBox("npcs", workspace)
        try:
            labels = [
                combo.itemText(index) for index in range(combo.count())
            ]
            self.assertIn("★ Связной — custom_envoy", labels)
            self.assertFalse(any("[Custom]" in label for label in labels))
            self.assertIn("plain_id", labels)
            self.assertNotIn("plain_id (plain_id)", labels)
            self.assertIn("empty_label", labels)

            index = combo.findData("custom_envoy")
            self.assertGreaterEqual(index, 0)
            tooltip = combo.itemData(index, Qt.ToolTipRole)
            self.assertIn("Связной", tooltip)
            self.assertIn("custom_envoy", tooltip)

            combo.setCurrentIndex(index)
            self.assertEqual(combo.get_value(), "custom_envoy")
            self.assertIn("custom_envoy", combo.toolTip())

            combo.resize(200, 30)
            combo.show()
            self.app.processEvents()
            combo.showPopup()
            self.app.processEvents()
            self.assertGreaterEqual(combo.view().minimumWidth(), 540)
            combo.hide()

            completer = combo.completer()
            self.assertIsNotNone(completer)
            assert completer is not None
            self.assertEqual(completer.filterMode(), Qt.MatchContains)
            self.assertEqual(
                completer.caseSensitivity(), Qt.CaseInsensitive
            )
            completer.setCompletionPrefix("вяз")
            self.assertGreaterEqual(completer.completionCount(), 1)

            combo.setEditText("brand_new_info")
            self.assertEqual(combo.get_value(), "brand_new_info")
        finally:
            combo.deleteLater()

        quest_combo = QuestComboBox(workspace)
        try:
            quest_combo.resize(200, 30)
            quest_combo.show()
            self.app.processEvents()
            quest_combo.showPopup()
            self.app.processEvents()
            self.assertGreaterEqual(
                quest_combo.view().minimumWidth(), 540
            )
            quest_combo.hide()
        finally:
            quest_combo.deleteLater()

    def test_add_info_button_click_uses_field_text(self) -> None:
        from PySide6.QtTest import QSignalSpy

        from qt_studio.ui.widgets.palette_panel import PalettePanel

        workspace = make_default_workspace("info_button_mod")
        panel = PalettePanel(workspace)
        spy = QSignalSpy(panel.palette_changed)
        try:
            panel.info_input.setText("bandits_dead")
            panel.add_info_btn.click()
            self.assertEqual(workspace.info_portions, ["bandits_dead"])
            self.assertEqual(panel.info_input.text(), "")
            self.assertEqual(panel.info_list.count(), 1)
            self.assertEqual(spy.count(), 1)
        finally:
            panel.deleteLater()

    def test_palette_info_portions_add_and_remove(self) -> None:
        from qt_studio.ui.widgets.palette_panel import PalettePanel

        workspace = make_default_workspace("palette_mod")
        panel = PalettePanel(workspace)
        self.assertTrue(panel.add_info("quest_started"))
        self.assertTrue(panel.add_info("quest_done"))
        self.assertEqual(
            workspace.info_portions, ["quest_started", "quest_done"]
        )
        self.assertEqual(panel.info_list.count(), 2)

        self.assertTrue(panel.remove_info(0))
        self.assertEqual(workspace.info_portions, ["quest_done"])
        self.assertEqual(panel.info_list.count(), 1)

        self.assertTrue(panel.add_palette_item("smarts", "zat_b7", "Затон"))
        self.assertEqual(workspace.palette["smarts"][0]["id"], "zat_b7")
        self.assertTrue(panel.remove_palette_item("smarts", 0))
        self.assertEqual(workspace.palette["smarts"], [])

    def test_workspace_json_roundtrip_with_palette_and_infos(self) -> None:
        workspace = make_default_workspace("json_mod")
        workspace.quests[0].title_ru = "Сохранённый квест"
        workspace.quests[0].stages[0].descr_ru = "Описание после загрузки"
        workspace.quests[0].take_dialog.phrases[0].text_ru = "Есть работа?"
        workspace.add_to_palette("items", "itm_pda_common", "ПДА")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        workspace.add_info_portion("json_mod_started")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.json"
            save_workspace_json(workspace, path)
            self.assertTrue(path.is_file())
            loaded = load_workspace_json(path)

        self.assertEqual(loaded.workspace_name, "json_mod")
        self.assertEqual(loaded.quests[0].title_ru, "Сохранённый квест")
        self.assertEqual(
            loaded.quests[0].stages[0].descr_ru, "Описание после загрузки"
        )
        self.assertEqual(
            loaded.quests[0].take_dialog.phrases[0].text_ru, "Есть работа?"
        )
        self.assertEqual(loaded.palette["items"][0]["id"], "itm_pda_common")
        self.assertEqual(loaded.palette["npcs"][0]["label"], "Волк")
        self.assertEqual(loaded.info_portions, ["json_mod_started"])

    def test_palette_creates_and_removes_custom_entities(self) -> None:
        from qt_studio.ui.widgets.palette_panel import PalettePanel

        workspace = make_default_workspace("custom_panel_mod")
        panel = PalettePanel(workspace)
        try:
            self.assertIn("Кастомный NPC", panel.add_custom_npc_button.text())
            self.assertIn(
                "Кастомный отряд", panel.add_custom_squad_button.text()
            )
            self.assertTrue(
                panel.add_custom_npc(
                    {
                        "id": "custom_panel_npc",
                        "name_ru": "Тестовый NPC",
                        "faction": "stalker",
                        "template_npc_id": "esc_2_12_stalker_wolf",
                    }
                )
            )
            self.assertTrue(
                panel.add_custom_squad(
                    {
                        "id": "custom_panel_squad",
                        "faction": "bandit",
                        "template_squad_id": "bandit_squad",
                    }
                )
            )
            self.assertEqual(workspace.custom_npcs[0]["id"], "custom_panel_npc")
            self.assertEqual(
                workspace.custom_squads[0]["id"], "custom_panel_squad"
            )
            self.assertEqual(panel.lists["npcs"].count(), 1)
            self.assertEqual(panel.lists["squads"].count(), 1)
            self.assertTrue(panel.remove_palette_item("npcs", 0))
            self.assertEqual(workspace.custom_npcs, [])
            self.assertTrue(panel.remove_palette_item("squads", 0))
            self.assertEqual(workspace.custom_squads, [])
        finally:
            panel.deleteLater()

    def test_build_panel_captures_logs_and_passes_vanilla_root(self) -> None:
        import logging
        from unittest.mock import patch

        from qt_studio.ui.widgets.build_panel import BuildPanel

        workspace = make_default_workspace("log_mod")
        panel = BuildPanel(workspace)
        try:
            with panel.capture_logs():
                logging.getLogger("aqm.test").info("info from compiler")
                logging.getLogger("aqm.test").warning(
                    "warning from compiler's source"
                )
            log = panel.log.toPlainText()
            self.assertIn("info from compiler", log)
            self.assertIn("INFO", log)
            self.assertIn("warning from compiler's source", log)
            self.assertIn("WARNING", log)
            self.assertNotIn("&#x27;", log)
            self.assertRegex(log, r"\[\d{2}:\d{2}:\d{2}\] INFO ")
            self.assertRegex(log, r"\[\d{2}:\d{2}:\d{2}\] WARNING ")
            self.assertEqual(panel.clear_log_button.text(), "Очистить лог")
            panel.clear_log_button.click()
            self.assertEqual(panel.log.toPlainText(), "")
            self.assertEqual(
                "По умолчанию: встроенные конфиги Anomaly 1.5.3",
                panel.vanilla_edit.placeholderText(),
            )

            with tempfile.TemporaryDirectory() as tmp:
                vanilla = Path(tmp) / "vanilla"
                vanilla.mkdir()
                panel.vanilla_root_edit.setText(str(vanilla))
                with patch("aqm.compiler.builder.ModBuilder") as builder_cls:
                    builder_cls.return_value.build_project.return_value = False
                    self.assertFalse(
                        panel.run_build(str(Path(tmp) / "out"))
                    )
                    builder_cls.assert_called_once()
                    passed = builder_cls.call_args.kwargs["vanilla_root"]
                    self.assertEqual(passed, vanilla.resolve())
        finally:
            panel.deleteLater()

    def test_validate_and_build_panel(self) -> None:
        from qt_studio.ui.widgets.build_panel import BuildPanel

        workspace = make_default_workspace("build_mod")
        panel = BuildPanel(workspace)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(panel.run_validation())
            log = panel.log.toPlainText()
            self.assertIn("[OK] Ошибок не обнаружено", log)

            self.assertTrue(panel.run_build(str(Path(tmp) / "out")))
            log = panel.log.toPlainText()
            self.assertIn("[OK] Сборка завершена", log)
            self.assertIsNotNone(panel.last_gamedata_dir)
            self.assertTrue(panel.last_gamedata_dir.is_dir())

            names = {path.name for path in panel.last_files}
            self.assertIn("tm_build_mod.ltx", names)
            self.assertIn("dialogs_build_mod.xml", names)
            self.assertIn("build_mod_quests.script", names)
            for relative in (
                "configs/misc/task/tm_build_mod.ltx",
                "configs/gameplay/dialogs_build_mod.xml",
                "scripts/build_mod_quests.script",
            ):
                self.assertTrue(
                    (panel.last_gamedata_dir / relative).is_file(),
                    f"Не создан файл gamedata/{relative}",
                )

    def test_build_logs_go_to_studio_log_not_root_app_log(self) -> None:
        import logging
        import time

        from qt_studio.core.compiler import studio_log_path
        from qt_studio.ui.widgets.build_panel import BuildPanel

        marker = f"studio-log-marker-{time.time_ns()}"
        panel = BuildPanel(make_default_workspace("studio_log_mod"))
        try:
            with panel.capture_logs():
                logging.getLogger("aqm.studio_test").info(marker)
            path = studio_log_path()
            self.assertTrue(path.is_file())
            self.assertIn(marker, path.read_text(encoding="utf-8"))
            app_log = PROJECT_ROOT / "logs" / "app.log"
            if app_log.exists():
                self.assertNotIn(
                    marker,
                    app_log.read_text(encoding="utf-8", errors="ignore"),
                )
        finally:
            panel.deleteLater()

    def test_stage_validation_error_uses_user_stage_number(self) -> None:
        from qt_studio.ui.widgets.build_panel import BuildPanel

        workspace = make_default_workspace("stage_validation_mod")
        quest = workspace.quests[0]
        quest.add_stage("Второй этап")
        quest.stages[1].start_actions.append(
            {"type": "remove_squad", "squad_alias": "missing_squad"}
        )
        panel = BuildPanel(workspace)
        try:
            self.assertFalse(panel.run_validation())
            log = panel.log.toPlainText()
            self.assertIn("этап 2", log)
            self.assertIn("Второй этап", log)
            self.assertIn(
                "Подробности в qt_studio/logs/studio.log", log
            )
        finally:
            panel.deleteLater()

    def test_standard_squad_from_database_validates_without_false_error(
        self,
    ) -> None:
        from qt_studio.ui.widgets.build_panel import BuildPanel

        workspace = make_default_workspace("standard_squad_mod")
        workspace.add_to_palette(
            "squads", "stalker_sim_squad_advanced", "Штатный отряд"
        )
        stage = workspace.quests[0].stages[0]
        stage.start_actions.extend(
            [
                {
                    "type": "spawn_squad",
                    "squad_alias": "stalker_sim_squad_advanced",
                    "smart_alias": "zat_b7",
                },
                {
                    "type": "remove_squad",
                    "squad_alias": "stalker_sim_squad_advanced",
                },
            ]
        )
        panel = BuildPanel(workspace)
        try:
            self.assertTrue(panel.run_validation())
            log = panel.log.toPlainText()
            self.assertNotIn("отсутствующий отряд", log)
            self.assertIn("[OK] Ошибок не обнаружено", log)
        finally:
            panel.deleteLater()

    def test_build_page_buttons_validate_and_build_via_directory(self) -> None:
        from unittest.mock import patch

        from qt_studio.ui.widgets.build_panel import BuildPanel

        panel = BuildPanel(make_default_workspace("button_build_mod"))
        try:
            panel.validate_button.click()
            self.assertIn(
                "[OK] Ошибок не обнаружено", panel.log.toPlainText()
            )

            with tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "chosen"
                with patch(
                    "qt_studio.ui.widgets.build_panel.QFileDialog"
                    ".getExistingDirectory",
                    return_value=str(output),
                ) as dialog:
                    panel.build_button.click()
                    dialog.assert_called_once()
                    self.assertIn(
                        "[OK] Сборка завершена", panel.log.toPlainText()
                    )
                    self.assertIsNotNone(panel.last_gamedata_dir)
                    self.assertTrue(panel.last_gamedata_dir.is_dir())
                    self.assertEqual(panel._last_export_dir, output)

            panel.clear_log_button.click()
            self.assertEqual(panel.log.toPlainText(), "")
        finally:
            panel.deleteLater()

    def test_build_uses_export_dialog_and_remembers_last_dir(self) -> None:
        from unittest.mock import patch

        from qt_studio.ui.widgets.build_panel import BuildPanel

        panel = BuildPanel(make_default_workspace("dialog_mod"))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                first = Path(tmp) / "first"
                second = Path(tmp) / "second"
                panel._last_export_dir = Path(tmp)
                with patch(
                    "qt_studio.ui.widgets.build_panel.QFileDialog"
                    ".getExistingDirectory",
                    return_value=str(first),
                ) as dialog, patch.object(
                    panel, "_compile_project", return_value=True
                ):
                    self.assertTrue(panel.run_build())
                    dialog.assert_called_once()
                    self.assertEqual(
                        dialog.call_args.args[2], str(Path(tmp))
                    )
                    self.assertEqual(panel._last_export_dir, first)

                with patch(
                    "qt_studio.ui.widgets.build_panel.QFileDialog"
                    ".getExistingDirectory",
                    return_value=str(second),
                ) as dialog, patch.object(
                    panel, "_compile_project", return_value=True
                ):
                    self.assertTrue(panel.run_build())
                    self.assertEqual(
                        dialog.call_args.args[2], str(first)
                    )
                    self.assertEqual(panel._last_export_dir, second)

                with patch(
                    "qt_studio.ui.widgets.build_panel.QFileDialog"
                    ".getExistingDirectory",
                    return_value="",
                ), patch.object(
                    panel, "_compile_project"
                ) as compile_mock:
                    self.assertFalse(panel.run_build())
                    compile_mock.assert_not_called()
                    self.assertIn(
                        "Сборка отменена пользователем.",
                        panel.log.toPlainText(),
                    )
                    self.assertEqual(panel._last_export_dir, second)
        finally:
            panel.deleteLater()


class ProjectFilesAndImportTests(unittest.TestCase):
    """Проекты в ``qt_studio/projects``, полный round-trip и импорт .py."""

    def test_default_projects_dir_and_full_roundtrip(self) -> None:
        from qt_studio.core.io_project import get_default_projects_dir

        directory = get_default_projects_dir()
        self.assertEqual(directory.name, "projects")
        self.assertEqual(directory.parent.name, "qt_studio")
        self.assertTrue(directory.is_dir())
        self.assertTrue((directory / ".gitkeep").is_file())

        workspace = make_default_workspace("roundtrip_mod")
        workspace.add_to_palette("smarts", "zat_b7", "Шевченко")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        workspace.add_to_palette("squads", "bandit_squad", "Бандиты")
        workspace.add_to_palette("items", "itm_pda_common", "ПДА")
        workspace.add_info_portion("roundtrip_started")
        workspace.vanilla_root = "C:/Anomaly"
        workspace.active_quest_index = 1
        workspace.active_step_index = 2
        second = workspace.add_quest("Второй квест")
        second.title_en = "Second quest"
        second.stages[0].target_squad_id = "bandit_squad"
        workspace.quests[0].stages[0].title_en = "First stage EN"

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roundtrip.json"
            save_workspace_json(workspace, path)
            loaded = load_workspace_json(path)

        self.assertEqual(loaded.workspace_name, "roundtrip_mod")
        self.assertEqual(len(loaded.quests), 2)
        self.assertEqual(loaded.quests[1].title_en, "Second quest")
        self.assertEqual(
            loaded.quests[0].stages[0].title_en, "First stage EN"
        )
        self.assertEqual(loaded.quests[1].stages[0].target_squad_id, "bandit_squad")
        for category in ("smarts", "npcs", "squads", "items"):
            self.assertTrue(loaded.palette[category], category)
        self.assertEqual(loaded.info_portions, ["roundtrip_started"])
        self.assertEqual(loaded.vanilla_root, "C:/Anomaly")
        self.assertEqual(loaded.active_quest_index, 1)
        self.assertEqual(loaded.active_step_index, 2)

    def test_import_reference_scripts_and_recompile(self) -> None:
        from qt_studio.core.importer import import_python_script

        examples = [
            PROJECT_ROOT / "examples" / "custom_npc_quest.py",
            PROJECT_ROOT / "examples" / "build_golden_test.py",
            PROJECT_ROOT / "examples" / "build_story_relay.py",
        ]
        for path in examples:
            with self.subTest(script=path.name):
                workspace = import_python_script(path)
                self.assertTrue(workspace.quests)
                self.assertTrue(workspace.palette["npcs"])
                self.assertTrue(workspace.info_portions)
                for quest in workspace.quests:
                    self.assertTrue(quest.stages)
                    self.assertTrue(quest.take_dialog.phrases)
                project = build_mod_project(workspace)
                self.assertIsInstance(project, ModProject)
                self.assertTrue(project.quests)
                self.assertTrue(project.dialogs)
                validator = ModValidator(None)  # type: ignore[arg-type]
                self.assertTrue(validator.validate_project(project))

    def test_export_single_quest_from_two(self) -> None:
        from qt_studio.core.compiler import generate_single_quest_python_code

        workspace = make_default_workspace("single_mod")
        second = workspace.add_quest("Второй квест")
        second.id = "second_quest"
        second.title_ru = "Второй квест"
        code = generate_single_quest_python_code(workspace, 1)
        compile(code, "<single_quest>", "exec")
        namespace: dict[str, object] = {}
        exec(code, namespace)  # noqa: S102 - проверяем исполняемость
        project = namespace["create_project"]()
        self.assertIsInstance(project, ModProject)
        self.assertEqual(list(project.quests), ["second_quest"])
        self.assertEqual(len(project.quests), 1)


class FileAndViewMenuTests(unittest.TestCase):
    """Пункты меню «Файл»/«Вид» и восстановление активного квеста."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_file_and_view_menu_actions(self) -> None:
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            texts = {
                action.text()
                for menu in window.menuBar().actions()
                for action in (menu.menu().actions() if menu.menu() else [])
            }
            for expected in (
                "Новый проект",
                "Открыть проект...",
                "Сохранить",
                "Сохранить проект как...",
                "Импорт проекта из .py...",
                "Экспортировать текущий квест (.py)...",
                "Экспортировать весь проект (.py)...",
                "Левая панель (Скелет квеста)",
                "Правая панель (БД и Палитра)",
                "Показать БД",
                "Показать Палитру",
                "Показать Сборку",
                "Сбросить пропорции колонок",
            ):
                self.assertIn(expected, texts)

            editor = window.quest_editor(0)
            window.left_panel_action.setChecked(False)
            self.assertTrue(editor.left_panel.isHidden())
            window.left_panel_action.setChecked(True)
            self.assertFalse(editor.left_panel.isHidden())

            window.show_palette_action.trigger()
            self.assertEqual(
                window.right_panel.current_mode,
                window.right_panel.MODE_PALETTE,
            )
            window.show_build_action.trigger()
            self.assertIs(window.stack.currentWidget(), window.build_page)
            self.assertTrue(window.mode_buttons["build"].isChecked())
            window.reset_columns_action.trigger()
            self.assertTrue(all(size > 0 for size in editor.splitter.sizes()))
        finally:
            window.close()

    def test_save_open_restores_active_quest_and_stage(self) -> None:
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "menu_project.json"
            try:
                window.workspace.add_quest("Второй квест")
                window.set_workspace(window.workspace)
                window.workspace.active_quest_index = 1
                window.workspace.active_step_index = 1
                self.assertTrue(window.save_project_to(str(path)))
                self.assertEqual(window.current_project_path, path)
                self.assertFalse(window.is_dirty)
                self.assertIn(path.name, window.windowTitle())
            finally:
                window.close()

            other = MainWindow()
            try:
                self.assertTrue(other.open_project_from(str(path)))
                self.assertEqual(other.tabs.currentIndex(), 0)
                self.assertEqual(other.quest_count, 2)
                self.assertEqual(other.open_quest_tabs, [0])
                self.assertEqual(other.workspace.active_quest_index, 0)
                self.assertEqual(other.workspace.active_step_index, 1)
                self.assertFalse(other.is_dirty)
            finally:
                other.close()


def _count_conditions_and_actions(project) -> tuple[int, int]:
    """Считает условия/действия во всём ``ModProject``."""
    conditions = 0
    actions = 0
    for dialog in project.dialogs.values():
        conditions += len(dialog.preconditions)
        for phrase in dialog.phrases.values():
            conditions += len(phrase.preconditions)
            actions += len(phrase.actions)
    for quest in project.quests.values():
        for field_name in (
            "on_init_actions",
            "on_complete_actions",
            "on_fail_actions",
        ):
            actions += len(getattr(quest, field_name))
        for condlist in quest.extra_condlists:
            conditions += len(condlist.when)
        for stage in quest.stages.values():
            actions += len(stage.on_start_actions)
            for variant in stage.descr_variants:
                conditions += len(variant.when)
            for variant in stage.target_variants:
                conditions += len(variant.when)
        for rules in quest.transfer_conditions.values():
            conditions += len(rules.get("complete", []))
            conditions += len(rules.get("fail", []))
    return conditions, actions


def _count_workspace_conditions_and_actions(workspace) -> tuple[int, int]:
    """Считает условия/действия в импортированном ``WorkspaceProject``."""
    conditions = 0
    actions = 0

    def walk(node, seen: set[int]) -> None:
        nonlocal conditions, actions
        if id(node) in seen:
            return
        seen.add(id(node))
        conditions += len(node.conditions)
        actions += len(node.actions)
        for child in node.children:
            walk(child, seen)

    for quest in workspace.quests:
        for dialog in [quest.take_dialog]:
            conditions += len(dialog.preconditions)
            seen: set[int] = set()
            for phrase in dialog.phrases:
                walk(phrase, seen)
        actions += len(quest.on_init_actions)
        actions += len(quest.on_complete_actions)
        actions += len(quest.on_fail_actions)
        for condlist in quest.extra_condlists:
            conditions += len(condlist.get("when") or [])
        for stage in quest.stages:
            actions += len(stage.start_actions)
            conditions += len(stage.transition_conditions)
            conditions += len(stage.fail_conditions)
            for variant in stage.descr_variants:
                conditions += len(variant.get("when") or [])
            for variant in stage.target_variants:
                conditions += len(variant.get("when") or [])
            for dialog in stage.dialogs:
                conditions += len(dialog.preconditions)
                seen = set()
                for phrase in dialog.phrases:
                    walk(phrase, seen)
    return conditions, actions


class LosslessImportAuditTests(unittest.TestCase):
    """Системная сверка моделей SDK, импортёра, UI и компилятора."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_import_golden_and_story_counts_match(self) -> None:
        from qt_studio.core.importer import import_python_script
        from importlib.util import module_from_spec, spec_from_file_location

        for script, factory in (
            ("build_golden_test.py", "create_golden_shield_project"),
            ("build_story_relay.py", "build_project"),
        ):
            path = PROJECT_ROOT / "examples" / script
            spec = spec_from_file_location(f"audit_{script[:-3]}", path)
            self.assertIsNotNone(spec)
            assert spec is not None and spec.loader is not None
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            source = getattr(module, factory)()
            workspace = import_python_script(path)
            self.assertEqual(
                _count_workspace_conditions_and_actions(workspace),
                _count_conditions_and_actions(source),
                script,
            )
            rebuilt = build_mod_project(workspace)
            source_counts = _count_conditions_and_actions(source)
            rebuilt_counts = _count_conditions_and_actions(rebuilt)
            # Компилятор намеренно добавляет диалогам этапов предусловия
            # активности родительского квеста; пользовательские данные
            # при этом не теряются.
            self.assertGreaterEqual(
                rebuilt_counts[0],
                source_counts[0],
                f"{script}: потеря условий при обратной компиляции",
            )
            self.assertGreaterEqual(
                rebuilt_counts[1],
                source_counts[1],
                f"{script}: потеря действий при обратной компиляции",
            )
            code = generate_python_code(workspace)
            namespace: dict[str, object] = {}
            exec(code, namespace)  # noqa: S102 - проверяем экспорт
            generated = namespace["create_project"]()
            generated_counts = _count_conditions_and_actions(generated)
            self.assertGreaterEqual(
                generated_counts[0],
                source_counts[0],
                f"{script}: потеря условий при экспорте .py",
            )
            self.assertGreaterEqual(
                generated_counts[1],
                source_counts[1],
                f"{script}: потеря действий при экспорте .py",
            )

    def test_live_main_window_shows_imported_stage_rules(self) -> None:
        """Живое окно показывает все действия старта и условия перехода."""
        from importlib.util import module_from_spec, spec_from_file_location

        from PySide6.QtWidgets import QLabel

        from qt_studio.ui.app import MainWindow
        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            ConditionRuleRow,
        )

        for script, factory in (
            ("build_golden_test.py", "create_golden_shield_project"),
            ("build_story_relay.py", "build_project"),
        ):
            path = PROJECT_ROOT / "examples" / script
            spec = spec_from_file_location(f"live_{script[:-3]}", path)
            self.assertIsNotNone(spec)
            assert spec is not None and spec.loader is not None
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            source = getattr(module, factory)()

            window = MainWindow()
            try:
                self.assertTrue(window._on_import_py(path))
                self.assertEqual(window.quest_count, len(source.quests))
                for tab_index, editor in enumerate(window.editors):
                    window._open_quest_tab(tab_index)
                    window.tabs.setCurrentIndex(
                        window._tab_row_for_editor(tab_index)
                    )
                    self.app.processEvents()
                    source_quest = source.quests[editor.quest.id]
                    source_stages = sorted(
                        source_quest.stages.values(), key=lambda item: item.id
                    )
                    self.assertEqual(
                        len(editor.quest.stages), len(source_stages)
                    )
                    for stage_index, source_stage in enumerate(source_stages):
                        editor.block_list.setCurrentRow(
                            editor.row_for_stage(stage_index)
                        )
                        self.app.processEvents()
                        form = editor._stage_form
                        self.assertIsNotNone(form)
                        assert form is not None

                        card_titles = {
                            label.text()
                            for label in form.findChildren(QLabel)
                            if label.objectName() == "cardTitle"
                        }
                        self.assertNotIn("Warfare-захват смарта", card_titles)

                        action_rows = form.start_actions.findChildren(
                            ActionRuleRow
                        )
                        self.assertEqual(
                            len(action_rows),
                            len(source_stage.on_start_actions),
                        )
                        self.assertEqual(
                            form.start_actions.rows_layout.count(),
                            len(source_stage.on_start_actions),
                        )
                        for row, action in zip(
                            action_rows, source_stage.on_start_actions
                        ):
                            self.assertEqual(row.data()["type"], action.type)

                        rules = source_quest.transfer_conditions.get(
                            source_stage.id
                        ) or {}
                        expected_conditions = list(
                            rules.get("complete") or []
                        )
                        expected_capture = source_stage.warfare_capture
                        condition_rows = (
                            form.transition_conditions.findChildren(
                                ConditionRuleRow
                            )
                        )
                        self.assertEqual(
                            len(condition_rows),
                            len(expected_conditions)
                            + (1 if expected_capture else 0),
                        )
                        self.assertEqual(
                            form.transition_conditions.rows_layout.count(),
                            len(condition_rows),
                        )

                        data_rows = [row.data() for row in condition_rows]
                        normal_rows = [
                            row
                            for row in data_rows
                            if row.get("type") != "warfare_capture"
                        ]
                        capture_rows = [
                            row
                            for row in data_rows
                            if row.get("type") == "warfare_capture"
                        ]
                        self.assertEqual(
                            [row["type"] for row in normal_rows],
                            [condition.type for condition in expected_conditions],
                        )
                        if expected_capture is None:
                            self.assertEqual(capture_rows, [])
                        else:
                            self.assertEqual(len(capture_rows), 1)
                            capture_row = capture_rows[0]
                            self.assertEqual(
                                capture_row["smart_alias"],
                                expected_capture.smart_alias,
                            )
                            self.assertEqual(
                                capture_row["enemy_squad_alias"],
                                expected_capture.enemy_squad_alias,
                            )
                            self.assertEqual(
                                capture_row["ally_squad_alias"] or None,
                                expected_capture.ally_squad_alias,
                            )
                            self.assertEqual(
                                capture_row["ally_count"],
                                expected_capture.ally_count,
                            )

                code = generate_python_code(window.workspace)
                namespace: dict[str, object] = {}
                exec(code, namespace)  # noqa: S102 - проверяем экспорт
                exported = namespace["create_project"]()
                for quest_id, source_quest in source.quests.items():
                    exported_quest = exported.quests[quest_id]
                    source_stages = sorted(
                        source_quest.stages.values(), key=lambda item: item.id
                    )
                    exported_stages = sorted(
                        exported_quest.stages.values(), key=lambda item: item.id
                    )
                    self.assertEqual(
                        len(exported_stages), len(source_stages), quest_id
                    )
                    for exported_stage, source_stage in zip(
                        exported_stages, source_stages
                    ):
                        self.assertEqual(
                            len(exported_stage.on_start_actions),
                            len(source_stage.on_start_actions),
                        )
                        rules = source_quest.transfer_conditions.get(
                            source_stage.id
                        ) or {}
                        self.assertEqual(
                            len(exported_quest.transfer_conditions.get(
                                source_stage.id, {}
                            ).get("complete", [])),
                            len(rules.get("complete") or []),
                        )
                        if source_stage.warfare_capture is None:
                            self.assertIsNone(exported_stage.warfare_capture)
                        else:
                            self.assertEqual(
                                exported_stage.warfare_capture.model_dump(
                                    exclude_none=True
                                ),
                                source_stage.warfare_capture.model_dump(
                                    exclude_none=True
                                ),
                            )
            finally:
                window.close()

    def test_live_main_window_lossless_story_and_warfare(self) -> None:
        """Все 3 эталона: действия, диалоги, кастомные сущности и экспорт."""
        from collections import Counter
        from importlib.util import module_from_spec, spec_from_file_location

        from qt_studio.ui.app import MainWindow
        from qt_studio.ui.widgets.forms import SettingsForm
        from qt_studio.ui.widgets.rule_rows import (
            ActionRuleRow,
            ConditionRuleRow,
        )

        def load_source(file_name: str, factory: str):
            path = PROJECT_ROOT / "examples" / file_name
            spec = spec_from_file_location(f"lossless_{path.stem}", path)
            self.assertIsNotNone(spec)
            assert spec is not None and spec.loader is not None
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            return path, getattr(module, factory)()

        def walk_draft_phrases(node, seen: set[int]):
            if id(node) in seen:
                return
            seen.add(id(node))
            yield node
            for child in node.children:
                yield from walk_draft_phrases(child, seen)

        def draft_rows(dialog) -> list:
            rows = []
            seen: set[int] = set()
            for root in dialog.phrases:
                rows.extend(walk_draft_phrases(root, seen))
            return rows

        def dump_actions(items) -> Counter:
            return Counter(
                repr(item.model_dump(exclude_none=True)) for item in items
            )

        def dump_conditions(items) -> Counter:
            return Counter(
                repr(item.model_dump(exclude_none=True)) for item in items
            )

        def canonical_action_dump(action, aliases=None) -> dict:
            """``remove_item`` и ``take_item`` семантически равны: оба
            изымают предмет из инвентаря actor."""
            data = action.model_dump(exclude_none=True)
            if data.get("type") == "remove_item":
                data["type"] = "take_item"
            if aliases:
                for key in ("squad_alias", "target_alias"):
                    value = data.get(key)
                    if isinstance(value, str) and value in aliases:
                        data[key] = aliases[value]
            return data

        def draft_actions(dialog) -> Counter:
            return Counter(
                repr(dict(action))
                for phrase in draft_rows(dialog)
                for action in phrase.actions
            )

        def draft_conditions(dialog) -> Counter:
            return Counter(
                repr(dict(condition))
                for phrase in draft_rows(dialog)
                for condition in phrase.conditions
            )

        for script, factory in (
            ("build_story_relay.py", "build_project"),
            ("custom_npc_quest.py", "create_project"),
            ("build_golden_test.py", "create_golden_shield_project"),
        ):
            path, source = load_source(script, factory)
            window = MainWindow()
            try:
                self.assertTrue(window._on_import_py(path))
                self.assertEqual(window.quest_count, len(source.quests))
                editors = {editor.quest.id: editor for editor in window.editors}
                self.assertEqual(set(editors), set(source.quests))

                for quest_id, source_quest in source.quests.items():
                    editor = editors[quest_id]
                    editor_index = window.editors.index(editor)
                    row = window._open_quest_tab(editor_index)
                    window.tabs.setCurrentIndex(row)
                    self.app.processEvents()

                    # Действия уровня квеста доступны в форме настроек.
                    editor.block_list.setCurrentRow(0)
                    self.app.processEvents()
                    settings = editor._form
                    self.assertIsInstance(settings, SettingsForm)
                    for field_name in (
                        "on_init_actions",
                        "on_complete_actions",
                        "on_fail_actions",
                    ):
                        widget = getattr(settings, field_name)
                        expected = list(getattr(source_quest, field_name))
                        rows = widget.findChildren(ActionRuleRow)
                        self.assertEqual(len(rows), len(expected), field_name)
                        self.assertEqual(widget.rows_layout.count(), len(expected))
                        for row, action in zip(rows, expected):
                            self.assertEqual(
                                row.data(),
                                action.model_dump(exclude_none=True),
                            )

                    # Все диалоги квеста перенесены в take_dialog/stages.
                    drafts = {editor.quest.take_dialog.id: editor.quest.take_dialog}
                    for stage in editor.quest.stages:
                        for dialog in stage.dialogs:
                            drafts[dialog.id] = dialog
                    expected_dialogs = {
                        dialog_id: source.dialogs[dialog_id]
                        for dialog_id in source_quest.dialog_ids
                    }
                    self.assertEqual(set(drafts), set(expected_dialogs))
                    for dialog_id, source_dialog in expected_dialogs.items():
                        self.assertEqual(
                            Counter(
                                repr(dict(condition))
                                for condition in drafts[
                                    dialog_id
                                ].preconditions
                            ),
                            dump_conditions(source_dialog.preconditions),
                            f"{script}: dialog preconditions in {dialog_id}",
                        )
                        self.assertEqual(
                            draft_actions(drafts[dialog_id]),
                            dump_actions(
                                action
                                for phrase in source_dialog.phrases.values()
                                for action in phrase.actions
                            ),
                            f"{script}: actions in {dialog_id}",
                        )
                        self.assertEqual(
                            draft_conditions(drafts[dialog_id]),
                            dump_conditions(
                                condition
                                for phrase in source_dialog.phrases.values()
                                for condition in phrase.preconditions
                            ),
                            f"{script}: conditions in {dialog_id}",
                        )

                    source_stages = sorted(
                        source_quest.stages.values(), key=lambda item: item.id
                    )
                    self.assertEqual(len(editor.quest.stages), len(source_stages))
                    for stage_index, source_stage in enumerate(source_stages):
                        editor.block_list.setCurrentRow(
                            editor.row_for_stage(stage_index)
                        )
                        self.app.processEvents()
                        form = editor._stage_form
                        self.assertIsNotNone(form)
                        assert form is not None

                        action_rows = form.start_actions.findChildren(
                            ActionRuleRow
                        )
                        self.assertEqual(
                            len(action_rows),
                            len(source_stage.on_start_actions),
                            f"{script}: stage {source_stage.id} start",
                        )
                        for row, action in zip(
                            action_rows, source_stage.on_start_actions
                        ):
                            self.assertEqual(
                                row.data(),
                                action.model_dump(exclude_none=True),
                            )

                        rules = source_quest.transfer_conditions.get(
                            source_stage.id
                        ) or {}
                        expected_conditions = list(
                            rules.get("complete") or []
                        )
                        expected_capture = source_stage.warfare_capture
                        condition_rows = (
                            form.transition_conditions.findChildren(
                                ConditionRuleRow
                            )
                        )
                        self.assertEqual(
                            len(condition_rows),
                            len(expected_conditions)
                            + (1 if expected_capture else 0),
                        )
                        data_rows = [row.data() for row in condition_rows]
                        normal_rows = [
                            row
                            for row in data_rows
                            if row.get("type") != "warfare_capture"
                        ]
                        self.assertEqual(
                            [row["type"] for row in normal_rows],
                            [
                                condition.type
                                for condition in expected_conditions
                            ],
                        )
                        if expected_capture is not None:
                            capture_row = next(
                                row
                                for row in data_rows
                                if row.get("type") == "warfare_capture"
                            )
                            expected = expected_capture.model_dump(
                                exclude_none=True
                            )
                            for key, value in expected.items():
                                self.assertEqual(capture_row[key], value)

                        self.assertEqual(
                            form.dialog_tabs.count(),
                            len(editor.quest.stages[stage_index].dialogs),
                        )

                    # Кастомные NPC/отряды: данные, Палитра и обратный .py.
                    custom_npcs = {
                        record["id"]: record
                        for record in window.workspace.custom_npcs
                    }
                    custom_squads = {
                        record["id"]: record
                        for record in window.workspace.custom_squads
                    }
                    self.assertEqual(
                        custom_npcs,
                        {
                            npc_id: npc.model_dump(exclude_none=True)
                            for npc_id, npc in source.npcs.items()
                        },
                    )
                    self.assertEqual(
                        custom_squads,
                        {
                            squad_id: squad.model_dump(exclude_none=True)
                            for squad_id, squad in source.squads.items()
                        },
                    )
                    for entity_id in custom_npcs:
                        palette = next(
                            record
                            for record in window.workspace.palette["npcs"]
                            if record["id"] == entity_id
                        )
                        self.assertIn("★", palette["label"])
                        self.assertNotIn("[Custom]", palette["label"])
                    for entity_id in custom_squads:
                        palette = next(
                            record
                            for record in window.workspace.palette["squads"]
                            if record["id"] == entity_id
                        )
                        self.assertIn("★", palette["label"])
                        self.assertNotIn("[Custom]", palette["label"])

                code = generate_python_code(window.workspace)
                namespace: dict[str, object] = {}
                exec(code, namespace)  # noqa: S102 - проверяем экспорт
                exported = namespace["create_project"]()
                alias_map: dict[str, str] = {}
                for source_entities, exported_entities in (
                    (source.npcs, exported.npcs),
                    (source.squads, exported.squads),
                ):
                    exported_ids = list(exported_entities)
                    for source_id in source_entities:
                        match = next(
                            (
                                entity_id
                                for entity_id in exported_ids
                                if entity_id == source_id
                                or entity_id.endswith(f"_{source_id}")
                            ),
                            None,
                        )
                        if match:
                            alias_map[source_id] = match
                for quest_id, source_quest in source.quests.items():
                    exported_quest = exported.quests[quest_id]
                    for field_name in (
                        "on_init_actions",
                        "on_complete_actions",
                        "on_fail_actions",
                    ):
                        self.assertEqual(
                            [
                                canonical_action_dump(item)
                                for item in getattr(exported_quest, field_name)
                            ],
                            [
                                canonical_action_dump(item, alias_map)
                                for item in getattr(source_quest, field_name)
                            ],
                            f"{script}: export {quest_id}.{field_name}",
                        )
                    source_stages = sorted(
                        source_quest.stages.values(), key=lambda item: item.id
                    )
                    for source_stage in source_stages:
                        exported_stage = exported_quest.stages[
                            source_stage.id
                        ]
                        self.assertEqual(
                            [
                                canonical_action_dump(item)
                                for item in exported_stage.on_start_actions
                            ],
                            [
                                canonical_action_dump(item, alias_map)
                                for item in source_stage.on_start_actions
                            ],
                        )
                        if source_stage.warfare_capture is None:
                            self.assertIsNone(exported_stage.warfare_capture)
                        else:
                            self.assertEqual(
                                exported_stage.warfare_capture.model_dump(
                                    exclude_none=True
                                ),
                                source_stage.warfare_capture.model_dump(
                                    exclude_none=True
                                ),
                            )
                exported_npcs = {
                    npc_id: npc.model_dump(exclude_none=True)
                    for npc_id, npc in exported.npcs.items()
                }
                source_npcs: dict[str, dict] = {}
                for npc_id, npc in source.npcs.items():
                    data = npc.model_dump(exclude_none=True)
                    new_id = alias_map.get(npc_id, npc_id)
                    for key in (
                        "id",
                        "character_profile",
                        "npc_class",
                        "story_id",
                    ):
                        if data.get(key) == npc_id:
                            data[key] = new_id
                    source_npcs[new_id] = data
                self.assertEqual(
                    exported_npcs,
                    source_npcs,
                    f"{script}: export npcs",
                )
                for npc_data in exported_npcs.values():
                    self.assertIsNone(npc_data.get("start_dialog"))
                exported_squads: dict[str, dict] = {}
                for squad_id, squad in source.squads.items():
                    data = squad.model_dump(exclude_none=True)
                    new_id = alias_map.get(squad_id, squad_id)
                    if data.get("id") == squad_id:
                        data["id"] = new_id
                    if data.get("story_id") == squad_id:
                        data["story_id"] = new_id
                    exported_squads[new_id] = data
                self.assertEqual(
                    {
                        squad_id: squad.model_dump(exclude_none=True)
                        for squad_id, squad in exported.squads.items()
                    },
                    exported_squads,
                    f"{script}: export squads",
                )
                exported_actions = Counter(
                    canonical_action_dump(action)["type"]
                    for dialog in exported.dialogs.values()
                    for phrase in dialog.phrases.values()
                    for action in phrase.actions
                )
                source_actions = Counter(
                    canonical_action_dump(action)["type"]
                    for dialog in source.dialogs.values()
                    for phrase in dialog.phrases.values()
                    for action in phrase.actions
                )
                for action_type, count in source_actions.items():
                    self.assertGreaterEqual(
                        exported_actions[action_type],
                        count,
                        f"{script}: export actions {action_type}",
                    )
                self.assertLessEqual(
                    set(exported_actions) - set(source_actions),
                    {"give_info"},
                    f"{script}: export actions types",
                )

                def project_conditions(project):
                    counter = Counter()
                    for dialog in project.dialogs.values():
                        for condition in dialog.preconditions:
                            counter[condition.type] += 1
                        for phrase in dialog.phrases.values():
                            for condition in phrase.preconditions:
                                counter[condition.type] += 1
                    for quest in project.quests.values():
                        for rules in quest.transfer_conditions.values():
                            for key in ("complete", "fail"):
                                for condition in rules.get(key, []):
                                    counter[condition.type] += 1
                        for stage in quest.stages.values():
                            for variant in stage.descr_variants:
                                for condition in variant.when:
                                    counter[condition.type] += 1
                            for variant in stage.target_variants:
                                for condition in variant.when:
                                    counter[condition.type] += 1
                        for condlist in quest.extra_condlists:
                            for condition in condlist.when:
                                counter[condition.type] += 1
                    return counter

                exported_conditions = project_conditions(exported)
                source_conditions = project_conditions(source)
                # Экспорт содержит автоматические guard-условия диалогов
                # этапов, но не должен терять исходные условия.
                for condition_type, count in source_conditions.items():
                    self.assertGreaterEqual(
                        exported_conditions[condition_type],
                        count,
                        f"{script}: export conditions {condition_type}",
                    )
                self.assertLessEqual(
                    set(exported_conditions) - set(source_conditions),
                    {"has_info", "dont_has_info"},
                    f"{script}: export conditions types",
                )
            finally:
                window.close()

    def test_all_condition_and_action_types_survive_import_and_ui(self) -> None:
        from qt_studio.core.importer import import_python_script
        from qt_studio.ui.widgets.rule_rows import (
            ActionListWidget,
            ConditionListWidget,
        )

        source = '''
from aqm.core.models import (
    ClearSmart, CompleteTask, CustomSquad, Dialog, DontHasInfo, GiveInfo, GiveItem,
    GiveMoney, GiveTask, HasInfo, HasItem, HasMoney, ModProject, Phrase,
    Quest, QuestCondlist, RemoveInfo, RemoveItem, RemoveSquad, SetTarget,
    SmartOwner, SpawnNpcItem, SpawnSquad, Stage, TakeItem, TakeMoney,
)

def create_project():
    conditions = [
        HasInfo(info="i1"), DontHasInfo(info="i2"),
        HasItem(item_alias="item1", count=2), HasMoney(amount=100),
        SmartOwner(smart_alias="smart1", faction="army"),
    ]
    actions = [
        GiveTask(task_id="q"), CompleteTask(task_id="q"),
        GiveInfo(info="i3"), RemoveInfo(info="i4"),
        GiveItem(item_alias="item1", count=1),
        RemoveItem(item_alias="item1", count=1),
        TakeItem(item_alias="item1", count=1),
        GiveMoney(amount=10), TakeMoney(amount=5),
        SpawnSquad(squad_alias="squad1", smart_alias="smart1", mode="story"),
        RemoveSquad(squad_alias="squad1"),
        SetTarget(squad_alias="squad1", smart_alias="smart1"),
        ClearSmart(smart_alias="smart1", faction="army",
                   keep_story_ids=["squad1"], allow_giver_smart=True),
        SpawnNpcItem(item_alias="item1", target_alias="squad1", count=1),
    ]
    dialog = Dialog(
        id="q_take", task_id="q", role="take",
        preconditions=[HasInfo(info="dialog_pre")],
        phrases={0: Phrase(
            id=0, text_ru="root", next_phrases=[1],
            preconditions=conditions, actions=actions,
        ), 1: Phrase(id=1, text_ru="leaf", preconditions=[HasMoney(amount=1)])},
    )
    quest = Quest(
        id="q", npc_id="npc1", dialog_id="q_take", dialog_ids=["q_take"],
        title_ru="All", stages={0: Stage(
            id=0, title_ru="S", target_alias="smart1",
            on_start_actions=actions,
            descr_variants=[], target_variants=[],
        )},
        transfer_conditions={0: {"complete": conditions, "fail": [HasInfo(info="fail1")]}},
        on_init_actions=[GiveInfo(info="init1")],
        on_complete_actions=[GiveMoney(amount=1)],
        on_fail_actions=[RemoveSquad(squad_alias="squad1")],
        extra_condlists=[QuestCondlist(when=[HasInfo(info="extra1")], result="complete")],
        taken_info="taken1", complete_info="complete1",
    )
    return ModProject(
        name="AllTypes", quests={"q": quest}, dialogs={"q_take": dialog},
        squads={"squad1": CustomSquad(
            id="squad1", faction="army",
            template_squad_id="army_sim_squad_advanced",
        )},
    )
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "all_types.py"
            path.write_text(source, encoding="utf-8")
            workspace = import_python_script(path)
            from importlib.util import module_from_spec, spec_from_file_location

            spec = spec_from_file_location("audit_all_types", path)
            assert spec is not None and spec.loader is not None
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            source_project = module.create_project()
            self.assertEqual(
                _count_workspace_conditions_and_actions(workspace),
                _count_conditions_and_actions(source_project),
            )
            rebuilt = build_mod_project(workspace)
            source_conditions, source_actions = (
                _count_conditions_and_actions(source_project)
            )
            rebuilt_conditions, rebuilt_actions = (
                _count_conditions_and_actions(rebuilt)
            )
            self.assertEqual(rebuilt_conditions, source_conditions)
            # GiveMoney/GiveItem из реплики сдачи подняты в Quest.reward_*,
            # а квестовый предмет item1 добавлен в on_fail_actions.
            self.assertEqual(rebuilt_actions, source_actions - 1)
            rebuilt_quest = rebuilt.quests["q"]
            self.assertEqual(rebuilt_quest.reward_money, 10)
            self.assertEqual(rebuilt_quest.reward_item_alias, "item1")
            self.assertTrue(
                any(
                    action.type == "remove_item"
                    and action.item_alias == "item1"
                    for action in rebuilt_quest.on_fail_actions
                )
            )
            validator = ModValidator(None)  # type: ignore[arg-type]
            self.assertTrue(validator.validate_project(rebuilt))

            condition_dicts = workspace.quests[0].take_dialog.phrases[0].conditions
            action_dicts = workspace.quests[0].take_dialog.phrases[0].actions
            condition_rows = [dict(item) for item in condition_dicts]
            condition_rows.append(
                {"type": "has_info", "info": "future", "future_flag": "kept"}
            )
            condition_widget = ConditionListWidget(workspace=workspace)
            action_widget = ActionListWidget(workspace=workspace)
            try:
                condition_widget.set_items(condition_rows)
                action_widget.set_items(action_dicts)
                self.assertEqual(condition_widget.row_count(), len(condition_rows))
                self.assertEqual(action_widget.row_count(), len(action_dicts))
                self.assertEqual(
                    condition_widget.items()[-1]["future_flag"], "kept"
                )
                condition_types = {item["type"] for item in condition_widget.items()}
                action_types = {item["type"] for item in action_widget.items()}
                self.assertEqual(
                    condition_types,
                    {"has_info", "dont_has_info", "has_item", "has_money", "smart_owner"},
                )
                self.assertEqual(
                    action_types,
                    {
                        "give_task", "complete_task", "give_info", "remove_info",
                        "give_item", "remove_item", "take_item", "give_money",
                        "take_money", "spawn_squad", "remove_squad", "set_target",
                        "clear_smart", "spawn_npc_item",
                    },
                )
                clear = next(item for item in action_widget.items() if item["type"] == "clear_smart")
                self.assertEqual(clear["keep_story_ids"], ["squad1"])
                self.assertTrue(clear["allow_giver_smart"])
            finally:
                condition_widget.deleteLater()
                action_widget.deleteLater()


class StoryChainAndMapTests(unittest.TestCase):
    """Связность цепочки квестов и вкладка «Карта сюжета»."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_long_chain_assets_exist_in_database_and_palette(self) -> None:
        from qt_studio.core.io_project import workspace_to_dict

        project_path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "long_chain_stress_test.json"
        )
        workspace = load_workspace_json(project_path)
        payload = workspace_to_dict(workspace)

        db_path = PROJECT_ROOT / "aqm" / "data" / "anomaly_db.sqlite"
        self.assertTrue(db_path.is_file())
        connection = sqlite3.connect(db_path)
        try:
            smarts = {
                row[0]
                for row in connection.execute("select id from smarts")
            }
            npcs = {
                row[0]
                for row in connection.execute("select id from npcs")
            }
            items = {
                row[0]
                for row in connection.execute("select id from items")
            }
            squads = {
                row[0]
                for row in connection.execute("select id from squads")
            }
            smart_names = {
                row[0]: row[1]
                for row in connection.execute(
                    "select id, name_ru from smarts"
                )
            }
        finally:
            connection.close()

        custom_npcs = {
            str(record.get("id") or "")
            for record in payload.get("custom_npcs") or []
        }
        custom_squads = {
            str(record.get("id") or "")
            for record in payload.get("custom_squads") or []
        }
        used_smarts: set[str] = set()
        used_npcs: set[str] = set()
        used_items: set[str] = set()
        used_squads: set[str] = set()

        def walk(node):
            if isinstance(node, dict):
                yield node
                for value in node.values():
                    yield from walk(value)
            elif isinstance(node, list):
                for value in node:
                    yield from walk(value)

        def add_target(value: str) -> None:
            target = str(value)
            if target in npcs | custom_npcs:
                used_npcs.add(target)
            else:
                used_smarts.add(target)

        for node in walk(payload):
            kind = str(node.get("type") or "")
            if kind in {"spawn_squad", "remove_squad", "set_target"}:
                if node.get("squad_alias"):
                    used_squads.add(str(node["squad_alias"]))
            if kind in {"spawn_squad", "clear_smart"}:
                if node.get("smart_alias"):
                    used_smarts.add(str(node["smart_alias"]))
            if kind == "spawn_npc_item" and node.get("target_alias"):
                used_npcs.add(str(node["target_alias"]))
            if node.get("bridge_target_alias"):
                add_target(node["bridge_target_alias"])
            if node.get("target_smart"):
                used_smarts.add(str(node["target_smart"]))
            for key in ("item_alias", "reward_item"):
                if node.get(key):
                    used_items.add(str(node[key]))

        for quest in payload.get("quests") or []:
            if quest.get("giver_npc"):
                used_npcs.add(str(quest["giver_npc"]))
            take = quest.get("take_dialog") or {}
            if take.get("npc_id"):
                used_npcs.add(str(take["npc_id"]))
            for stage in quest.get("stages") or []:
                if stage.get("target_alias"):
                    add_target(stage["target_alias"])
                for dialog in stage.get("dialogs") or []:
                    if dialog.get("npc_id"):
                        used_npcs.add(str(dialog["npc_id"]))
        for dialog in payload.get("free_dialogs") or []:
            if dialog.get("npc_id"):
                used_npcs.add(str(dialog["npc_id"]))

        self.assertTrue(used_smarts)
        self.assertTrue(used_items)
        self.assertTrue(used_npcs)
        self.assertLessEqual(used_smarts, smarts, "Выдуманные смарты")
        self.assertLessEqual(used_items, items, "Выдуманные предметы")
        self.assertLessEqual(
            used_npcs,
            npcs | custom_npcs,
            "Выдуманные NPC",
        )
        self.assertLessEqual(
            used_squads,
            squads | custom_squads,
            "Выдуманные отряды",
        )

        palette = payload.get("palette") or {}
        for category, used, names in (
            ("smarts", used_smarts, smart_names),
            ("npcs", used_npcs, None),
            ("items", used_items, None),
            ("squads", used_squads, None),
        ):
            entries = {
                str(record.get("id") or ""): str(
                    record.get("label") or ""
                )
                for record in palette.get(category) or []
            }
            self.assertLessEqual(used, set(entries), category)
            self.assertTrue(all(entries[item_id] for item_id in used), category)
        for smart_id in used_smarts:
            self.assertTrue(
                any(
                    record["id"] == smart_id
                    and record["label"] == smart_names[smart_id]
                    for record in palette["smarts"]
                ),
                smart_id,
            )

    def test_chain_form_story_map_and_compile(self) -> None:
        from PySide6.QtTest import QSignalSpy

        from qt_studio.ui.widgets.forms import SettingsForm
        from qt_studio.ui.widgets.story_map import StoryMapWidget

        workspace = make_default_workspace("chain_mod")
        first = workspace.quests[0]
        first.id = "quest_1"
        first.title_ru = "Квест 1"
        first.complete_info = "quest_1_done"
        second = workspace.add_quest("Квест 2")
        second.id = "quest_2"
        second.title_ru = "Квест 2"

        form = SettingsForm(second, workspace=workspace)
        try:
            index = form.available_after_combo.findData("quest_1")
            self.assertGreaterEqual(index, 0)
            form.available_after_combo.setCurrentIndex(index)
            self.app.processEvents()
            self.assertEqual(second.available_info, "quest_1_done")
            self.assertTrue(
                any(
                    item.get("type") == "has_info"
                    and item.get("info") == "quest_1_done"
                    for item in second.take_dialog.phrases[0].conditions
                )
            )
            # Повторный выбор не дублирует условие HasInfo.
            form.available_after_combo.setCurrentIndex(0)
            form.available_after_combo.setCurrentIndex(index)
            self.assertEqual(
                sum(
                    1
                    for item in second.take_dialog.phrases[0].conditions
                    if item.get("info") == "quest_1_done"
                ),
                1,
            )
        finally:
            form.deleteLater()

        project = build_mod_project(workspace)
        self.assertEqual(
            project.quests["quest_1"].complete_info, "quest_1_done"
        )
        self.assertEqual(
            project.quests["quest_2"].available_info, "quest_1_done"
        )
        self.assertEqual(
            project.quests["quest_2"].complete_info, "quest_2_done"
        )

        story_map = StoryMapWidget(workspace)
        try:
            self.assertEqual(story_map.card_count, 2)
            self.assertGreaterEqual(len(story_map.edge_items), 1)
            spy = QSignalSpy(story_map.quest_open_requested)
            story_map.open_quest(1)
            self.assertEqual(spy.count(), 1)
        finally:
            story_map.deleteLater()

    def test_story_map_depth_decay_and_nonlinear_backbone(self) -> None:
        from PySide6.QtCore import QPoint, QRect

        from qt_studio.ui.widgets.story_map import (
            CARD_HEIGHT,
            CARD_WIDTH,
            LEVEL_ONE_NODE_HEX,
            ROOT_NODE_HEX,
            StoryMapWidget,
        )

        workspace = make_default_workspace("depth_map_mod")
        root = workspace.quests[0]
        root.id = "q_root"
        root.title_ru = "Корень"
        root.complete_info = "q_root_done"
        root.descr_ru = "Корневой квест всей сюжетной линии."
        left_main = workspace.add_quest("Левая магистраль")
        left_main.id = "q_left_main"
        right_main = workspace.add_quest("Правая магистраль")
        right_main.id = "q_right_main"
        left_link = workspace.add_quest("Левое звено")
        left_link.id = "q_left_link"
        deep_link = workspace.add_quest("Глубокое звено")
        deep_link.id = "q_deep_link"
        right_link = workspace.add_quest("Правое звено")
        right_link.id = "q_right_link"

        for target in ("q_left_main", "q_right_main"):
            root.on_complete_actions.append(
                {
                    "type": "start_next_quest",
                    "target_quest_id": target,
                    "link_role": "main_next",
                }
            )
        left_main.stages[0].start_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "q_left_link",
                "link_role": "subquest",
            }
        )
        left_link.stages[0].start_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "q_deep_link",
                "link_role": "subquest",
            }
        )
        right_main.stages[0].start_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "q_right_link",
                "link_role": "subquest",
            }
        )

        widget = StoryMapWidget(workspace)
        try:
            self.assertEqual(widget.card_count, 6)
            self.assertEqual(
                [card.depth for card in widget.card_items], [0, 0, 0, 1, 2, 1]
            )
            self.assertEqual(
                [card.depth for card in widget.backbone_cards], [0, 0, 0]
            )

            by_id = {
                card.quest.id: card for card in widget.card_items
            }
            self.assertEqual(by_id["q_left_link"].link_direction, "left")
            self.assertEqual(by_id["q_deep_link"].link_direction, "left")
            self.assertEqual(by_id["q_right_link"].link_direction, "right")
            self.assertEqual(
                by_id["q_left_main"].subtree_direction, "left"
            )
            self.assertEqual(
                by_id["q_right_main"].subtree_direction, "right"
            )
            self.assertEqual(
                by_id["q_root"].accent_color.name(), ROOT_NODE_HEX
            )
            self.assertEqual(
                by_id["q_left_link"].accent_color.name(),
                LEVEL_ONE_NODE_HEX,
            )
            self.assertNotEqual(
                by_id["q_root"].accent_color.hue(),
                by_id["q_left_link"].accent_color.hue(),
            )
            self.assertGreater(
                by_id["q_left_link"].accent_color.saturation(),
                by_id["q_deep_link"].accent_color.saturation(),
            )

            saturations = [
                card.accent_color.saturation()
                for card in widget.card_items
            ]
            self.assertEqual(saturations[0], saturations[1])
            self.assertEqual(saturations[1], saturations[2])
            self.assertGreater(saturations[1], saturations[3])
            self.assertGreater(saturations[3], saturations[4])
            self.assertGreaterEqual(len(widget.edge_items), 5)

            widget.resize(1600, 1000)
            widget.show()
            self.app.processEvents()
            for card in widget.card_items:
                self.assertEqual(card.size().width(), CARD_WIDTH)
                self.assertEqual(card.size().height(), CARD_HEIGHT)
                self.assertEqual(card.width(), 250)
                self.assertEqual(card.height(), 135)

            rectangles = []
            for card in widget.card_items:
                top_left = card.mapTo(widget.canvas, QPoint(0, 0))
                rectangles.append(
                    (card.quest.id, QRect(top_left, card.size()))
                )
            for first in range(len(rectangles)):
                for second in range(first + 1, len(rectangles)):
                    left_id, left_rect = rectangles[first]
                    right_id, right_rect = rectangles[second]
                    self.assertFalse(
                        left_rect.intersects(right_rect),
                        f"Карточки {left_id} и {right_id} пересекаются",
                    )
        finally:
            widget.deleteLater()

    def test_story_map_breaks_cycles_and_handles_single_click(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QSignalSpy, QTest

        from qt_studio.ui.widgets.story_map import (
            CARD_HEIGHT,
            CARD_WIDTH,
            StoryMapWidget,
        )

        workspace = make_default_workspace("cycle_map_mod")
        first = workspace.quests[0]
        first.id = "q_a"
        first.title_ru = "Квест A"
        second = workspace.add_quest("Квест B")
        second.id = "q_b"
        second.title_ru = "Квест B"

        first.on_complete_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "q_b",
                "link_role": "main_next",
            }
        )
        second.on_complete_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "q_a",
                "link_role": "main_next",
            }
        )

        widget = StoryMapWidget(workspace)
        try:
            self.assertEqual(widget.card_count, 2)
            # Обратное ребро B -> A отброшено трёхцветным DFS.
            self.assertEqual(len(widget.edge_items), 1)
            for card in widget.card_items:
                self.assertEqual(card.size().width(), CARD_WIDTH)
                self.assertEqual(card.size().height(), CARD_HEIGHT)

            widget.resize(1100, 760)
            widget.show()
            self.app.processEvents()

            spy = QSignalSpy(widget.quest_open_requested)
            card = widget.card_by_quest[0]
            QTest.mouseClick(
                card,
                Qt.LeftButton,
                pos=card.rect().center(),
            )
            self.app.processEvents()
            self.assertEqual(spy.count(), 1)
            self.assertEqual(spy.at(0)[0], 0)
        finally:
            widget.deleteLater()

    def test_story_map_pans_with_middle_mouse_button(self) -> None:
        from PySide6.QtCore import QEvent, QPoint, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        from qt_studio.ui.widgets.story_map import StoryMapWidget

        workspace = make_default_workspace("pan_map_mod")
        previous = workspace.quests[0]
        previous.id = "pan_q0"
        for number in range(1, 10):
            quest = workspace.add_quest(f"Квест {number}")
            quest.id = f"pan_q{number}"
            previous.on_complete_actions.append(
                {
                    "type": "start_next_quest",
                    "target_quest_id": quest.id,
                    "link_role": "main_next",
                }
            )
            previous = quest

        widget = StoryMapWidget(workspace)
        try:
            widget.resize(500, 360)
            widget.show()
            self.app.processEvents()

            viewport = widget.scroll_area.viewport()
            hbar = widget.scroll_area.horizontalScrollBar()
            vbar = widget.scroll_area.verticalScrollBar()
            self.assertGreater(hbar.maximum(), 0)
            self.assertGreater(vbar.maximum(), 0)
            hbar.setValue(0)
            vbar.setValue(0)

            start = QPoint(250, 180)
            end = QPoint(190, 120)
            start_global = viewport.mapToGlobal(start)
            end_global = viewport.mapToGlobal(end)
            press = QMouseEvent(
                QEvent.MouseButtonPress,
                start,
                start_global,
                Qt.MiddleButton,
                Qt.MiddleButton,
                Qt.NoModifier,
            )
            QApplication.sendEvent(viewport, press)
            self.assertTrue(widget._panning)
            self.assertEqual(
                viewport.cursor().shape(), Qt.ClosedHandCursor
            )

            move = QMouseEvent(
                QEvent.MouseMove,
                end,
                end_global,
                Qt.NoButton,
                Qt.MiddleButton,
                Qt.NoModifier,
            )
            QApplication.sendEvent(viewport, move)
            self.assertEqual(hbar.value(), min(60, hbar.maximum()))
            self.assertEqual(vbar.value(), min(60, vbar.maximum()))

            release = QMouseEvent(
                QEvent.MouseButtonRelease,
                end,
                end_global,
                Qt.MiddleButton,
                Qt.NoButton,
                Qt.NoModifier,
            )
            QApplication.sendEvent(viewport, release)
            self.assertFalse(widget._panning)
            self.assertNotEqual(
                viewport.cursor().shape(), Qt.ClosedHandCursor
            )
        finally:
            widget.deleteLater()

    def test_reference_story_project_loads_with_multilevel_graph(self) -> None:
        from PySide6.QtCore import QPoint

        from qt_studio.ui.widgets.story_map import (
            LEVEL_ONE_NODE_HEX,
            ROOT_NODE_HEX,
            StoryMapWidget,
        )

        project_path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "my_story_mod_test.json"
        )
        workspace = load_workspace_json(project_path)
        widget = StoryMapWidget(workspace)
        try:
            self.assertEqual(widget.card_count, 9)
            depths = [card.depth for card in widget.card_items]
            self.assertEqual(depths.count(0), 3)
            self.assertEqual(depths.count(1), 5)
            self.assertEqual(depths.count(2), 1)

            root_card = widget.card_by_quest[
                next(
                    index
                    for index, quest in enumerate(workspace.quests)
                    if quest.id == "starter_quest"
                )
            ]
            link_card = widget.card_by_quest[
                next(
                    index
                    for index, quest in enumerate(workspace.quests)
                    if quest.id == "esc_link_1"
                )
            ]
            deep_card = widget.card_by_quest[
                next(
                    index
                    for index, quest in enumerate(workspace.quests)
                    if quest.id == "esc_link_3_child"
                )
            ]
            self.assertEqual(root_card.accent_color.name(), ROOT_NODE_HEX)
            self.assertEqual(
                link_card.accent_color.name(), LEVEL_ONE_NODE_HEX
            )
            self.assertLess(
                deep_card.accent_color.saturation(),
                link_card.accent_color.saturation(),
            )

            widget.resize(1600, 1000)
            widget.show()
            self.app.processEvents()

            left_first_level = [
                card
                for card in widget.card_items
                if card.depth == 1 and getattr(card, "side", "") == "left"
            ]
            self.assertGreaterEqual(len(left_first_level), 2)
            left_x = {
                card.mapTo(widget.canvas, QPoint(0, 0)).x()
                for card in left_first_level
            }
            self.assertEqual(len(left_x), 1)

            link_three = widget.card_by_quest[
                next(
                    index
                    for index, quest in enumerate(workspace.quests)
                    if quest.id == "esc_link_3"
                )
            ]
            self.assertEqual(getattr(link_three, "side", ""), "left")
            self.assertEqual(
                link_three.mapTo(widget.canvas, QPoint(0, 0)).x(),
                next(iter(left_x)),
            )
            self.assertLess(
                deep_card.mapTo(widget.canvas, QPoint(0, 0)).x(),
                link_three.mapTo(widget.canvas, QPoint(0, 0)).x(),
            )
            for card in widget.card_items:
                self.assertLessEqual(
                    card.description_label.maximumHeight(), 32
                )
                self.assertLessEqual(
                    card.description_label.geometry().bottom(),
                    card.contentsRect().bottom(),
                )
        finally:
            widget.deleteLater()

    def test_long_chain_stress_project_layout_and_scroll(self) -> None:
        from PySide6.QtCore import QPoint, QRect

        from qt_studio.ui.widgets.story_map import StoryMapWidget

        project_path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "long_chain_stress_test.json"
        )
        workspace = load_workspace_json(project_path)
        widget = StoryMapWidget(workspace)
        try:
            widget.resize(1600, 1000)
            widget.show()
            self.app.processEvents()
            widget.canvas.repaint()
            pixmap = widget.canvas.grab()
            self.assertFalse(pixmap.isNull())
            self.assertEqual(widget.card_count, len(workspace.quests))

            main_ids = {
                "ch1_arrival",
                "ch2_recon",
                "ch3_intercept",
                "ch4a_assault",
                "ch4b_stealth",
                "ch5_hq",
                "ch6_breakthrough",
                "ch7_lab",
                "ch8_final",
            }
            card_ids = {card.quest.id for card in widget.card_items}
            self.assertTrue(main_ids.issubset(card_ids))
            self.assertEqual(
                len([quest for quest in workspace.quests if quest.id in main_ids]),
                9,
            )

            rectangles = []
            for card in widget.card_items:
                top_left = card.mapTo(widget.canvas, QPoint(0, 0))
                rect = QRect(top_left, card.size())
                rectangles.append((card.quest.id, rect))
                self.assertGreaterEqual(rect.left(), 0)
                self.assertGreaterEqual(rect.top(), 0)
                self.assertLessEqual(
                    rect.right(), widget.canvas.width(), card.quest.id
                )
                self.assertLessEqual(
                    rect.bottom(), widget.canvas.height(), card.quest.id
                )
            for first in range(len(rectangles)):
                for second in range(first + 1, len(rectangles)):
                    left_id, left_rect = rectangles[first]
                    right_id, right_rect = rectangles[second]
                    self.assertFalse(
                        left_rect.intersects(right_rect),
                        f"Карточки {left_id} и {right_id} пересекаются",
                    )

            # Высота длинного холста больше стандартного окна и прокручивается.
            self.assertGreater(widget.canvas.height(), 900)
            viewport_height = widget.scroll_area.viewport().height()
            self.assertGreater(widget.canvas.height(), viewport_height)
            vbar = widget.scroll_area.verticalScrollBar()
            self.assertTrue(vbar.isVisible())
            self.assertGreater(vbar.maximum(), 0)
            vbar.setValue(vbar.maximum())
            self.app.processEvents()
            self.assertEqual(vbar.value(), vbar.maximum())

            def segments_overlap(first_segment, second_segment) -> bool:
                (a1, a2), (b1, b2) = first_segment, second_segment
                if a1.y() == a2.y() == b1.y() == b2.y():
                    lo1, hi1 = sorted((a1.x(), a2.x()))
                    lo2, hi2 = sorted((b1.x(), b2.x()))
                    return max(lo1, lo2) < min(hi1, hi2)
                if a1.x() == a2.x() == b1.x() == b2.x():
                    lo1, hi1 = sorted((a1.y(), a2.y()))
                    lo2, hi2 = sorted((b1.y(), b2.y()))
                    return max(lo1, lo2) < min(hi1, hi2)
                return False

            # Стрелки схождения (4А/4Б -> Глава 5) не должны наезжать друг на друга.
            paths = widget.canvas.main_edge_paths()
            converging: dict[str, list[tuple[str, list]]] = {}
            for parent_id, child_id, segments in paths:
                converging.setdefault(child_id, []).append(
                    (parent_id, segments)
                )
            self.assertEqual(len(converging.get("ch5_hq", [])), 2)
            for child_id, items in converging.items():
                for first in range(len(items)):
                    for second in range(first + 1, len(items)):
                        for first_segment in items[first][1]:
                            for second_segment in items[second][1]:
                                self.assertFalse(
                                    segments_overlap(
                                        first_segment, second_segment
                                    ),
                                    "Стрелки схождения в "
                                    f"{child_id} наезжают друг на друга",
                                )
        finally:
            widget.deleteLater()

    def test_story_map_reference_is_symmetric_and_paints(self) -> None:
        from PySide6.QtCore import QPoint, QRect

        from qt_studio.ui.widgets.story_map import StoryMapWidget

        project_path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "my_story_mod_test.json"
        )
        workspace = load_workspace_json(project_path)
        widget = StoryMapWidget(workspace)
        try:
            widget.resize(1600, 1000)
            widget.show()
            self.app.processEvents()

            def card_for(quest_id: str):
                index = next(
                    position
                    for position, quest in enumerate(workspace.quests)
                    if quest.id == quest_id
                )
                return widget.card_by_quest[index]

            first = card_for("starter_quest")
            second = card_for("vtoroy_kvest")
            third = card_for("tretiy_kvest")

            # Первый основной квест — строго на оси симметрии холста.
            self.assertEqual(first.geometry().center().x(), widget.center_x)
            self.assertEqual(first.geometry().center().x(), widget.canvas.width() // 2)
            # Второй и третий основные квесты — симметричная развилка.
            self.assertLessEqual(
                abs(
                    (second.geometry().center().x()
                     + third.geometry().center().x()) / 2
                    - first.geometry().center().x()
                ),
                2,
            )

            rectangles = []
            for card in widget.card_items:
                top_left = card.mapTo(widget.canvas, QPoint(0, 0))
                rectangles.append(
                    (card.quest.id, QRect(top_left, card.size()))
                )
            for first_index in range(len(rectangles)):
                for second_index in range(first_index + 1, len(rectangles)):
                    left_id, left_rect = rectangles[first_index]
                    right_id, right_rect = rectangles[second_index]
                    self.assertFalse(
                        left_rect.intersects(right_rect),
                        f"Карточки {left_id} и {right_id} пересекаются",
                    )

            # paintEvent холста и grab() выполняются без ошибок.
            pixmap = widget.canvas.grab()
            self.assertFalse(pixmap.isNull())
            self.assertFalse(widget.grab().isNull())
        finally:
            widget.deleteLater()

    def test_give_task_does_not_create_story_map_edges(self) -> None:
        from qt_studio.ui.widgets.story_map import StoryMapWidget

        workspace = make_default_workspace("give_task_map_mod")
        root = workspace.quests[0]
        root.id = "q_root"
        root.title_ru = "Корень"
        given = workspace.add_quest("Выдаваемый")
        given.id = "q_given"
        linked = workspace.add_quest("Привязанное звено")
        linked.id = "q_linked"

        # give_task в диалоге взятия не является ребром графа сюжета.
        root.take_dialog.phrases[0].actions.append(
            {"type": "give_task", "task_id": "q_given"}
        )
        # start_next_quest из on_init_actions должен построить ребро.
        root.on_init_actions.append(
            {
                "type": "start_next_quest",
                "target_quest_id": "q_linked",
                "link_role": "subquest",
            }
        )

        widget = StoryMapWidget(workspace)
        try:
            self.assertEqual(widget.card_count, 3)
            self.assertEqual(len(widget.edge_items), 1)
            self.assertEqual(widget.card_by_quest[0].depth, 0)
            self.assertEqual(widget.card_by_quest[1].depth, 0)
            self.assertEqual(widget.card_by_quest[2].depth, 1)
        finally:
            widget.deleteLater()

    def test_default_complete_info_falls_back_to_quest_id(self) -> None:
        workspace = make_default_workspace("auto_info_mod")
        workspace.quests[0].complete_info = ""
        built = build_mod_project(workspace).quests["starter_quest"]
        self.assertEqual(built.complete_info, "starter_quest_done")


class FreeDialogsTests(unittest.TestCase):
    """Свободные диалоги NPC (``task_id=None``)."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_free_dialog_widget_placeholder_rename_and_right_panel(self) -> None:
        from qt_studio.ui.widgets.free_dialogs import FreeDialogsWidget

        workspace = make_default_workspace("free_ui_mod")
        widget = FreeDialogsWidget(workspace)
        try:
            self.assertIs(
                widget.center_stack.currentWidget(), widget.placeholder
            )
            self.assertFalse(widget.right_panel.isHidden())

            dialog = widget.add_dialog()
            self.app.processEvents()
            self.assertIs(
                widget.center_stack.currentWidget(), widget.center_scroll
            )
            widget.id_edit.setText("renamed_dialog")
            self.app.processEvents()
            self.assertEqual(dialog.id, "renamed_dialog")
            self.assertEqual(workspace.free_dialogs[0].id, "renamed_dialog")
            self.assertIn(
                "renamed_dialog", widget.dialog_list.item(0).text()
            )
        finally:
            widget.deleteLater()

    def test_phrase_editor_actions_stay_visible_and_unsquashed(self) -> None:
        from qt_studio.ui.app import MainWindow
        from qt_studio.ui.widgets.rule_rows import ActionRuleRow, ConditionRuleRow

        window = MainWindow()
        try:
            window.resize(1200, 800)
            window.show()
            window._switch_mode("free_dialogs")
            self.app.processEvents()
            page = window.free_dialogs_page
            page.add_dialog()
            self.app.processEvents()
            tree = page.tree
            tree.tree.setCurrentItem(tree.tree.topLevelItem(0))
            self.app.processEvents()
            self.assertTrue(tree.conditions.rows_container.isHidden())
            self.assertTrue(tree.actions.rows_container.isHidden())
            self.assertGreaterEqual(tree.conditions.add_button.height(), 24)
            self.assertGreaterEqual(tree.actions.add_button.height(), 24)
            condition = tree.conditions.add_row(
                {"type": "has_info", "info": "phrase_rule_ready"}
            )
            action = tree.actions.add_row(
                {"type": "give_info", "info": "phrase_action_done"}
            )
            self.app.processEvents()

            self.assertIsInstance(condition, ConditionRuleRow)
            self.assertIsInstance(action, ActionRuleRow)
            self.assertTrue(page.center_scroll.widgetResizable())
            self.assertFalse(hasattr(tree, "editor_scroll"))
            self.assertIs(tree.editor_card.parent(), tree)
            self.assertGreaterEqual(tree.conditions.height(), 30)
            self.assertGreaterEqual(tree.actions.height(), 30)
            self.assertGreaterEqual(tree.conditions.add_button.height(), 24)
            self.assertGreaterEqual(tree.actions.add_button.height(), 24)
            self.assertGreaterEqual(condition.height(), 24)
            self.assertGreaterEqual(action.height(), 24)
            self.assertFalse(tree.conditions.rows_container.isHidden())
            self.assertFalse(tree.actions.rows_container.isHidden())
        finally:
            window.is_dirty = False
            window.close()
            window.deleteLater()

    def test_one_time_free_dialog_adds_done_info(self) -> None:
        workspace = make_default_workspace("one_time_mod")
        dialog = workspace.add_free_dialog()
        dialog.mode = "one_time"

        project = build_mod_project(workspace)
        built = project.dialogs[dialog.id]
        done_info = f"{dialog.id}_done"
        self.assertTrue(
            any(
                isinstance(item, DontHasInfo)
                and item.info == done_info
                for item in built.preconditions
            )
        )
        self.assertTrue(
            any(
                isinstance(action, GiveInfo) and action.info == done_info
                for phrase in built.phrases.values()
                for action in phrase.actions
            )
        )

    def test_side_task_once_free_dialog_compiles_without_map_marker(self) -> None:
        workspace = make_default_workspace("side_task_mod")
        dialog = workspace.add_free_dialog()
        dialog.mode = "side_task_once"
        dialog.task_title_ru = "Собрать артефакты"
        dialog.task_descr_ru = "Найдите артефакты по всей Зоне."
        dialog.task_target_alias = ""

        project = build_mod_project(workspace)
        task_id = f"{dialog.id}_task"
        self.assertIn(task_id, project.quests)
        self.assertEqual(project.dialogs[dialog.id].task_id, task_id)
        quest = project.quests[task_id]
        self.assertTrue(quest.is_storyline)
        self.assertEqual(quest.title_ru, "Собрать артефакты")
        self.assertEqual(len(quest.stages), 1)
        stage = quest.stages[0]
        self.assertFalse(stage.target_alias)

    def test_side_task_once_ui_flow_saves_give_and_complete(self) -> None:
        from aqm import CompleteTask, GiveMoney, GiveTask, TakeItem
        from qt_studio.ui.widgets.free_dialogs import FreeDialogsWidget

        workspace = make_default_workspace("side_flow_mod")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        workspace.add_to_palette("items", "itm_pda_common", "ПДА")
        widget = FreeDialogsWidget(workspace)
        try:
            dialog = widget.add_dialog()
            widget.id_edit.setText("side_dialog")
            widget.mode_combo.setCurrentIndex(
                widget.mode_combo.findData("side_task_once")
            )
            widget.npc_edit.set_value("esc_2_12_stalker_wolf")
            widget.task_title_edit.setText("Помощь Волку")
            self.app.processEvents()

            offer = PhraseNode(id="p_offer", speaker="npc", text_ru="Есть работа?")
            agree = PhraseNode(id="p_agree", speaker="actor", text_ru="Да")
            turnin = PhraseNode(id="p_turnin", speaker="actor", text_ru="Вот ПДА")
            dialog.phrases = [offer, agree, turnin]
            widget.tree.set_dialog(dialog)

            widget.tree.tree.setCurrentItem(widget.tree.tree.topLevelItem(1))
            self.app.processEvents()
            give_row = widget.tree.actions.add_row({"type": "give_task"})
            self.assertEqual(give_row.data()["task_id"], "side_dialog_task")

            widget.tree.tree.setCurrentItem(widget.tree.tree.topLevelItem(2))
            self.app.processEvents()
            widget.tree.actions.add_row({"type": "complete_task"})
            widget.tree.actions.add_row(
                {
                    "type": "take_item",
                    "item_alias": "itm_pda_common",
                    "count": 1,
                }
            )
            widget.tree.actions.add_row({"type": "give_money", "amount": 500})
            self.app.processEvents()
        finally:
            widget.deleteLater()

        project = build_mod_project(workspace)
        task_id = "side_dialog_task"
        built = project.dialogs["side_dialog"]
        actions = [
            action
            for phrase in built.phrases.values()
            for action in phrase.actions
        ]
        self.assertTrue(
            any(
                isinstance(action, GiveTask) and action.task_id == task_id
                for action in actions
            )
        )
        self.assertTrue(
            any(
                isinstance(action, CompleteTask) and action.task_id == task_id
                for action in actions
            )
        )
        self.assertTrue(any(isinstance(action, TakeItem) for action in actions))
        self.assertTrue(any(isinstance(action, GiveMoney) for action in actions))
        quest = project.quests[task_id]
        self.assertEqual(quest.npc_id, "esc_2_12_stalker_wolf")
        self.assertEqual(quest.giver_npc_id, "esc_2_12_stalker_wolf")
        self.assertEqual(quest.dialog_id, "side_dialog")

        code = generate_python_code(workspace)
        namespace: dict[str, object] = {}
        exec(code, namespace)  # noqa: S102 - проверяем экспорт
        exported = namespace["create_project"]()
        exported_actions = [
            action
            for phrase in exported.dialogs["side_dialog"].phrases.values()
            for action in phrase.actions
        ]
        self.assertTrue(
            any(
                isinstance(action, GiveTask) and action.task_id == task_id
                for action in exported_actions
            )
        )
        self.assertTrue(
            any(
                isinstance(action, CompleteTask) and action.task_id == task_id
                for action in exported_actions
            )
        )
        self.assertEqual(
            exported.quests[task_id].npc_id, "esc_2_12_stalker_wolf"
        )

    def test_free_dialog_widget_json_compile_and_import(self) -> None:
        from qt_studio.core.importer import import_python_script
        from qt_studio.ui.widgets.free_dialogs import FreeDialogsWidget

        workspace = make_default_workspace("free_mod")
        widget = FreeDialogsWidget(workspace)
        try:
            dialog = widget.add_dialog()
            self.assertEqual(len(workspace.free_dialogs), 1)
            widget.npc_edit.set_value("esc_2_12_stalker_wolf")
            self.app.processEvents()
            self.assertEqual(dialog.npc_id, "esc_2_12_stalker_wolf")
            widget.tree.add_npc_phrase()
            self.assertEqual(len(dialog.phrases), 2)
        finally:
            widget.deleteLater()

        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "free.json"
            save_workspace_json(workspace, json_path)
            loaded = load_workspace_json(json_path)
            self.assertEqual(len(loaded.free_dialogs), 1)
            self.assertEqual(
                loaded.free_dialogs[0].npc_id, "esc_2_12_stalker_wolf"
            )

            project = build_mod_project(loaded)
            free_id = loaded.free_dialogs[0].id
            self.assertIn(free_id, project.dialogs)
            self.assertIsNone(project.dialogs[free_id].task_id)

            code = generate_python_code(loaded)
            namespace: dict[str, object] = {}
            exec(code, namespace)  # noqa: S102 - проверяем экспорт
            exported = namespace["create_project"]()
            self.assertIsNone(exported.dialogs[free_id].task_id)

            py_path = Path(tmp) / "free_project.py"
            py_path.write_text(code, encoding="utf-8")
            reimported = import_python_script(py_path)
            self.assertEqual(len(reimported.free_dialogs), 1)
            self.assertEqual(reimported.free_dialogs[0].id, free_id)
            self.assertIsNone(
                build_mod_project(reimported).dialogs[free_id].task_id
            )


class MergePanelTests(unittest.TestCase):
    """Проверка конфликтов и слияние .json + .py проектов."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_merge_files_detect_conflicts_and_merge(self) -> None:
        from qt_studio.ui.widgets.merge_panel import MergePanel

        chapter_py = make_default_workspace("merge_a")
        chapter_py.quests[0].id = "shared_quest"
        chapter_py.quests[0].title_ru = "Общий квест"
        chapter_json = make_default_workspace("merge_b")
        chapter_json.quests[0].id = "shared_quest"
        chapter_json.quests[0].title_ru = "Общий квест 2"

        target = make_default_workspace("target_mod")
        panel = MergePanel(target)
        with tempfile.TemporaryDirectory() as tmp:
            py_path = Path(tmp) / "merge_a.py"
            py_path.write_text(
                generate_python_code(chapter_py), encoding="utf-8"
            )
            json_path = Path(tmp) / "merge_b.json"
            save_workspace_json(chapter_json, json_path)
            try:
                self.assertTrue(panel.add_file(py_path))
                self.assertTrue(panel.add_file(json_path))
                report = panel.check_compatibility()
                self.assertTrue(report.issues)
                log = panel.log.toPlainText()
                self.assertIn("shared_quest", log)

                added = panel.merge_into_workspace()
                self.assertGreater(added, 0)
                ids = [quest.id for quest in target.quests]
                self.assertEqual(len(ids), 3)
                self.assertIn("shared_quest", ids)
                self.assertTrue(
                    any(item.startswith("merge_b_") for item in ids), ids
                )
            finally:
                panel.deleteLater()


class BuildPanelBlock4ATests(unittest.TestCase):
    """Блок 4А: чистая вкладка «Сборка» и вкладки квестов в стиле браузера."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_view_menu_hides_panel_toggle_actions(self) -> None:
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            view_menu = next(
                action.menu()
                for action in window.menuBar().actions()
                if action.text() == "Вид"
            )
            self.assertIsNotNone(view_menu)
            toggle_actions = [
                action
                for action in view_menu.actions()
                if action.text().startswith("Показать")
            ]
            self.assertTrue(toggle_actions)
            for action in toggle_actions:
                self.assertFalse(action.isVisible(), action.text())
            self.assertFalse(window.show_db_action.isVisible())
            self.assertFalse(window.show_palette_action.isVisible())
            self.assertFalse(window.show_build_action.isVisible())
        finally:
            window.close()

    def test_build_panel_has_two_columns_and_no_single_build(self) -> None:
        from PySide6.QtGui import QTextOption
        from PySide6.QtWidgets import (
            QLabel,
            QPlainTextEdit,
            QPushButton,
            QScrollArea,
            QSplitter,
        )

        from qt_studio.ui.widgets.build_panel import BuildPanel

        panel = BuildPanel(make_default_workspace("layout_mod"))
        try:
            self.assertFalse(hasattr(panel, "single_combo"))
            self.assertFalse(hasattr(panel, "single_build_button"))
            self.assertFalse(hasattr(panel, "run_single_build"))
            texts = [
                label.text()
                for label in panel.findChildren(QLabel)
            ]
            self.assertFalse(
                any("Выборочная сборка" in text for text in texts), texts
            )
            button_texts = [
                button.text() for button in panel.findChildren(QPushButton)
            ]
            self.assertNotIn("Собрать выбранное", button_texts)
            self.assertIn("Проверить проект", button_texts)
            self.assertIn("Собрать весь проект", button_texts)

            splitter = panel.findChild(QSplitter, "buildSplitter")
            self.assertIsNotNone(splitter)
            assert splitter is not None
            self.assertEqual(splitter.count(), 2)

            scroll = panel.findChild(QScrollArea, "buildScroll")
            self.assertIsNotNone(scroll)
            assert scroll is not None
            self.assertTrue(scroll.widgetResizable())
            self.assertGreaterEqual(scroll.minimumWidth(), 440)
            self.assertGreaterEqual(panel.log.minimumHeight(), 180)
            self.assertEqual(
                panel.log.lineWrapMode(), QPlainTextEdit.WidgetWidth
            )
            self.assertEqual(
                panel.log.wordWrapMode(),
                QTextOption.WrapAtWordBoundaryOrAnywhere,
            )
            self.assertGreaterEqual(
                panel.merge_panel.files_list.minimumHeight(), 56
            )
            self.assertLessEqual(
                panel.merge_panel.files_list.maximumHeight(), 68
            )
            self.assertTrue(
                all(
                    label.wordWrap()
                    for label in panel.content.findChildren(QLabel)
                )
            )

            panel.resize(1440, 900)
            panel.show()
            self.app.processEvents()
            self.assertIs(splitter.widget(0), scroll)
            self.assertIs(splitter.widget(1), panel.log.parentWidget())
            self.assertGreater(panel.log.width(), 0)
            self.assertGreater(panel.log.height(), 0)
            sizes = splitter.sizes()
            total = sum(sizes)
            self.assertAlmostEqual(sizes[0] / total, 0.45, delta=0.03)
            self.assertAlmostEqual(sizes[1] / total, 0.55, delta=0.03)
        finally:
            panel.isVisible() and panel.hide()
            panel.deleteLater()

    def test_tabs_open_first_quest_and_story_map_single_click(self) -> None:
        from PySide6.QtWidgets import QTabBar, QToolButton

        from qt_studio.ui.app import MainWindow

        workspace = make_default_workspace("browser_tabs_mod")
        workspace.add_quest("Второй квест")
        workspace.add_quest("Третий квест")
        window = MainWindow()
        try:
            window.set_workspace(workspace)
            self.assertEqual(window.quest_count, 3)
            self.assertEqual(window.tabs.count(), 2)
            self.assertEqual(window.open_quest_tabs, [0])
            self.assertEqual(
                window.tabs.tabText(0), workspace.quests[0].title_ru
            )
            self.assertEqual(window.tabs.currentIndex(), 0)

            cards = window.story_page.cards
            self.assertEqual(len(cards), 3)
            cards[1].activated.emit(1)
            self.app.processEvents()
            self.assertEqual(window.open_quest_tabs, [0, 1])
            self.assertEqual(window.tabs.count(), 3)
            self.assertIs(window.stack.currentWidget(), window.editors[1])
            self.assertEqual(window.workspace.active_quest_index, 1)

            cards[1].activated.emit(1)
            self.app.processEvents()
            self.assertEqual(window.open_quest_tabs, [0, 1])
            self.assertEqual(window.tabs.count(), 3)

            row = window._tab_row_for_editor(1)
            close_container = window.tabs.tabButton(row, QTabBar.RightSide)
            self.assertIsNotNone(close_container)
            assert close_container is not None
            close_button = close_container.findChild(
                QToolButton, "tabCloseButton"
            )
            self.assertIsNotNone(close_button)
            assert close_button is not None
            self.assertEqual(close_button.text(), "✕")
            self.assertEqual(close_button.size().width(), 18)
            close_button.click()
            self.app.processEvents()
            self.assertEqual(len(window.workspace.quests), 3)
            self.assertEqual(window.open_quest_tabs, [0])
            self.assertEqual(window.tabs.count(), 2)

            first_row = window._tab_row_for_editor(0)
            first_container = window.tabs.tabButton(
                first_row, QTabBar.RightSide
            )
            self.assertIsNotNone(first_container)
            assert first_container is not None
            first_close = first_container.findChild(
                QToolButton, "tabCloseButton"
            )
            self.assertIsNotNone(first_close)
            assert first_close is not None
            first_close.click()
            self.app.processEvents()
            self.assertEqual(len(window.workspace.quests), 3)
            self.assertEqual(window.tabs.count(), 1)
            self.assertIs(window.stack.currentWidget(), window.empty_page)
            self.assertIn(
                "Откройте нужный квест одинарным кликом",
                window.empty_hint.text(),
            )
            self.assertIn(
                "Откройте нужный квест",
                window.statusBar().currentMessage(),
            )
        finally:
            window.is_dirty = False
            window.close()

    def test_merge_section_inside_build_panel_writes_to_single_log(self) -> None:
        from qt_studio.ui.widgets.build_panel import BuildPanel

        chapter_py = make_default_workspace("merge_py_panel")
        chapter_py.quests[0].id = "shared_quest"
        chapter_py.quests[0].title_ru = "Общий квест"
        chapter_json = make_default_workspace("merge_json_panel")
        chapter_json.quests[0].id = "shared_quest"
        chapter_json.quests[0].title_ru = "Общий квест 2"

        target = make_default_workspace("target_panel_mod")
        panel = BuildPanel(target)
        with tempfile.TemporaryDirectory() as tmp:
            py_path = Path(tmp) / "merge_panel.py"
            py_path.write_text(
                generate_python_code(chapter_py), encoding="utf-8"
            )
            json_path = Path(tmp) / "merge_panel.json"
            save_workspace_json(chapter_json, json_path)
            try:
                self.assertTrue(panel.merge_panel.add_file(py_path))
                self.assertTrue(panel.merge_panel.add_file(json_path))
                report = panel.merge_panel.check_compatibility()
                self.assertTrue(report.issues)
                self.assertIn("shared_quest", panel.log.toPlainText())

                added = panel.merge_panel.merge_into_workspace()
                self.assertGreater(added, 0)
                self.assertIn("Объединено", panel.log.toPlainText())
            finally:
                panel.deleteLater()


class FullUiRegressionTests(unittest.TestCase):
    """Сквозной UI-прогон всех трёх эталонных сценариев."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_all_reference_scripts_open_with_system_tabs(self) -> None:
        from qt_studio.ui.app import MainWindow

        for name in (
            "build_story_relay.py",
            "custom_npc_quest.py",
            "build_golden_test.py",
        ):
            window = MainWindow()
            try:
                self.assertTrue(window._on_import_py(PROJECT_ROOT / "examples" / name))
                expected_tabs = 2 if window.quest_count else 1
                self.assertEqual(window.tabs.count(), expected_tabs)
                self.assertEqual(
                    window.open_quest_tabs,
                    [0] if window.quest_count else [],
                )
                tab_texts = {
                    window.tabs.tabText(i)
                    for i in range(window.tabs.count())
                }
                for mode, text in (
                    ("story", "Карта сюжета"),
                    ("free_dialogs", "Свободные диалоги"),
                    ("code", "Код (.py)"),
                    ("build", "Сборка"),
                ):
                    self.assertNotIn(text, tab_texts)
                    self.assertIn(mode, window.mode_buttons)
                    self.assertEqual(window.mode_buttons[mode].text(), text)
                self.assertEqual(len(window.mode_buttons), 5)
                self.assertNotIn("merge", window.mode_buttons)
                window._switch_mode("story")
                self.app.processEvents()
                self.assertIs(window.stack.currentWidget(), window.story_page)
                self.assertEqual(
                    window.story_page.card_count, window.quest_count
                )
                window._switch_mode("free_dialogs")
                self.app.processEvents()
                self.assertIs(
                    window.stack.currentWidget(), window.free_dialogs_page
                )
                self.assertFalse(
                    window.free_dialogs_page.right_panel.isHidden()
                )
                window.show_build_panel()
                self.assertIs(window.stack.currentWidget(), window.build_page)
                self.assertTrue(window.mode_buttons["build"].isChecked())
                self.assertTrue(
                    hasattr(window.build_page, "merge_panel")
                )
                window._switch_mode("code")
                self.assertIs(window.stack.currentWidget(), window.code_page)
                window._switch_mode("quests")
                self.assertIs(
                    window.stack.currentWidget(), window.quest_editor(0)
                )
                self.assertTrue(
                    window.workspace.quests, f"{name}: нет квестов"
                )
            finally:
                window.close()


class CascadeDeleteAndHighlightTests(unittest.TestCase):
    """Каскадное удаление квестов, подсветка схемы и удаление диалогов."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _three_chapter_workspace(name: str = "cascade_mod"):
        workspace = make_default_workspace(name)
        first = workspace.quests[0]
        first.id = "chapter_1"
        first.title_ru = "Глава 1"
        first.complete_info = "chapter_1_done"
        second = workspace.add_quest("Глава 2")
        second.id = "chapter_2"
        second.title_ru = "Глава 2"
        second.complete_info = "chapter_2_done"
        second.link_after_quest(first)
        third = workspace.add_quest("Глава 3")
        third.id = "chapter_3"
        third.title_ru = "Глава 3"
        third.complete_info = "chapter_3_done"
        third.link_after_quest(second)
        first.on_complete_actions.append(
            {"type": "start_next_quest", "target_quest_id": "chapter_2"}
        )
        second.on_complete_actions.append(
            {"type": "start_next_quest", "target_quest_id": "chapter_3"}
        )
        second.stages[0].start_actions.append(
            {"type": "give_info", "info": "chapter_2_bonus"}
        )
        for info in (
            "chapter_1_done",
            "chapter_2_done",
            "chapter_3_done",
            "chapter_2_bonus",
        ):
            workspace.add_info_portion(info)
        return workspace

    def test_leaf_delete_keeps_parent_clean(self) -> None:
        from qt_studio.core.quest_deletion import (
            analyze_cascade_delete,
            execute_cascade_delete,
        )

        workspace = self._three_chapter_workspace("leaf_delete_mod")
        plan = analyze_cascade_delete(workspace, "chapter_3")
        self.assertEqual(plan.cascade_quest_ids, ["chapter_3"])
        self.assertEqual(plan.parent_quest_ids, ["chapter_2"])
        self.assertIn("chapter_3_done", plan.cascade_info_portions)
        self.assertNotIn("chapter_2_done", plan.cascade_info_portions)

        execute_cascade_delete(workspace, plan)
        self.assertEqual(
            [quest.id for quest in workspace.quests],
            ["chapter_1", "chapter_2"],
        )
        parent = workspace.quests[1]
        self.assertEqual(parent.complete_info, "chapter_2_done")
        self.assertFalse(
            any(
                action.get("type") == "start_next_quest"
                and action.get("target_quest_id") == "chapter_3"
                for action in parent.on_complete_actions
            )
        )
        self.assertNotIn("chapter_3_done", workspace.info_portions)
        self.assertIn("chapter_2_done", workspace.info_portions)

    def test_intermediate_cascade_and_diamond_protection(self) -> None:
        from qt_studio.core.quest_deletion import (
            analyze_cascade_delete,
            execute_cascade_delete,
        )

        workspace = self._three_chapter_workspace("cascade_mid_mod")
        plan = analyze_cascade_delete(workspace, "chapter_2")
        self.assertEqual(
            plan.cascade_quest_ids, ["chapter_2", "chapter_3"]
        )
        self.assertEqual(plan.parent_quest_ids, ["chapter_1"])
        execute_cascade_delete(workspace, plan)
        self.assertEqual([quest.id for quest in workspace.quests], ["chapter_1"])
        self.assertEqual(workspace.quests[0].complete_info, "chapter_1_done")
        self.assertFalse(
            any(
                action.get("type") == "start_next_quest"
                and action.get("target_quest_id") in {"chapter_2", "chapter_3"}
                for action in workspace.quests[0].on_complete_actions
            )
        )
        self.assertIn("chapter_1_done", workspace.info_portions)
        for info in ("chapter_2_done", "chapter_3_done", "chapter_2_bonus"):
            self.assertNotIn(info, workspace.info_portions)

        diamond = make_default_workspace("diamond_mod")
        root = diamond.quests[0]
        root.id = "d_root"
        root.complete_info = "d_root_done"
        left = diamond.add_quest("Левая ветка")
        left.id = "d_left"
        left.complete_info = "d_left_done"
        right = diamond.add_quest("Правая ветка")
        right.id = "d_right"
        right.complete_info = "d_right_done"
        common = diamond.add_quest("Общий потомок")
        common.id = "d_common"
        common.complete_info = "d_common_done"
        root.on_complete_actions.extend(
            [
                {"type": "start_next_quest", "target_quest_id": "d_left"},
                {"type": "start_next_quest", "target_quest_id": "d_right"},
            ]
        )
        left.on_complete_actions.append(
            {"type": "start_next_quest", "target_quest_id": "d_common"}
        )
        right.on_complete_actions.append(
            {"type": "start_next_quest", "target_quest_id": "d_common"}
        )
        common.take_dialog.phrases[0].conditions.append(
            {"type": "has_info", "info": "d_left_done"}
        )
        for info in ("d_left_done", "d_common_done"):
            diamond.add_info_portion(info)

        diamond_plan = analyze_cascade_delete(diamond, "d_left")
        self.assertEqual(diamond_plan.cascade_quest_ids, ["d_left"])
        self.assertEqual(diamond_plan.detached_quest_ids, ["d_common"])
        self.assertNotIn("d_common_done", diamond_plan.cascade_info_portions)
        execute_cascade_delete(diamond, diamond_plan)
        self.assertEqual(
            [quest.id for quest in diamond.quests],
            ["d_root", "d_right", "d_common"],
        )
        self.assertTrue(
            any(
                action.get("target_quest_id") == "d_common"
                for action in diamond.quests[1].on_complete_actions
            )
        )
        self.assertFalse(
            any(
                condition.get("info") == "d_left_done"
                for condition in diamond.quests[2]
                .take_dialog.phrases[0].conditions
            )
        )

    def test_story_map_delete_highlight_and_dialog(self) -> None:
        from PySide6.QtTest import QSignalSpy

        from qt_studio.ui.widgets.story_map import (
            DeleteQuestDialog,
            StoryMapWidget,
        )

        workspace = self._three_chapter_workspace("highlight_mod")
        widget = StoryMapWidget(workspace)
        try:
            widget.set_delete_highlight_ids(
                {"chapter_2", "chapter_3"}, {"chapter_1"}
            )
            by_id = {card.quest.id: card for card in widget.card_items}
            self.assertEqual(by_id["chapter_2"].delete_state, "delete")
            self.assertEqual(by_id["chapter_3"].delete_state, "delete")
            self.assertIn(
                "БУДЕТ УДАЛЕНО", by_id["chapter_2"].delete_badge.text()
            )
            self.assertEqual(by_id["chapter_1"].delete_state, "parent")
            self.assertIn(
                "Отвяжется", by_id["chapter_1"].delete_badge.text()
            )

            spy = QSignalSpy(widget.quest_open_requested)
            target_index = next(
                index
                for index, quest in enumerate(workspace.quests)
                if quest.id == "chapter_2"
            )
            widget.open_quest(target_index)
            self.assertEqual(spy.count(), 0)
            widget.clear_delete_highlight()
            widget.open_quest(target_index)
            self.assertEqual(spy.count(), 1)
        finally:
            widget.deleteLater()

        dialog_workspace = self._three_chapter_workspace("dialog_mod")
        dialog = DeleteQuestDialog(dialog_workspace, "chapter_2")
        try:
            from PySide6.QtWidgets import QDialog

            self.assertEqual(
                dialog.plan.cascade_quest_ids,
                ["chapter_2", "chapter_3"],
            )
            by_id = {
                card.quest.id: card
                for card in dialog.story_map.card_items
            }
            self.assertEqual(by_id["chapter_2"].delete_state, "delete")
            self.assertEqual(by_id["chapter_1"].delete_state, "parent")
            self.assertGreaterEqual(dialog.info_list.count(), 1)
            spy = QSignalSpy(dialog.quests_deleted)
            dialog.confirm_delete()
            self.assertEqual(dialog.result(), QDialog.Accepted)
            self.assertEqual(spy.count(), 0)
            self.assertEqual(
                [quest.id for quest in dialog_workspace.quests],
                ["chapter_1", "chapter_2", "chapter_3"],
            )
        finally:
            dialog.deleteLater()

    def test_free_dialog_header_delete_cleans_own_infos(self) -> None:
        from unittest.mock import patch

        from qt_studio.ui.widgets.free_dialogs import FreeDialogsWidget

        workspace = make_default_workspace("free_delete_mod")
        workspace.quests[0].on_init_actions.append(
            {"type": "give_info", "info": "shared_info"}
        )
        dialog = workspace.add_free_dialog("Прощание")
        dialog.id = "free_goodbye"
        dialog.phrases[0].actions.append(
            {"type": "give_info", "info": "free_goodbye_custom"}
        )
        for info in (
            "free_goodbye_done",
            "free_goodbye_custom",
            "shared_info",
        ):
            workspace.add_info_portion(info)

        widget = FreeDialogsWidget(workspace)
        try:
            self.assertEqual(widget.dialog_list.count(), 1)
            self.assertIn("Удалить диалог", widget.delete_dialog_button.text())
            with patch(
                "qt_studio.ui.widgets.free_dialogs.QMessageBox.question",
                return_value=__import__(
                    "PySide6.QtWidgets", fromlist=["QMessageBox"]
                ).QMessageBox.Yes,
            ):
                widget.delete_dialog_button.click()
            self.assertEqual(workspace.free_dialogs, [])
            self.assertEqual(widget.dialog_list.count(), 0)
            self.assertIs(
                widget.center_stack.currentWidget(), widget.placeholder
            )
            self.assertNotIn("free_goodbye_done", workspace.info_portions)
            self.assertNotIn(
                "free_goodbye_custom", workspace.info_portions
            )
            self.assertIn("shared_info", workspace.info_portions)
        finally:
            widget.deleteLater()


class TabPreservationAndBusyOverlayTests(unittest.TestCase):
    """Сохранение вкладок после удаления и оверлей прогресса."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _window_with_chapters(count: int = 5):
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        workspace = window.workspace
        first = workspace.quests[0]
        first.id = "chapter_1"
        first.title_ru = "Глава 1"
        for number in range(2, count + 1):
            quest = workspace.add_quest(f"Глава {number}")
            quest.id = f"chapter_{number}"
            quest.title_ru = f"Глава {number}"
        window.set_workspace(workspace)
        return window, workspace

    def test_cascade_delete_preserves_other_open_tabs(self) -> None:
        from qt_studio.core.quest_deletion import (
            analyze_cascade_delete,
            execute_cascade_delete,
        )

        window, workspace = self._window_with_chapters(5)
        try:
            for index in (0, 1, 4):
                window._open_quest_tab(index)
            window.tabs.setCurrentIndex(window._tab_row_for_editor(4))
            self.assertEqual(
                window.open_quest_ids,
                ["chapter_1", "chapter_2", "chapter_5"],
            )

            plan = analyze_cascade_delete(workspace, "chapter_5")
            execute_cascade_delete(workspace, plan)
            window._on_quests_cascade_deleted(plan.cascade_quest_ids)
            self.app.processEvents()

            self.assertEqual(
                window.open_quest_ids, ["chapter_1", "chapter_2"]
            )
            self.assertEqual(window.tabs.count(), 3)
            self.assertEqual(window.tabs.tabText(window.plus_index), "+")
            self.assertEqual(
                window.tabs.tabText(window.tabs.currentIndex()), "Глава 2"
            )
            self.assertIs(
                window.stack.currentWidget(), window.quest_editor(1)
            )
        finally:
            window.is_dirty = False
            window.close()
            window.deleteLater()

    def test_busy_overlay_wraps_project_open_and_delete(self) -> None:
        from unittest.mock import patch

        from PySide6.QtWidgets import QDialog

        import qt_studio.ui.app as app_module
        from qt_studio.ui.app import BusyOverlay, DeleteQuestDialog

        window, workspace = self._window_with_chapters(3)
        window.show()
        self.app.processEvents()
        try:
            overlay = window._busy_overlay
            self.assertIsInstance(overlay, BusyOverlay)
            self.assertEqual(overlay.progress.minimum(), 0)
            self.assertEqual(overlay.progress.maximum(), 100)
            self.assertTrue(overlay.isHidden())

            seen = []

            def callback(advance):
                advance(50, "Половина операции...")
                seen.append(
                    (
                        overlay.isHidden(),
                        overlay.title_label.text(),
                        overlay.progress.value(),
                        overlay.hint_label.text(),
                    )
                )
                return "done"

            self.assertEqual(
                window.run_with_busy_overlay("Тест оверлея", callback),
                "done",
            )
            self.assertEqual(
                seen,
                [(False, "Тест оверлея", 50, "Половина операции...")],
            )
            self.assertTrue(overlay.isHidden())

            with self.assertRaises(RuntimeError):
                window.run_with_busy_overlay(
                    "Ошибка",
                    lambda: (_ for _ in ()).throw(RuntimeError("boom")),
                )
            self.assertTrue(overlay.isHidden())

            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "busy_project.json"
                workspace.workspace_name = "busy_project"
                save_workspace_json(workspace, path)
                original_set = window.set_workspace
                during_open = []

                def wrapped_set(new_workspace):
                    during_open.append(overlay.isHidden())
                    return original_set(new_workspace)

                window.set_workspace = wrapped_set
                try:
                    self.assertTrue(window.open_project_from(str(path)))
                finally:
                    window.set_workspace = original_set
                self.assertEqual(during_open, [False])
                self.assertTrue(overlay.isHidden())
                self.assertEqual(overlay.progress.value(), 100)

            current_workspace = window.workspace
            during_delete = []
            original_execute = app_module.execute_cascade_delete

            def wrapped_execute(target_workspace, target_plan):
                during_delete.append(overlay.isHidden())
                return original_execute(target_workspace, target_plan)

            with patch.object(
                DeleteQuestDialog,
                "exec",
                return_value=QDialog.Accepted,
            ), patch.object(
                app_module,
                "execute_cascade_delete",
                side_effect=wrapped_execute,
            ):
                self.assertTrue(
                    window.open_delete_quest_dialog("chapter_3")
                )
            self.assertEqual(during_delete, [False])
            self.assertTrue(overlay.isHidden())
            self.assertEqual(overlay.progress.value(), 100)
            self.assertEqual(
                [item.id for item in current_workspace.quests],
                ["chapter_1", "chapter_2"],
            )
        finally:
            window.is_dirty = False
            window.close()
            window.deleteLater()


class WelcomeScreenIntegrationTests(unittest.TestCase):
    """Стартовый экран: карточки, недавние проекты и переход в студию."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_starts_on_welcome_with_action_cards(self) -> None:
        from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea

        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        try:
            self.assertEqual(window.screen_stack.currentIndex(), 0)
            self.assertIs(
                window.screen_stack.currentWidget(), window.welcome_screen
            )
            labels = [
                label.text()
                for label in window.welcome_screen.findChildren(QLabel)
            ]
            self.assertIn("Anomaly Quest Studio", labels)
            self.assertTrue(
                any("Начать работу" in text for text in labels)
            )
            self.assertTrue(
                any("Недавние проекты" in text for text in labels)
            )

            texts = [
                button.text()
                for button in window.welcome_screen.findChildren(
                    QPushButton
                )
            ]
            for phrase in (
                "Создать новый проект",
                "Открыть проект (.json)",
                "Импортировать из .py",
                "Очистить список",
            ):
                self.assertTrue(
                    any(phrase in text for text in texts), phrase
                )
            self.assertIsNotNone(
                window.welcome_screen.findChild(
                    QScrollArea, "welcomeRecentScroll"
                )
            )
        finally:
            window.is_dirty = False
            window.close()
            window.deleteLater()

    def test_new_project_and_recent_switch_and_return_to_welcome(self) -> None:
        from qt_studio.ui.app import MainWindow

        window = MainWindow()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recent_welcome_test.json"
            save_workspace_json(
                make_default_workspace("recent_welcome_test"), path
            )
            try:
                self.assertEqual(window.screen_stack.currentIndex(), 0)

                window.new_project()
                self.assertEqual(window.screen_stack.currentIndex(), 1)
                self.assertIs(
                    window.stack.currentWidget(), window.quest_editor(0)
                )

                window.is_dirty = False
                self.assertTrue(window.close_project_to_welcome())
                self.assertEqual(window.screen_stack.currentIndex(), 0)

                self.assertTrue(window.open_project_from(str(path)))
                self.assertEqual(window.screen_stack.currentIndex(), 1)
                self.assertEqual(window.current_project_path, path)

                window.is_dirty = False
                window.welcome_action.trigger()
                self.assertEqual(window.screen_stack.currentIndex(), 0)

                window.welcome_screen.refresh_recent_projects()
                row = next(
                    (
                        item
                        for item in window.welcome_screen.recent_rows
                        if item.path == path
                    ),
                    None,
                )
                self.assertIsNotNone(row)
                assert row is not None
                row.click()
                self.app.processEvents()
                self.assertEqual(window.screen_stack.currentIndex(), 1)
                self.assertEqual(window.current_project_path, path)
            finally:
                window.is_dirty = False
                window.close()
                window.deleteLater()


class XRayQuestSimulatorTests(unittest.TestCase):
    """Виртуальное прохождение собранной gamedata эмулятором X-Ray."""

    def test_story_mod_playthrough_from_wolf_to_fanat(self) -> None:
        from tests.xray_quest_simulator import XRayQuestSimulator

        path = (
            PROJECT_ROOT
            / "qt_studio"
            / "projects"
            / "story_mod_for_guide.json"
        )
        project = build_mod_project(load_workspace_json(path))
        with tempfile.TemporaryDirectory() as tmp:
            builder = ModBuilder(output_dir=Path(tmp), vanilla_root=None)
            try:
                self.assertTrue(builder.build_project(project, validate=True))
            finally:
                builder.close()
            gamedata = Path(tmp) / "story_mod_for_guide" / "gamedata"
            sim = XRayQuestSimulator(gamedata)
            sim.assert_no_forbidden_luabind()
            npc_wolf = "story_mod_for_guide_custom_wolf_liaison"
            npc_fanat = "story_mod_for_guide_custom_fanat_liaison"
            for npc_id in (npc_wolf, npc_fanat):
                self.assertTrue(
                    sim.has_start_dialog(npc_id, "dm_hello_dialog"),
                    sim.start_dialog(npc_id),
                )
            wolf_talk = "story_mod_for_guide_custom_wolf_liaison_default_talk"
            fanat_talk = "story_mod_for_guide_custom_fanat_liaison_default_talk"
            self.assertEqual(
                sim.available_dialogs(npc_wolf),
                [wolf_talk, "starter_quest_take"],
            )
            self.assertEqual(sim.available_dialogs(npc_fanat), [fanat_talk])

            sim.walk_to_phrase(npc_wolf, "starter_quest_take", 2)
            self.assertEqual(sim.task_stage("starter_quest"), 0)
            self.assertTrue(sim.has_info("loner_wolf_taken"))
            self.assertEqual(sim.available_dialogs(npc_fanat), [fanat_talk])
            self.assertEqual(sim.available_dialogs(npc_wolf), [wolf_talk])

            sim.add_item("medkit")
            sim.add_item("bandage")
            self.assertIn(
                "starter_quest_turnin",
                sim.available_dialogs(npc_wolf),
            )
            sim.walk_to_phrase(npc_wolf, "starter_quest_turnin", 0)
            self.assertIn("starter_quest", sim.completed)
            self.assertIsNone(sim.task_stage("starter_quest"))
            self.assertTrue(sim.has_info("wolf_supplies_reported"))
            self.assertTrue(sim.has_info("starter_quest_done"))
            self.assertFalse(sim.has_info("starter_quest_bridge_ready"))
            self.assertEqual(sim.money, 5000)
            self.assertEqual(sim.item_count("medkit"), 0)
            self.assertEqual(sim.item_count("bandage"), 0)
            self.assertNotIn(
                "starter_quest_turnin",
                sim.available_dialogs(npc_wolf),
            )
            self.assertIn(
                "dolg_pered_derevney_take",
                sim.available_dialogs(npc_fanat),
            )

            sim.walk_to_phrase(npc_fanat, "dolg_pered_derevney_take", 2)
            self.assertIn("starter_quest", sim.completed)
            self.assertTrue(sim.has_info("starter_quest_done"))
            self.assertEqual(sim.task_stage("dolg_pered_derevney"), 0)
            self.assertTrue(sim.has_info("loner_fanat_taken"))
            self.assertEqual(sim.available_dialogs(npc_fanat), [fanat_talk])

            sim.add_item("medkit")
            sim.add_item("bandage")
            self.assertIn(
                "dolg_pered_derevney_turnin",
                sim.available_dialogs(npc_fanat),
            )
            sim.walk_to_phrase(npc_fanat, "dolg_pered_derevney_turnin", 0)
            self.assertEqual(sim.task_stage("dolg_pered_derevney"), 1)
            self.assertTrue(sim.has_info("fanat_supplies_reported"))

            sim.add_info("atp_mercs_dead")
            sim.add_item("zat_b40_sarge_pda")
            sim.tick()
            self.assertEqual(sim.task_stage("dolg_pered_derevney"), 2)
            self.assertIn(
                "s2_dialog1",
                sim.available_dialogs(npc_fanat),
            )
            sim.walk_to_phrase(npc_fanat, "s2_dialog1", 0)
            self.assertIn("dolg_pered_derevney", sim.completed)
            self.assertNotIn("dolg_pered_derevney", sim.active)
            self.assertTrue(sim.has_info("dolg_pered_derevney_done"))
            self.assertTrue(sim.has_info("loner_fanat_done"))
            self.assertEqual(sim.item_count("zat_b40_sarge_pda"), 0)
            self.assertEqual(sim.money, 9000)
            self.assertEqual(sim.item_count("wpn_rpg7"), 1)
            self.assertEqual(sim.available_dialogs(npc_fanat), [fanat_talk])

