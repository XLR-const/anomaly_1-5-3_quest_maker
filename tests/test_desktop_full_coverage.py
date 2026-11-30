"""Полное покрытие lossless roundtrip трёх эталонных сценариев."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import (  # noqa: E402
    ClearSmart,
    CustomNpc,
    CustomSquad,
    DescrVariant,
    Dialog,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    RemoveSquad,
    SpawnNpcItem,
    SpawnSquad,
    Stage,
    TargetVariant,
)
from desktop_app.graph_model import (  # noqa: E402
    FREE_GRAPH_ID,
    NODE_NPC_CARD,
    NODE_SQUAD_CARD,
    apply_graph_to_project,
    compile_quest_graph,
    graphs_from_project,
)


def _dialog(dialog_id: str, task_id: str | None, role: str | None) -> Dialog:
    """Создаёт простой диалог из двух чередующихся реплик."""
    return Dialog(
        id=dialog_id,
        npc_alias="npc_test",
        task_id=task_id,
        role=role,
        preconditions=[HasInfo(info="dialog_gate")],
        phrases={
            0: Phrase(id=0, text_ru="Вопрос", text_en="Question"),
            1: Phrase(id=1, text_ru="Ответ", text_en="Answer"),
        },
    )


class TestFullCoverage(unittest.TestCase):
    """Три эталона и сквозные правила проекта."""

    def test_golden_warfare_roundtrip(self) -> None:
        """golden_shield: граф → compile не теряет Quest и Dialog."""
        from examples.build_golden_test import create_golden_shield_project

        project = create_golden_shield_project()
        graphs = graphs_from_project(project)
        self.assertEqual(set(graphs), set(project.quests))
        for quest_id, source in project.quests.items():
            compiled, dialogs = compile_quest_graph(
                quest_id, graphs[quest_id], source
            )
            self.assertEqual(compiled.model_dump(), source.model_dump())
            expected = {
                key: dialog
                for key, dialog in project.dialogs.items()
                if dialog.task_id == quest_id
            }
            self.assertEqual(set(dialogs), set(expected))
            for key, dialog in expected.items():
                self.assertEqual(
                    dialogs[key].model_dump(), dialog.model_dump()
                )

    def test_relay_story_roundtrip(self) -> None:
        """Story-реле: death_infos, SpawnNpcItem, RemoveSquad и варианты."""
        squad = CustomSquad(
            id="relay_squad",
            faction="bandit",
            npc=["sim_default_bandit_1"],
            story_id="relay_story_squad",
            death_infos=["relay_death_a", "relay_death_b"],
        )
        stage = Stage(
            id=0,
            title_ru="Ретранслятор",
            title_en="Relay",
            descr_ru="Найти ретранслятор.",
            descr_en="Find the relay.",
            descr_variants=[
                DescrVariant(
                    when=[HasInfo(info="relay_seen")],
                    text_ru="Вариант",
                    text_en="Variant",
                )
            ],
            target_variants=[
                TargetVariant(
                    when=[HasInfo(info="relay_seen")],
                    value="relay_smart",
                )
            ],
            on_start_actions=[
                SpawnNpcItem(
                    item_alias="relay_part",
                    target_alias="relay_story_squad",
                    count=2,
                ),
                RemoveSquad(squad_alias="relay_story_squad"),
            ],
        )
        quest = Quest(
            id="relay_q",
            title_ru="Ретранслятор",
            title_en="Relay",
            stages={0: stage},
            cleanup_infos=["relay_tmp"],
            dialog_id="relay_q_take",
            dialog_ids=["relay_q_take"],
        )
        project = ModProject(
            name="Relay",
            quests={"relay_q": quest},
            dialogs={"relay_q_take": _dialog("relay_q_take", "relay_q", "take")},
            squads={"relay_squad": squad},
        )
        graph = graphs_from_project(project)["relay_q"]
        cards = [
            node for node in graph["nodes"] if node["type"] == NODE_SQUAD_CARD
        ]
        self.assertEqual(len(cards), 1)
        for field in CustomSquad.model_fields:
            self.assertIn(field, cards[0]["data"])
        self.assertEqual(cards[0]["data"]["story_id"], "relay_story_squad")
        self.assertEqual(
            cards[0]["data"]["death_infos"],
            ["relay_death_a", "relay_death_b"],
        )
        compiled, dialogs = compile_quest_graph(
            "relay_q", graph, project.quests["relay_q"]
        )
        self.assertEqual(compiled.model_dump(), quest.model_dump())
        self.assertEqual(
            [type(item).__name__ for item in compiled.stages[0].on_start_actions],
            ["SpawnNpcItem", "RemoveSquad"],
        )
        self.assertEqual(
            dialogs["relay_q_take"].model_dump(),
            project.dialogs["relay_q_take"].model_dump(),
        )

    def test_custom_npc_roundtrip(self) -> None:
        """CustomNpc + Story-спавн и ClearSmart сохраняются в карточке."""
        npc = CustomNpc(
            id="custom_guide",
            visual="actors\\stalker_guide",
            faction="stalker",
            name_ru="Проводник",
            name_en="Guide",
            story_id="custom_guide_story",
        )
        stage = Stage(
            id=0,
            title_ru="Проводник",
            title_en="Guide",
            target_variants=[
                TargetVariant(
                    when=[HasInfo(info="guide_ready")],
                    value="custom_guide_story",
                )
            ],
            on_start_actions=[
                ClearSmart(smart_alias="guide_smart"),
                SpawnSquad(
                    squad_alias="guide_squad",
                    smart_alias="guide_smart",
                    mode="story",
                ),
            ],
        )
        quest = Quest(
            id="guide_q",
            title_ru="Проводник",
            title_en="Guide",
            stages={0: stage},
            dialog_id="guide_q_take",
            dialog_ids=["guide_q_take"],
        )
        project = ModProject(
            name="Guide",
            quests={"guide_q": quest},
            dialogs={"guide_q_take": _dialog("guide_q_take", "guide_q", "take")},
            npcs={"custom_guide": npc},
        )
        graph = graphs_from_project(project)["guide_q"]
        cards = [
            node for node in graph["nodes"] if node["type"] == NODE_NPC_CARD
        ]
        self.assertEqual(len(cards), 1)
        for field in CustomNpc.model_fields:
            self.assertIn(field, cards[0]["data"])
        self.assertEqual(cards[0]["data"]["story_id"], "custom_guide_story")
        compiled, _dialogs = compile_quest_graph(
            "guide_q", graph, project.quests["guide_q"]
        )
        self.assertEqual(compiled.model_dump(), quest.model_dump())
        actions = compiled.stages[0].on_start_actions
        self.assertIsInstance(actions[0], ClearSmart)
        self.assertIsInstance(actions[1], SpawnSquad)
        self.assertEqual(actions[1].mode, "story")

    def test_free_dialog_is_not_in_quest(self) -> None:
        """Свободный диалог живёт вне Quest.dialog_ids и не удаляется."""
        quest = Quest(
            id="q",
            title_ru="Квест",
            title_en="Quest",
            stages={0: Stage(id=0, title_ru="Этап", title_en="Stage")},
            dialog_id="q_take",
            dialog_ids=["q_take"],
        )
        project = ModProject(
            name="Free",
            quests={"q": quest},
            dialogs={
                "q_take": _dialog("q_take", "q", "take"),
                "free_chatter": _dialog("free_chatter", None, ""),
            },
        )
        graphs = graphs_from_project(project)
        self.assertIn(FREE_GRAPH_ID, graphs)
        free_types = {
            node["type"] for node in graphs[FREE_GRAPH_ID]["nodes"]
        }
        self.assertIn("free_dialog", free_types)
        compiled, dialogs = compile_quest_graph("q", graphs["q"], quest)
        self.assertNotIn("free_chatter", compiled.dialog_ids)
        self.assertNotIn("free_chatter", dialogs)
        apply_graph_to_project(project, "q", graphs["q"])
        self.assertIn("free_chatter", project.dialogs)
        self.assertIsNone(project.dialogs["free_chatter"].task_id)

    def test_merge_chapters(self) -> None:
        """Слияние глав: успех и ValueError при коллизии ключей."""
        first = ModProject(
            name="Chapter 1",
            quests={
                "q1": Quest(
                    id="q1",
                    stages={0: Stage(id=0, title_ru="1", title_en="1")},
                    dialog_id="q1_take",
                    dialog_ids=["q1_take"],
                )
            },
            dialogs={"q1_take": _dialog("q1_take", "q1", "take")},
        )
        second = ModProject(
            name="Chapter 2",
            quests={
                "q2": Quest(
                    id="q2",
                    stages={0: Stage(id=0, title_ru="2", title_en="2")},
                    dialog_id="q2_take",
                    dialog_ids=["q2_take"],
                )
            },
            dialogs={"q2_take": _dialog("q2_take", "q2", "take")},
        )
        merged = ModProject.merge(first, second)
        self.assertEqual(set(merged.quests), {"q1", "q2"})
        duplicate = first.model_copy(deep=True)
        with self.assertRaises(ValueError):
            ModProject.merge(first, duplicate)

        from aqm.validation import MergeValidator, ValidationReport
        from desktop_app.state import StudioState

        report = ValidationReport()
        MergeValidator(report).validate_chapters(
            [first, duplicate], target_slug="chapter"
        )
        codes = {str(issue.code) for issue in report.sorted()}
        self.assertIn("MERGE-ID-001", codes)

        state = StudioState(ModProject(name="Merge"))
        state.add_chapter_source(first, path="chapter1.py")
        state.add_chapter_source(second, path="chapter2.py")
        state.merge_chapters("chapter")
        ns_codes = {issue.code for issue in state.merge_issues}
        self.assertIn("MERGE-NS-001", ns_codes)

    def test_free_dialog_roundtrip(self) -> None:
        """Свободный диалог, настройки и главы переживают .aqmproj."""
        from desktop_app.project_io import load_project, save_project

        quest = Quest(
            id="fd_q",
            stages={0: Stage(id=0, title_ru="Этап", title_en="Stage")},
        )
        free = _dialog("free_chat", None, "")
        project = ModProject(
            name="Free Roundtrip",
            quests={"fd_q": quest},
            dialogs={"free_chat": free},
            required_mods=["Anomaly"],
        )
        from desktop_app.state import StudioState

        state = StudioState(project)
        state.add_chapter_source(second_chapter := ModProject(name="C2"), path="c2.py")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "free.aqmproj"
            save_project(
                path,
                project,
                free_dialog_ids=state.free_dialog_ids,
                chapter_sources=state.chapter_sources,
                auto_en=False,
                extra={"custom_unknown_key": {"keep": True}},
            )
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["graph_format_version"], 2)
            document = load_project(path)
            self.assertIn("free_chat", document.free_dialog_ids)
            self.assertFalse(document.auto_en)
            self.assertEqual(
                document.chapter_sources[0]["path"], "c2.py"
            )
            self.assertEqual(
                document.extra["custom_unknown_key"], {"keep": True}
            )
            dialogue = document.project.dialogs["free_chat"]
            self.assertIsNone(dialogue.task_id)
            self.assertFalse(
                any(
                    "free_chat" in quest.dialog_ids
                    for quest in document.project.quests.values()
                )
            )
        self.assertIsNotNone(second_chapter)


if __name__ == "__main__":
    unittest.main(verbosity=2)
