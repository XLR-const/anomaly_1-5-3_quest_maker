"""SDK-тесты нелинейности: ``complete_stage`` и ранняя сдача до bridge."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.lua_gen import LuaGenerator  # noqa: E402
from aqm.core.models import (  # noqa: E402
    CompleteTask,
    Dialog,
    DontHasInfo,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    Stage,
)


def _block(script: str, start_marker: str, end_marker: str) -> str:
    """Возвращает фрагмент скрипта между маркерами.

    Args:
        script (str): Полный Lua-скрипт.
        start_marker (str): Начальный маркер.
        end_marker (str): Конечный маркер.

    Returns:
        str: Срез скрипта.
    """
    start = script.index(start_marker)
    end = script.index(end_marker, start + len(start_marker))
    return script[start:end]


class SdkNonlinearQuestTests(unittest.TestCase):
    """Ранняя сдача на ``return_to_giver_stage`` до последнего bridge-этапа."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.quest = Quest(
            id="sdk_nonlinear_quest",
            npc_id="esc_mayor",
            dialog_id="sdk_nonlinear_take",
            dialog_ids=["sdk_nonlinear_take", "sdk_nonlinear_turnin"],
            taken_info="sdk_nonlinear_taken",
            complete_info="sdk_nonlinear_done",
            return_to_giver_stage=1,
            stages={
                0: Stage(id=0, target_alias="esc_smart_terrain_2_12"),
                1: Stage(id=1, target_alias="esc_3_16_military_trader"),
                2: Stage(id=2, target_alias="zat_b7"),
            },
        )
        take = Dialog(
            id="sdk_nonlinear_take",
            npc_id="esc_mayor",
            npc_location="escape",
            task_id=cls.quest.id,
            role="take",
            preconditions=[DontHasInfo(info="sdk_nonlinear_taken")],
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Есть работа?",
                    text_en="Any work?",
                    next_phrases=[1],
                ),
                1: Phrase(
                    id=1,
                    text_ru="Да, проверь точку.",
                    text_en="Yes, check the point.",
                ),
            },
        )
        turnin = Dialog(
            id="sdk_nonlinear_turnin",
            npc_id="esc_mayor",
            npc_location="escape",
            task_id=cls.quest.id,
            role="turnin",
            preconditions=[
                HasInfo(info="sdk_nonlinear_taken"),
                DontHasInfo(info="sdk_nonlinear_done"),
            ],
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Докладываю.",
                    text_en="Reporting.",
                    next_phrases=[1],
                ),
                1: Phrase(
                    id=1,
                    text_ru="Принято.",
                    text_en="Accepted.",
                    actions=[CompleteTask(task_id=cls.quest.id)],
                ),
            },
        )
        project = ModProject(
            name="SDK Nonlinear",
            mod_slug="sdk_nonlinear",
            quests={cls.quest.id: cls.quest},
            dialogs={take.id: take, turnin.id: turnin},
        )
        cls.script = LuaGenerator().generate_quests_script(
            project,
            script_name="sdk_nonlinear_quests",
            mod_prefix="sdk",
        )

    def test_quest_data_contains_complete_stage_and_turnin_flag(self) -> None:
        quests = _block(self.script, "local QUESTS = ", "-- Generic helpers")
        self.assertIn("return_stage = 1", quests)
        self.assertIn("complete_stage = 1", quests)
        self.assertIn("turnin_dialog = true", quests)
        self.assertIn("last_stage = 2", quests)

    def test_status_does_not_auto_complete_before_turnin_dialog(self) -> None:
        status = _block(
            self.script,
            "local function sdk_nonlinear_quest_status(",
            "local function sdk_nonlinear_quest_start(",
        )
        self.assertIn(
            "if quest.return_stage >= 0 and not quest.turnin_dialog",
            status,
        )
        self.assertIn("and stage == quest.return_stage then", status)

    def test_can_turn_in_uses_early_complete_stage(self) -> None:
        can_turn_in = _block(
            self.script,
            "local function sdk_nonlinear_turnin_can_turn_in(",
            "local function sdk_nonlinear_turnin_accept(",
        )
        self.assertIn(
            "local complete_stage = quest.complete_stage or -1", can_turn_in
        )
        self.assertIn(
            "if complete_stage < 0 then "
            "complete_stage = quest.return_stage or -1 end",
            can_turn_in,
        )
        self.assertIn(
            "if (tsk.stage or 0) < complete_stage then", can_turn_in
        )
        self.assertLess(
            can_turn_in.index("complete_stage >= 0"),
            can_turn_in.index("quest.last_stage or 0"),
        )

    def test_bridge_stage_does_not_block_early_turnin(self) -> None:
        can_turn_in = _block(
            self.script,
            "local function sdk_nonlinear_turnin_can_turn_in(",
            "local function sdk_nonlinear_turnin_accept(",
        )
        # Последний этап (2) проверяется только когда complete_stage < 0.
        self.assertIn(
            "elseif (tsk.stage or 0) < (quest.last_stage or 0) then",
            can_turn_in,
        )
        quests = _block(self.script, "local QUESTS = ", "-- Generic helpers")
        self.assertIn("complete_stage = 1", quests)
        self.assertIn("last_stage = 2", quests)


if __name__ == "__main__":
    unittest.main(verbosity=2)
