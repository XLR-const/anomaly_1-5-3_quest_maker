"""Тесты авто-EN и сохранения непустого английского текста."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import (  # noqa: E402
    CustomNpc,
    Dialog,
    ModProject,
    Phrase,
    Quest,
    Stage,
)
from desktop_app.state import StudioState  # noqa: E402


def _project() -> ModProject:
    """Создаёт проект с частично заполненной локализацией."""
    return ModProject(
        name="Localization",
        quests={
            "q": Quest(
                id="q",
                title_ru="Русский заголовок",
                title_en="Existing title",
                descr_ru="Русское описание",
                stages={
                    0: Stage(
                        id=0,
                        title_ru="Этап",
                        descr_ru="Описание этапа",
                        descr_en="Existing stage description",
                    )
                },
                dialog_id="q_take",
                dialog_ids=["q_take"],
            )
        },
        dialogs={
            "q_take": Dialog(
                id="q_take",
                task_id="q",
                role="take",
                phrases={
                    0: Phrase(id=0, text_ru="Вопрос"),
                    1: Phrase(id=1, text_ru="Ответ", text_en="Existing answer"),
                },
            )
        },
    )


class TestLocalization(unittest.TestCase):
    """Авто-EN заполняет только пустые поля."""

    def test_auto_en_fills_empty_only(self) -> None:
        """Пустые EN берутся из RU, непустые остаются прежними."""
        state = StudioState(_project())
        state.normalize_localization()
        quest = state.project.quests["q"]
        self.assertEqual(quest.title_en, "Existing title")
        self.assertEqual(quest.descr_en, "Русское описание")
        self.assertEqual(quest.stages[0].title_en, "Этап")
        self.assertEqual(
            quest.stages[0].descr_en, "Existing stage description"
        )
        self.assertEqual(
            state.project.dialogs["q_take"].phrases[0].text_en, "Вопрос"
        )
        self.assertEqual(
            state.project.dialogs["q_take"].phrases[1].text_en,
            "Existing answer",
        )

    def test_phrase_and_stage_en_preserved(self) -> None:
        """Правка RU после импорта эталона не затирает EN."""
        from examples.build_golden_test import create_golden_shield_project

        state = StudioState(create_golden_shield_project())
        quest_id = "mymod_av_quest"
        graph = state.quest_graph(quest_id)
        stage = next(
            node for node in graph["nodes"] if node["type"] == "stage"
        )
        phrase = next(
            node for node in graph["nodes"] if node["type"] == "phrase"
        )
        old_stage_en = stage["data"]["descr_en"]
        old_phrase_en = phrase["data"]["text_en"]
        state.update_graph_node(
            stage["id"], descr_ru="Новое русское описание этапа"
        )
        state.update_graph_node(phrase["id"], text_ru="Новая реплика")
        compiled_stage = state.project.quests[quest_id].stages[0]
        self.assertEqual(compiled_stage.descr_ru, "Новое русское описание этапа")
        self.assertEqual(compiled_stage.descr_en, old_stage_en)
        compiled_phrase = state.project.dialogs[
            "mymod_av_quest_take"
        ].phrases[0]
        self.assertEqual(compiled_phrase.text_ru, "Новая реплика")
        self.assertEqual(compiled_phrase.text_en, old_phrase_en)
        state.normalize_localization()
        self.assertEqual(
            state.project.quests[quest_id].stages[0].descr_en, old_stage_en
        )
        self.assertEqual(
            state.project.dialogs["mymod_av_quest_take"]
            .phrases[0]
            .text_en,
            old_phrase_en,
        )

    def test_auto_en_applied_before_codegen(self) -> None:
        """Перед генерацией пустые EN заполняются, непустые сохраняются."""
        state = StudioState(_project(), auto_en=True)
        namespace: dict[str, object] = {"__name__": "_loc_test"}
        exec(compile(state.live_python_code, "<generated>", "exec"), namespace)
        restored = namespace["create_project"]()
        quest = restored.quests["q"]
        self.assertEqual(quest.title_en, "Existing title")
        self.assertEqual(quest.descr_en, "Русское описание")
        self.assertEqual(quest.stages[0].title_en, "Этап")
        self.assertEqual(
            quest.stages[0].descr_en, "Existing stage description"
        )
        self.assertEqual(
            restored.dialogs["q_take"].phrases[0].text_en, "Вопрос"
        )
        self.assertEqual(
            restored.dialogs["q_take"].phrases[1].text_en, "Existing answer"
        )

    def test_npc_name_en_preserved(self) -> None:
        """EN-имя NPC не затирается русским текстом формы."""
        project = _project()
        project.npcs["guide"] = CustomNpc(
            id="guide",
            faction="stalker",
            template_npc_id="template",
            name_ru="Проводник",
            name_en="Guide",
        )
        state = StudioState(project)
        state.normalize_localization()
        self.assertEqual(state.project.npcs["guide"].name_en, "Guide")

    def test_map_titles_en_preserved(self) -> None:
        """EN-заголовки квестов карты остаются в модели и коде."""
        project = _project()
        state = StudioState(project)
        state.update_graph_node(
            next(
                node["id"]
                for node in state.quest_graph("q")["nodes"]
                if node["type"] == "quest_root"
            ),
            title_ru="Новое русское имя",
        )
        self.assertEqual(
            state.project.quests["q"].title_en, "Existing title"
        )
        self.assertIn("Existing title", state.live_python_code)

    def test_auto_en_disabled_keeps_empty(self) -> None:
        """При ``auto_en=False`` пустой EN не заполняется генератором."""
        state = StudioState(_project(), auto_en=False)
        namespace: dict[str, object] = {"__name__": "_loc_off"}
        exec(compile(state.live_python_code, "<generated>", "exec"), namespace)
        restored = namespace["create_project"]()
        self.assertEqual(restored.quests["q"].stages[0].title_en, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
