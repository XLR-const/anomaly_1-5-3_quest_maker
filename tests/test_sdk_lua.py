"""SDK-тесты Lua-генератора: модульная область, Story-спавн, SetTarget.

Также проверяются actor_item_fix на нечётных репликах NPC и награды
через ``dialogs.relocate_*``.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.lua_gen import LuaGenerator  # noqa: E402
from aqm.core.models import (  # noqa: E402
    CustomNpc,
    CustomSquad,
    Dialog,
    DontHasInfo,
    GiveItem,
    GiveMoney,
    HasInfo,
    HasItem,
    ModProject,
    Phrase,
    Quest,
    SetTarget,
    SpawnSquad,
    Stage,
    TakeItem,
)
from aqm.compiler.npc_gen import default_talk_dialog_id  # noqa: E402


def _squad(squad_id: str, story_id: str, target_smart: str) -> CustomSquad:
    """Создаёт тестовый Story-отряд.

    Args:
        squad_id (str): ID секции отряда.
        story_id (str): Story-ID отряда.
        target_smart (str): Целевой смарт.

    Returns:
        CustomSquad: Модель отряда.
    """
    return CustomSquad(
        id=squad_id,
        faction="killer",
        npc=["sim_default_killer_1"],
        target_smart=target_smart,
        story_id=story_id,
        death_infos=[f"{squad_id}_dead"],
        relationship="enemy",
    )


def _story_project(*, legacy_dialog: bool = False) -> ModProject:
    """Создаёт проект с двумя Story-спавнами в init и на этапе.

    Args:
        legacy_dialog (bool): Добавить диалог с ``npc_alias`` для проверки
            сохранения legacy-вывода.

    Returns:
        ModProject: Проект с несколькими Story-спавнами.
    """
    squads = {
        "sdk_squad_a": _squad(
            "sdk_squad_a", "sdk_story_a", "esc_smart_terrain_2_12"
        ),
        "sdk_squad_b": _squad(
            "sdk_squad_b", "sdk_story_b", "zat_b7"
        ),
    }
    spawn_a = SpawnSquad(
        squad_alias="sdk_squad_a",
        smart_alias="esc_smart_terrain_2_12",
        mode="story",
    )
    spawn_b = SpawnSquad(
        squad_alias="sdk_squad_b",
        smart_alias="zat_b7",
        mode="story",
    )
    quest = Quest(
        id="sdk_story_quest",
        npc_id="esc_mayor",
        stages={
            0: Stage(
                id=0,
                on_start_actions=[spawn_a, spawn_b],
            )
        },
        on_init_actions=[spawn_a, spawn_b],
    )
    dialogs: dict[str, Dialog] = {}
    if legacy_dialog:
        dialog = Dialog(
            id="sdk_legacy_dialog",
            npc_alias="escape.zhurov",
            npc_id="esc_3_16_military_trader",
            npc_location="escape",
            role="branch",
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Привет.",
                    text_en="Hi.",
                    next_phrases=[1],
                ),
                1: Phrase(id=1, text_ru="Ответ.", text_en="Reply."),
            },
        )
        dialogs[dialog.id] = dialog
    return ModProject(
        name="SDK Story",
        mod_slug="sdk_story",
        quests={quest.id: quest},
        squads=squads,
        dialogs=dialogs,
    )


class SdkLuaModuleScopeTests(unittest.TestCase):
    """Модульная область ``local M = {}`` для больших проектов."""

    def test_apply_module_scope_rewrites_helpers_only(self) -> None:
        body = "\n".join(
            f"local function helper_{index}()\nend"
            for index in range(120)
        )
        script = (
            "--[[\n\theader helper_0\n]]\n"
            + body
            + '\nlocal function public_fn()\nend\n'
            + 'local MESSAGE = "helper_0"\n'
            + "function run()\n\thelper_0()\n\tlocal s = \"helper_0\"\nend\n"
        )
        result = LuaGenerator._apply_module_scope(
            script, {"public_fn"}
        )
        self.assertIn("local M = {}", result)
        self.assertIn("function M.helper_0()", result)
        self.assertIn("function public_fn()", result)
        self.assertIn("M.MESSAGE = \"helper_0\"", result)
        self.assertIn('local s = "helper_0"', result)
        self.assertIn("\thelper_0()", script)
        self.assertIn("M.helper_0()", result)
        self.assertIn("\theader helper_0", result)

    def test_large_generated_project_uses_module_scope(self) -> None:
        quests = {
            f"sdk_big_quest_{index}": Quest(
                id=f"sdk_big_quest_{index}",
                npc_id="esc_mayor",
                stages={0: Stage(id=0)},
            )
            for index in range(14)
        }
        project = ModProject(
            name="SDK Big",
            mod_slug="sdk_big",
            quests=quests,
        )
        script = LuaGenerator().generate_quests_script(
            project,
            script_name="sdk_big_quests",
            mod_prefix="sdk_big",
        )
        self.assertIn("local M = {}", script)
        self.assertIn("function sdk_big_quest_0_target(", script)
        self.assertNotIn("local function sdk_big_quest_0_target(", script)
        self.assertIn("function M.vget(", script)

    def test_small_project_keeps_legacy_scope(self) -> None:
        quest = Quest(
            id="sdk_small_quest",
            npc_id="esc_mayor",
            stages={0: Stage(id=0)},
        )
        project = ModProject(
            name="SDK Small",
            mod_slug="sdk_small",
            quests={quest.id: quest},
        )
        script = LuaGenerator().generate_quests_script(
            project,
            script_name="sdk_small_quests",
            mod_prefix="sdk_small",
        )
        self.assertNotIn("local M = {}", script)
        self.assertIn("local function sdk_small_quest_target(", script)


class SdkLuaStorySpawnTests(unittest.TestCase):
    """Уникальные ключи Story-спавна и регистрация в story_objects."""

    def _generate(self, project: ModProject) -> str:
        return LuaGenerator().generate_quests_script(
            project,
            script_name="sdk_story_quests",
            mod_prefix="sdk",
        )

    def test_unique_spawn_keys_and_story_objects_registration(self) -> None:
        script = self._generate(_story_project())
        self.assertIn(
            "spawn_story_squad(base_name, section, quest_id, once_key, "
            "hold, story_id)",
            script,
        )
        self.assertIn(
            "story_objects.register(squad.id, story_id)", script
        )
        self.assertIn('story_id = "sdk_story_a"', script)
        self.assertIn('story_id = "sdk_story_b"', script)
        self.assertIn(
            "for action_index, spec in ipairs(actions) do", script
        )
        self.assertIn('.. "_" .. tostring(action_index)', script)
        self.assertIn(
            "spawn_story_squad(spec.smart, spec.squad, quest_id, "
            "once_key, spec.hold, spec.story_id)",
            script,
        )
        self.assertIn(
            'vset(quest.key_prefix .. "_init_spawn_" .. tostring(i), 0)',
            script,
        )
        self.assertIn(
            'vset(stage_key(quest, stage, "story_spawn") .. "_" '
            ".. tostring(i), 0)",
            script,
        )

    def test_legacy_alias_project_keeps_old_spawn_helper(self) -> None:
        script = self._generate(_story_project(legacy_dialog=True))
        self.assertIn(
            "local function spawn_story_squad("
            "base_name, section, quest_id, once_key, hold)",
            script,
        )
        self.assertNotIn(
            "spawn_story_squad(base_name, section, quest_id, once_key, "
            "hold, story_id)",
            script,
        )
        self.assertNotIn("story_objects.register(squad.id, story_id)", script)
        self.assertNotIn("story_id = \"sdk_story_a\"", script)
        self.assertNotIn("action_index", script)

    def test_custom_npc_registers_story_objects_and_safe_helper(self) -> None:
        npc = CustomNpc(
            id="sdk_custom_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart="esc_smart_terrain_2_12",
            story_id="sdk_custom_story",
        )
        project = ModProject(
            name="SDK Custom",
            mod_slug="sdk_custom",
            npcs={npc.id: npc},
        )
        script = self._generate(project)
        self.assertIn("local function spawn_custom_npc_squads()", script)
        self.assertIn(
            "local function spawn_custom_npc_squads_safe()", script
        )
        self.assertIn(
            "story_objects.register(k.id, item.npc_story_id)", script
        )
        self.assertIn(
            "item.smart, item.section, nil, nil, true, item.section",
            script,
        )
        first_update = script.split(
            'RegisterScriptCallback("actor_on_first_update"', 1
        )[1]
        self.assertIn("spawn_custom_npc_squads()", first_update)
        self.assertNotIn("spawn_custom_npc_squads_safe", first_update)


class SdkLuaSetTargetTests(unittest.TestCase):
    """Ветвление ``set_squad_target`` для Story и Warfare."""

    def test_story_project_uses_scripted_target_helper(self) -> None:
        squad = _squad(
            "sdk_story_squad",
            "sdk_story_squad",
            "esc_smart_terrain_2_12",
        )
        spawn = SpawnSquad(
            squad_alias=squad.id,
            smart_alias="esc_smart_terrain_2_12",
            mode="story",
        )
        target = SetTarget(
            squad_alias=squad.id,
            smart_alias="zat_b7",
        )
        quest = Quest(
            id="sdk_target_story",
            stages={0: Stage(id=0, on_start_actions=[spawn, target])},
        )
        project = ModProject(
            name="SDK Target Story",
            mod_slug="sdk_target_story",
            quests={quest.id: quest},
            squads={squad.id: squad},
        )
        script = LuaGenerator().generate_quests_script(project)
        self.assertIn("local function set_squad_target", script)
        self.assertIn("squad.scripted_target = smart_name", script)
        self.assertIn(
            "set_squad_target(spec.squad, spec.smart)", script
        )
        self.assertNotIn(
            'elseif kind == "set_target" then\n\t\t\t'
            "spawn_task_squad(spec.smart, spec.squad, spec.smart)",
            script,
        )
        helper_start = script.index("local function set_squad_target")
        helper_end = script.index(
            "-- Executes a list of serialized action specs in order.",
            helper_start,
        )
        helper = script[helper_start:helper_end]
        self.assertNotIn("sim_squad_warfare.set_target", helper)

    def test_warfare_project_uses_sim_squad_warfare_helper(self) -> None:
        spawn = SpawnSquad(
            squad_alias="sdk_war_squad",
            smart_alias="zat_b7",
            mode="warfare",
        )
        target = SetTarget(
            squad_alias="sdk_war_squad",
            smart_alias="zat_b7",
        )
        quest = Quest(
            id="sdk_target_war",
            stages={0: Stage(id=0, on_start_actions=[spawn, target])},
        )
        project = ModProject(
            name="SDK Target War",
            mod_slug="sdk_target_war",
            quests={quest.id: quest},
        )
        script = LuaGenerator().generate_quests_script(project)
        self.assertIn(
            "set_squad_target(spec.squad, spec.smart)", script
        )
        helper_start = script.index("local function set_squad_target")
        helper_end = script.index(
            "-- Executes a list of serialized action specs in order.",
            helper_start,
        )
        helper = script[helper_start:helper_end]
        self.assertIn("sim_squad_warfare.set_target", helper)
        self.assertNotIn("squad.scripted_target = smart_name", helper)


class SdkLuaActorItemFixTests(unittest.TestCase):
    """actor_item_fix на нечётных (NPC) репликах с предметами."""

    def _item_dialog_project(self, *, odd_items: bool) -> ModProject:
        phrases = {
            0: Phrase(
                id=0,
                text_ru="Привет.",
                text_en="Hi.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Проверь.",
                text_en="Check.",
                next_phrases=[2],
            ),
            2: Phrase(
                id=2,
                text_ru="Держи ПДА.",
                text_en="Here is the PDA.",
                preconditions=[
                    HasItem(item_alias="itm_pda_common", count=1)
                ],
                actions=[TakeItem(item_alias="itm_pda_common", count=1)],
            ),
        }
        if odd_items:
            phrases[1].preconditions = [
                HasItem(item_alias="itm_pda_common", count=1)
            ]
            phrases[1].actions = [
                TakeItem(item_alias="itm_pda_common", count=1)
            ]
        dialog = Dialog(
            id="sdk_item_dialog",
            role="branch",
            phrases=phrases,
        )
        return ModProject(
            name="SDK Items",
            mod_slug="sdk_items",
            dialogs={dialog.id: dialog},
        )

    def test_odd_npc_phrase_enables_db_actor_normalization(self) -> None:
        script = LuaGenerator().generate_quests_script(
            self._item_dialog_project(odd_items=True)
        )
        self.assertIn(
            "local function actor_item_count(section, actor)\n"
            "\tlocal obj = db.actor or actor",
            script,
        )
        self.assertIn(
            "local function take_item(section, count, actor)\n"
            "\tlocal obj = db.actor or actor",
            script,
        )
        self.assertIn(
            "take_item(spec.item, spec.count, db.actor)", script
        )
        self.assertIn(
            "actor_item_count(spec.item, db.actor)", script
        )
        odd_start = script.index(
            "local function sdk_item_dialog_phrase_1_precondition"
        )
        odd_end = script.index("end", odd_start) + 3
        self.assertIn(
            "db.actor or actor)",
            script[odd_start:odd_end],
        )
        even_start = script.index(
            "local function sdk_item_dialog_phrase_2_precondition"
        )
        even_end = script.index("end", even_start) + 3
        self.assertIn(
            "actor or db.actor)",
            script[even_start:even_end],
        )

    def test_even_only_item_phrases_keep_legacy_actor_expression(self) -> None:
        script = LuaGenerator().generate_quests_script(
            self._item_dialog_project(odd_items=False)
        )
        self.assertIn(
            "local function actor_item_count(section, actor)\n"
            "\tlocal obj = actor or db.actor",
            script,
        )
        self.assertIn(
            "local function take_item(section, count, actor)\n"
            "\tlocal obj = actor or db.actor",
            script,
        )
        self.assertIn(
            "take_item(spec.item, spec.count, actor or db.actor)", script
        )
        self.assertIn(
            "actor_item_count(spec.item, actor)", script
        )


class SdkLuaDialogRewardsTests(unittest.TestCase):
    """Награды из диалогов через ``dialogs.relocate_*``."""

    def _project(self, *, legacy_alias: bool) -> ModProject:
        dialog_kwargs: dict[str, object] = {}
        if legacy_alias:
            dialog_kwargs = {
                "npc_alias": "escape.zhurov",
                "npc_id": "esc_3_16_military_trader",
                "npc_location": "escape",
            }
        dialog = Dialog(
            id="sdk_reward_dialog",
            role="branch",
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Держи.",
                    text_en="Here.",
                    actions=[
                        GiveMoney(amount=1500),
                        GiveItem(item_alias="itm_pda_common", count=1),
                    ],
                )
            },
            **dialog_kwargs,
        )
        quest = Quest(
            id="sdk_reward_quest",
            stages={0: Stage(id=0)},
            reward_money=5000,
            reward_item_alias="itm_pda_common",
        )
        return ModProject(
            name="SDK Rewards",
            mod_slug="sdk_rewards",
            quests={quest.id: quest},
            dialogs={dialog.id: dialog},
        )

    def test_modern_dialog_rewards_use_relocation_helpers(self) -> None:
        script = LuaGenerator().generate_quests_script(
            self._project(legacy_alias=False)
        )
        for fragment in (
            "dialogs.relocate_money_to_actor",
            "dialogs.relocate_item_section_to_actor",
            "give_money_dialog(spec.amount, actor or db.actor, npc)",
            "give_item_dialog(spec.item, spec.count, actor or db.actor, npc)",
            "give_money(quest.money, actor or db.actor, npc)",
            "give_item(quest.item, quest.item_count, actor or db.actor, npc)",
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, script)

    def test_legacy_alias_project_keeps_direct_rewards(self) -> None:
        script = LuaGenerator().generate_quests_script(
            self._project(legacy_alias=True)
        )
        self.assertNotIn("dialogs.relocate_money_to_actor", script)
        self.assertNotIn("dialogs.relocate_item_section_to_actor", script)
        self.assertIn(
            "give_money(spec.amount, actor or db.actor)", script
        )
        self.assertIn(
            "give_item(spec.item, spec.count, actor or db.actor)", script
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
