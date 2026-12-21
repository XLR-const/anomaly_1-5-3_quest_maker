"""Tests for XRAY-DLG-006..011 and XRAY-REWARD-004 custom NPC dialog rules."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.core.models import (  # noqa: E402
    CustomNpc,
    Dialog,
    DontHasInfo,
    GiveInfo,
    GiveTask,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    QuestCondlist,
    Stage,
)
from aqm.validation import Severity, ValidationReport  # noqa: E402
from aqm.validation.xray_linter import XrayLinter  # noqa: E402

NPC_ID = "test_custom_dialog_npc"
GREETED = "test_custom_npc_greeted"


def _codes(report: ValidationReport, severity: Severity | None = None) -> set[str]:
    return {
        issue.code
        for issue in report.issues
        if severity is None or issue.severity == severity
    }


def _analyze(project: ModProject) -> ValidationReport:
    report = ValidationReport()
    XrayLinter(None, report).validate(project)
    return report


def _npc(**overrides: object) -> CustomNpc:
    data: dict[str, object] = {
        "id": NPC_ID,
        "faction": "stalker",
        "template_npc_id": "esc_2_12_stalker_wolf",
        "story_id": NPC_ID,
        "spawn_smart": "esc_smart_terrain_2_12",
        "name_ru": "Тестовый NPC",
        "name_en": "Test NPC",
    }
    data.update(overrides)
    return CustomNpc(**data)


def _greeting(
    dialog_id: str = "test_custom_npc_initial_greeting",
    *,
    npc_id: str | None = None,
    root: list | None = None,
    give_greeted: bool = True,
) -> Dialog:
    return Dialog(
        id=dialog_id,
        npc_id=npc_id,
        npc_location="escape",
        role="branch",
        preconditions=list(
            root if root is not None else [DontHasInfo(info=GREETED)]
        ),
        phrases={
            0: Phrase(
                id=0,
                text_ru="Здравствуй. Что-то нужно?",
                text_en="Hello. Need something?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Привет.",
                text_en="Hi.",
                next_phrases=[2],
                actions=(
                    [GiveInfo(info=GREETED)] if give_greeted else []
                ),
            ),
            2: Phrase(
                id=2,
                text_ru="Слушаю.",
                text_en="I'm listening.",
            ),
        },
    )


def _project(
    *,
    dialogs: list[Dialog] | None = None,
    npcs: list[CustomNpc] | None = None,
    quests: list[Quest] | None = None,
) -> ModProject:
    return ModProject(
        name="Custom Dialog Contract Test",
        mod_slug="custom_dialog_contract",
        quests={quest.id: quest for quest in (quests or [])},
        dialogs={dialog.id: dialog for dialog in (dialogs or [])},
        npcs={npc.id: npc for npc in (npcs or [])},
    )


def _quest(quest_id: str = "test_contract_quest", **kwargs) -> Quest:
    data: dict[str, object] = {
        "id": quest_id,
        "npc_id": NPC_ID,
        "npc_location": "escape",
        "title_ru": "Квест",
        "title_en": "Quest",
        "descr_ru": "Описание квеста",
        "descr_en": "Quest description",
        "stages": {
            0: Stage(
                id=0,
                title_ru="Этап",
                title_en="Stage",
                descr_ru="Описание этапа",
                descr_en="Stage description",
            )
        },
    }
    data.update(kwargs)
    return Quest(**data)


class TestCustomNpcDialogContractRules(unittest.TestCase):
    """Регрессии для новых правил контракта диалогов CustomNpc."""

    def test_missing_or_hello_start_dialog_warns(self) -> None:
        report = _analyze(_project(npcs=[_npc()]))
        self.assertIn("XRAY-DLG-006", _codes(report, Severity.WARNING))

        report_hello = _analyze(
            _project(npcs=[_npc(start_dialog="hello_dialog")])
        )
        self.assertIn(
            "XRAY-DLG-006", _codes(report_hello, Severity.WARNING)
        )

    def test_unknown_start_dialog_is_error(self) -> None:
        report = _analyze(
            _project(npcs=[_npc(start_dialog="missing_greeting")])
        )
        self.assertIn("XRAY-DLG-007", _codes(report, Severity.ERROR))

    def test_start_dialog_duplicate_in_actor_dialog_warns(self) -> None:
        dialog = _greeting(
            dialog_id="test_custom_npc_initial_greeting",
            npc_id=NPC_ID,
        )
        report = _analyze(
            _project(
                npcs=[_npc(start_dialog=dialog.id)],
                dialogs=[dialog],
            )
        )
        self.assertIn("XRAY-DLG-008", _codes(report, Severity.WARNING))

    def test_start_dialog_conditions_and_quest_actions_warn(self) -> None:
        dialog = Dialog(
            id="test_custom_npc_initial_greeting",
            npc_location="escape",
            role="branch",
            preconditions=[
                DontHasInfo(info=GREETED),
                HasInfo(info="story_started"),
            ],
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Здравствуй.",
                    text_en="Hello.",
                    next_phrases=[1],
                    preconditions=[HasInfo(info="phrase_gate")],
                ),
                1: Phrase(
                    id=1,
                    text_ru="Привет.",
                    text_en="Hi.",
                    actions=[GiveTask(task_id="test_contract_quest")],
                ),
            },
        )
        report = _analyze(
            _project(
                npcs=[_npc(start_dialog=dialog.id)],
                dialogs=[dialog],
                quests=[_quest()],
            )
        )
        self.assertIn("XRAY-DLG-009", _codes(report, Severity.WARNING))
        self.assertIn("XRAY-DLG-009", _codes(report))

    def test_start_dialog_must_be_one_shot(self) -> None:
        unconditional = _greeting(
            dialog_id="test_custom_npc_initial_greeting",
            root=[],
            give_greeted=False,
        )
        report = _analyze(
            _project(
                npcs=[_npc(start_dialog=unconditional.id)],
                dialogs=[unconditional],
            )
        )
        self.assertIn("XRAY-DLG-010", _codes(report, Severity.WARNING))

        unclosed = _greeting(
            dialog_id="test_custom_npc_initial_greeting",
            root=[DontHasInfo(info=GREETED)],
            give_greeted=False,
        )
        report_unclosed = _analyze(
            _project(
                npcs=[_npc(start_dialog=unclosed.id)],
                dialogs=[unclosed],
            )
        )
        self.assertIn(
            "XRAY-DLG-010", _codes(report_unclosed, Severity.WARNING)
        )

        valid = _greeting(dialog_id="test_custom_npc_initial_greeting")
        report_valid = _analyze(
            _project(npcs=[_npc(start_dialog=valid.id)], dialogs=[valid])
        )
        self.assertNotIn("XRAY-DLG-010", _codes(report_valid))
        self.assertNotIn("XRAY-DLG-009", _codes(report_valid))

    def test_unconditional_actor_dialog_topic_warns(self) -> None:
        greeting = _greeting(dialog_id="test_custom_npc_initial_greeting")
        chat = Dialog(
            id="test_custom_npc_chat",
            npc_id=NPC_ID,
            npc_location="escape",
            role="branch",
            preconditions=[],
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Как дела?",
                    text_en="How are you?",
                    next_phrases=[1],
                ),
                1: Phrase(
                    id=1,
                    text_ru="Нормально.",
                    text_en="Fine.",
                ),
            },
        )
        report = _analyze(
            _project(
                npcs=[_npc(start_dialog=greeting.id)],
                dialogs=[greeting, chat],
            )
        )
        self.assertIn("XRAY-DLG-011", _codes(report, Severity.WARNING))

    def test_default_talk_without_preconditions_is_exempt(self) -> None:
        greeting = _greeting(dialog_id="test_custom_npc_initial_greeting")
        default_talk = Dialog(
            id=f"{NPC_ID}_default_talk",
            npc_id=NPC_ID,
            npc_location="escape",
            role="branch",
            preconditions=[],
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Как обстановка?",
                    text_en="How is it going?",
                    next_phrases=[1],
                ),
                1: Phrase(
                    id=1,
                    text_ru="Всё тихо.",
                    text_en="All quiet.",
                ),
            },
        )
        report = _analyze(
            _project(
                npcs=[_npc(start_dialog=greeting.id)],
                dialogs=[greeting, default_talk],
            )
        )
        self.assertNotIn("XRAY-DLG-011", _codes(report))

    def test_quest_reward_with_extra_condlists_completion_warns(self) -> None:
        quest = _quest(
            reward_money=5000,
            extra_condlists=[
                QuestCondlist(
                    when=[HasInfo(info="other_quest_started")],
                    result="complete",
                )
            ],
        )
        report = _analyze(_project(quests=[quest]))
        self.assertIn("XRAY-REWARD-004", _codes(report, Severity.WARNING))

        plain = _quest("test_plain_quest", reward_money=5000)
        report_plain = _analyze(_project(quests=[plain]))
        self.assertNotIn("XRAY-REWARD-004", _codes(report_plain))


if __name__ == "__main__":
    unittest.main(verbosity=2)
