"""Быстрые тесты визуального графа квестов и кодогенерации.

Запуск::

    .\\venv\\Scripts\\python.exe -m unittest tests\\test_desktop_node_graph.py -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dearpygui.dearpygui as dpg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import ModProject  # noqa: E402
from aqm.validation import validate_project  # noqa: E402
from desktop_app.graph_model import (  # noqa: E402
    NODE_QUEST_ROOT,
    PHRASE_ACTION_OPTIONS,
    PHRASE_CONDITION_OPTIONS,
    PIN_IN_PREV,
    PIN_OUT_NEXT,
    PIN_OUT_STAGES,
    STAGE_CONDITION_OPTIONS,
)
from desktop_app.panels import center_canvas, left_tools  # noqa: E402
from desktop_app.project_io import load_project, save_project  # noqa: E402
from desktop_app.state import StudioState  # noqa: E402


def make_state() -> StudioState:
    """Создаёт состояние с квестом и ресурсами Палитры.

    Returns:
        StudioState: Редактор с квестом ``q_graph``.
    """
    state = StudioState(ModProject(name="Graph Test"))
    state.add_quest("q_graph", "Графовый квест")
    state.add_to_palette("smarts", "smart_test", "Тестовый смарт")
    state.add_to_palette("npcs", "npc_test", "Тестовый NPC")
    state.add_to_palette("squads", "squad_test", "Тестовый отряд")
    state.add_to_palette("items", "item_test", "Тестовый предмет")
    state.add_info_portion("info_project")
    return state


def exec_project(source: str) -> ModProject:
    """Исполняет сгенерированный скрипт через ``create_project()``.

    Args:
        source (str): Полный исходник проекта.

    Returns:
        ModProject: Восстановленная модель.
    """
    namespace: dict[str, object] = {"__name__": "_node_graph_test"}
    exec(compile(source, "<node_graph>", "exec"), namespace)
    factory = namespace["create_project"]
    project = factory()
    if not isinstance(project, ModProject):
        raise AssertionError("create_project() вернул не ModProject.")
    return project


def build_two_stages(state: StudioState) -> tuple[str, str]:
    """Добавляет два этапа и связывает их цепочкой ``0 -> 1``.

    Args:
        state (StudioState): Состояние редактора.

    Returns:
        tuple[str, str]: ID первого и второго этапов.
    """
    first = state.add_graph_node("stage")
    second = state.add_graph_node("stage")
    state.update_graph_node(first, descr_ru="Первый этап")
    state.update_graph_node(second, descr_ru="Второй этап")
    root = state.quest_graph()["nodes"][0]["id"]
    state.add_graph_link(root, PIN_OUT_STAGES, first, PIN_IN_PREV)
    state.add_graph_link(first, PIN_OUT_NEXT, second, PIN_IN_PREV)
    return first, second


def add_branching_phrases(state: StudioState) -> tuple[str, str, str]:
    """Добавляет три реплики и ветвление ``1 -> 2`` и ``1 -> 3``.

    Args:
        state (StudioState): Состояние редактора.

    Returns:
        tuple[str, str, str]: ID корневой и двух реплик-ответов.
    """
    first = state.add_graph_node(
        "phrase", speaker="actor", text_ru="Вопрос игрока"
    )
    second = state.add_graph_node(
        "phrase", speaker="npc", npc="npc_test", text_ru="Ответ A"
    )
    third = state.add_graph_node(
        "phrase", speaker="actor", text_ru="Ответ B"
    )
    state.add_graph_link(first, PIN_OUT_NEXT, second, PIN_IN_PREV)
    state.add_graph_link(first, PIN_OUT_NEXT, third, PIN_IN_PREV)
    return first, second, third


class TestGraphModel(unittest.TestCase):
    """Проверяет сериализацию, компиляцию и удаление узлов."""

    def setUp(self) -> None:
        """Готовит состояние с квестом."""
        self.state = make_state()

    def test_new_quest_has_protected_root(self) -> None:
        """Новый квест сразу содержит стартовый блок «Настройки квеста»."""
        graph = self.state.quest_graph("q_graph")
        self.assertEqual(len(graph["nodes"]), 1)
        self.assertEqual(graph["nodes"][0]["type"], NODE_QUEST_ROOT)
        self.assertEqual(graph["nodes"][0]["pos"], [40.0, 40.0])
        self.assertFalse(self.state.delete_graph_node("root"))

    def test_clear_canvas_keeps_only_root(self) -> None:
        """Очистка оставляет только стартовый блок и валидный этап."""
        build_two_stages(self.state)
        self.state.clear_quest_graph("q_graph")
        graph = self.state.quest_graph("q_graph")
        self.assertEqual(len(graph["nodes"]), 1)
        self.assertEqual(graph["nodes"][0]["type"], NODE_QUEST_ROOT)
        self.assertEqual(len(self.state.project.quests["q_graph"].stages), 1)

    def test_stage_chain_compiles_in_order(self) -> None:
        """Цепочка этапов ``0 -> 1`` задаёт порядок Stage.id."""
        build_two_stages(self.state)
        quest = self.state.project.quests["q_graph"]
        self.assertEqual(list(quest.stages), [0, 1])
        self.assertEqual(quest.stages[0].descr_ru, "Первый этап")
        self.assertEqual(quest.stages[1].descr_ru, "Второй этап")
        self.assertEqual(quest.stages[0].id, 0)
        self.assertEqual(quest.stages[1].id, 1)

    def test_phrase_branching_compiles_to_next_phrases(self) -> None:
        """Одна реплика ветвится на две: ``next_phrases == [1, 2]``."""
        first, _second, _third = add_branching_phrases(self.state)
        dialog = self.state.project.dialogs["q_graph_take"]
        first_id = next(
            phrase_id
            for phrase_id, phrase in dialog.phrases.items()
            if phrase.text_ru == "Вопрос игрока"
        )
        self.assertEqual(first_id, 0)
        self.assertEqual(dialog.phrases[0].next_phrases, [1, 2])
        self.assertEqual(dialog.phrases[0].id, 0)
        self.assertEqual(len(dialog.phrases), 3)
        self.assertEqual(first, self.state.quest_graph()["nodes"][1]["id"])
        self.assertEqual(dialog.npc_alias, "npc_test")

    def test_conditions_and_actions_use_palette_values(self) -> None:
        """Условия и действия реплик собираются из ресурсов Палитры."""
        _first, second, third = add_branching_phrases(self.state)
        self.state.update_graph_node(
            second, action="give_item", action_item="item_test"
        )
        self.state.update_graph_node(
            third,
            condition="has_info",
            condition_info="info_project",
        )
        dialog = self.state.project.dialogs["q_graph_take"]
        self.assertEqual(dialog.phrases[1].actions[0].type, "give_item")
        self.assertEqual(
            dialog.phrases[1].actions[0].item_alias, "item_test"
        )
        self.assertEqual(dialog.phrases[2].preconditions[0].type, "has_info")
        self.assertEqual(dialog.phrases[2].preconditions[0].info, "info_project")
        self.assertIn("item_test", self.state.live_python_code)
        self.assertIn("info_project", self.state.live_python_code)

    def test_stage_start_action_and_transition_condition(self) -> None:
        """Поля этапа дают SpawnSquad и условие перехода."""
        first, _second = build_two_stages(self.state)
        self.state.update_graph_node(
            first,
            target="smart_test",
            on_start="spawn_squad",
            on_start_squad="squad_test",
            on_start_smart="smart_test",
            condition="has_item",
            condition_item="item_test",
        )
        stage = self.state.project.quests["q_graph"].stages[0]
        self.assertEqual(stage.target_alias, "smart_test")
        self.assertEqual(stage.on_start_actions[0].type, "spawn_squad")
        self.assertEqual(stage.on_start_actions[0].squad_alias, "squad_test")
        transfer = self.state.project.quests["q_graph"].transfer_conditions
        self.assertEqual(transfer[0]["complete"][0].type, "has_item")

    def test_human_option_labels(self) -> None:
        """Комбобоксы используют понятные русские названия."""
        self.assertIn(
            "Без условия", PHRASE_CONDITION_OPTIONS.values()
        )
        self.assertIn(
            "Событие произошло (есть поршень)",
            PHRASE_CONDITION_OPTIONS.values(),
        )
        self.assertIn("Без действия", PHRASE_ACTION_OPTIONS.values())
        self.assertIn("Запустить квест", PHRASE_ACTION_OPTIONS.values())
        self.assertIn(
            "Цель / отряд уничтожен", STAGE_CONDITION_OPTIONS.values()
        )

    def test_delete_node_removes_links(self) -> None:
        """Удаление реплики убирает её входящие и исходящие связи."""
        first, second, third = add_branching_phrases(self.state)
        self.assertTrue(self.state.delete_graph_node(second))
        graph = self.state.quest_graph()
        self.assertNotIn(second, {node["id"] for node in graph["nodes"]})
        self.assertFalse(
            any(
                link["from"] == second or link["to"] == second
                for link in graph["links"]
            )
        )
        self.assertTrue(
            any(link["from"] == first and link["to"] == third for link in graph["links"])
        )

    def test_aqmproj_roundtrip_keeps_positions_and_branching(self) -> None:
        """``.aqmproj`` сохраняет координаты узлов и нелинейные ветки."""
        first, second, third = add_branching_phrases(self.state)
        self.state.set_graph_node_position(second, 333.0, 444.0)
        with tempfile.TemporaryDirectory() as tmp:
            path = save_project(
                Path(tmp) / "graph",
                self.state.project,
                palette=self.state.palette,
                quest_graphs=self.state.quest_graphs,
                info_portions=self.state.info_portions,
            )
            document = load_project(path)
        graph = document.quest_graphs["q_graph"]
        node = next(item for item in graph["nodes"] if item["id"] == second)
        self.assertEqual(node["pos"], [333.0, 444.0])
        links = graph["links"]
        self.assertTrue(
            any(link["from"] == first and link["to"] == second for link in links)
        )
        self.assertTrue(
            any(link["from"] == first and link["to"] == third for link in links)
        )
        self.assertEqual(
            document.project.quests["q_graph"].model_dump(),
            self.state.project.quests["q_graph"].model_dump(),
        )
        self.assertEqual(document.info_portions, self.state.info_portions)

    def test_info_portions_add_remove_and_autocollect(self) -> None:
        """Инфопоршни добавляются, удаляются и собираются из проекта."""
        self.assertTrue(self.state.add_info_portion("pda_found"))
        self.assertIn("pda_found", self.state.info_portions)
        self.assertFalse(self.state.add_info_portion("pda_found"))
        self.assertTrue(self.state.remove_info_portion("pda_found"))
        self.assertNotIn("pda_found", self.state.info_portions)

        _first, second, _third = add_branching_phrases(self.state)
        self.state.update_graph_node(
            second, action="give_info", action_info="info_project"
        )
        restored = StudioState(exec_project(self.state.live_python_code))
        self.assertIn("info_project", restored.info_portions)

    def test_npc_phrase_starts_and_completes_quest(self) -> None:
        """GiveTask/CompleteTask создаются только в реплике NPC."""
        first, second, third = add_branching_phrases(self.state)
        self.state.update_graph_node(second, action="give_quest")
        self.state.update_graph_node(
            third, speaker="npc", npc="npc_test", action="complete_quest"
        )
        dialog = self.state.project.dialogs["q_graph_take"]
        self.assertEqual(dialog.phrases[1].actions[0].type, "give_task")
        self.assertEqual(dialog.phrases[1].actions[0].task_id, "q_graph")
        self.assertEqual(dialog.phrases[2].actions[0].type, "complete_task")
        self.assertEqual(dialog.phrases[0].actions, [])
        self.assertEqual(dialog.phrases[0].preconditions, [])

    def test_generated_code_executes_and_validates(self) -> None:
        """live_python_code компилируется, даёт проект и проходит SDK."""
        build_two_stages(self.state)
        add_branching_phrases(self.state)
        project = exec_project(self.state.live_python_code)
        self.assertEqual(list(project.quests), ["q_graph"])
        self.assertEqual(list(project.quests["q_graph"].stages), [0, 1])
        self.assertIn("q_graph_take", project.dialogs)
        report = validate_project(project, db=None)
        errors = [
            issue
            for issue in report.sorted()
            if str(getattr(issue.severity, "value", issue.severity)).lower()
            == "error"
        ]
        self.assertEqual(errors, [])


class TestLosslessNodeGraph(unittest.TestCase):
    """Проверяет lossless-импорт и компиляцию всех полей ``aqm``."""

    def _project(self, **quest_fields: Any) -> ModProject:
        """Собирает проект с одним квестом и диалогом из фраз."""
        from aqm import Dialog, Phrase, Quest, Stage

        phrases = quest_fields.pop("phrases", None)
        stages = quest_fields.pop("stages", None) or {
            0: Stage(id=0, title_ru="Этап", title_en="Stage")
        }
        dialog = Dialog(
            id="q_take",
            npc_alias="npc_q",
            task_id="q",
            role="take",
            phrases=phrases
            or {
                0: Phrase(id=0, text_ru="Вопрос", text_en="Question"),
                1: Phrase(id=1, text_ru="Ответ", text_en="Answer"),
            },
        )
        quest = Quest(
            id="q",
            title_ru="Квест",
            title_en="Quest",
            stages=stages,
            dialog_id="q_take",
            dialog_ids=["q_take"],
            **quest_fields,
        )
        return ModProject(
            name="Lossless", quests={"q": quest}, dialogs={"q_take": dialog}
        )

    def _roundtrip(self, project: ModProject) -> tuple[Any, dict[str, Any]]:
        """Импортирует проект в граф и компилирует обратно."""
        from desktop_app.graph_model import compile_quest_graph, graphs_from_project

        graph = graphs_from_project(project)["q"]
        quest, dialogs = compile_quest_graph("q", graph, project.quests["q"])
        return quest, dialogs

    def test_all_actions_roundtrip(self) -> None:
        """Все 14 действий сохраняют класс, поля и порядок."""
        from aqm import (
            ClearSmart,
            CompleteTask,
            GiveInfo,
            GiveItem,
            GiveMoney,
            GiveTask,
            Phrase,
            RemoveInfo,
            RemoveItem,
            RemoveSquad,
            SetTarget,
            SpawnNpcItem,
            SpawnSquad,
            TakeItem,
            TakeMoney,
        )

        actions = [
            GiveInfo(info="i1"),
            RemoveInfo(info="i2"),
            SpawnSquad(squad_alias="s1", smart_alias="sm1", mode="story"),
            RemoveSquad(squad_alias="s2"),
            SetTarget(squad_alias="s3", smart_alias="sm2"),
            ClearSmart(smart_alias="sm3", faction="army", keep_story_ids=["k"]),
            SpawnNpcItem(item_alias="it1", target_alias="npc", count=2),
            GiveItem(item_alias="it2", count=3),
            RemoveItem(item_alias="it3", count=4),
            TakeItem(item_alias="it4", count=5),
            GiveMoney(amount=600),
            TakeMoney(amount=700),
            GiveTask(task_id="q"),
            CompleteTask(task_id="q"),
        ]
        project = self._project(
            phrases={
                0: Phrase(id=0, text_ru="Вопрос", actions=actions),
                1: Phrase(id=1, text_ru="Ответ"),
            }
        )
        quest, dialogs = self._roundtrip(project)
        compiled = dialogs["q_take"].phrases[0].actions
        self.assertEqual([type(item) for item in compiled], [type(item) for item in actions])
        self.assertEqual(
            [item.model_dump() for item in compiled],
            [item.model_dump() for item in actions],
        )
        self.assertEqual(quest.model_dump(), project.quests["q"].model_dump())

    def test_all_conditions_roundtrip(self) -> None:
        """Пять условий сохраняются в реплике, диалоге и transfer_conditions."""
        from aqm import (
            Dialog,
            DontHasInfo,
            HasInfo,
            HasItem,
            HasMoney,
            ModProject,
            Phrase,
            Quest,
            SmartOwner,
            Stage,
        )

        conditions = [
            HasInfo(info="i1"),
            DontHasInfo(info="i2"),
            HasItem(item_alias="it", count=2),
            HasMoney(amount=300),
            SmartOwner(smart_alias="sm", faction="army"),
        ]
        project = ModProject(
            name="Conditions",
            quests={
                "q": Quest(
                    id="q",
                    stages={0: Stage(id=0, title_ru="Этап", title_en="Stage")},
                    transfer_conditions={0: {"complete": conditions[:2], "fail": conditions[2:]}},
                    dialog_id="q_take",
                    dialog_ids=["q_take"],
                )
            },
            dialogs={
                "q_take": Dialog(
                    id="q_take",
                    task_id="q",
                    role="take",
                    preconditions=conditions,
                    phrases={
                        0: Phrase(id=0, text_ru="Вопрос", preconditions=conditions),
                        1: Phrase(id=1, text_ru="Ответ"),
                    },
                )
            },
        )
        quest, dialogs = self._roundtrip(project)
        self.assertEqual(
            [item.model_dump() for item in dialogs["q_take"].preconditions],
            [item.model_dump() for item in conditions],
        )
        self.assertEqual(
            [item.model_dump() for item in dialogs["q_take"].phrases[0].preconditions],
            [item.model_dump() for item in conditions],
        )
        transfer = quest.transfer_conditions[0]
        self.assertEqual(
            [item.model_dump() for item in transfer["complete"]],
            [item.model_dump() for item in conditions[:2]],
        )
        self.assertEqual(
            [item.model_dump() for item in transfer["fail"]],
            [item.model_dump() for item in conditions[2:]],
        )

    def test_transfer_conditions_complete_and_fail(self) -> None:
        """``fail`` не теряется и не сортируется."""
        from aqm import HasInfo, Stage

        project = self._project(
            transfer_conditions={
                0: {
                    "complete": [HasInfo(info="done")],
                    "fail": [HasInfo(info="dead")],
                }
            },
            stages={0: Stage(id=0, title_ru="Этап", title_en="Stage")},
        )
        quest, _dialogs = self._roundtrip(project)
        self.assertEqual(
            [item.info for item in quest.transfer_conditions[0]["complete"]],
            ["done"],
        )
        self.assertEqual(
            [item.info for item in quest.transfer_conditions[0]["fail"]],
            ["dead"],
        )

    def test_warfare_capture_and_requires_warfare(self) -> None:
        """4 поля capture восстанавливаются, конфликт режимов даёт ошибку."""
        from aqm import SpawnSquad, Stage, WarfareCapture
        from desktop_app.graph_model import compile_quest_graph, graphs_from_project

        capture = WarfareCapture(
            smart_alias="smart",
            enemy_squad_alias="enemy",
            ally_squad_alias="ally",
            ally_count=2,
        )
        project = self._project(
            requires_warfare=True,
            stages={
                0: Stage(
                    id=0,
                    title_ru="Захват",
                    title_en="Capture",
                    warfare_capture=capture,
                    on_start_actions=[
                        SpawnSquad(
                            squad_alias="squad",
                            smart_alias="smart",
                            mode="story",
                        )
                    ],
                )
            },
        )
        graph = graphs_from_project(project)["q"]
        quest, _dialogs = compile_quest_graph("q", graph, project.quests["q"])
        self.assertTrue(quest.requires_warfare)
        self.assertEqual(
            quest.stages[0].warfare_capture.model_dump(),
            capture.model_dump(),
        )
        codes = {issue.code for issue in graph.get("issues", [])}
        self.assertIn("GRAPH-MODE-001", codes)

    def test_extra_condlists_and_fail_on_giver_death(self) -> None:
        """Condlist-узлы сохраняют порядок, результат и флаг авто-провала."""
        from aqm import HasInfo, HasItem, QuestCondlist
        from desktop_app.graph_model import graphs_from_project

        project = self._project(
            fail_on_giver_death=True,
            extra_condlists=[
                QuestCondlist(when=[HasInfo(info="a")], result="complete"),
                QuestCondlist(when=[HasItem(item_alias="it")], result="fail"),
            ],
        )
        graph = graphs_from_project(project)["q"]
        nodes = [node for node in graph["nodes"] if node["type"] == "condlist"]
        self.assertEqual([node["data"]["index"] for node in nodes], [0, 1])
        quest, _dialogs = self._roundtrip(project)
        self.assertTrue(quest.fail_on_giver_death)
        self.assertEqual(
            [item.result for item in quest.extra_condlists],
            ["complete", "fail"],
        )
        self.assertEqual(
            [item.when[0].type for item in quest.extra_condlists],
            ["has_info", "has_item"],
        )

    def test_descr_and_target_variants(self) -> None:
        """Варианты описания/цели сохраняют порядок и RU/EN."""
        from aqm import (
            DescrVariant,
            HasInfo,
            HasMoney,
            Stage,
            TargetVariant,
        )

        project = self._project(
            stages={
                0: Stage(
                    id=0,
                    title_ru="Этап",
                    title_en="Stage",
                    descr_variants=[
                        DescrVariant(
                            when=[HasInfo(info="a")],
                            text_ru="Первый",
                            text_en="First",
                        ),
                        DescrVariant(
                            when=[HasInfo(info="b")],
                            text_ru="Второй",
                            text_en="Second",
                        ),
                    ],
                    target_variants=[
                        TargetVariant(when=[HasMoney(amount=10)], value="one"),
                        TargetVariant(when=[HasMoney(amount=20)], value="two"),
                    ],
                )
            }
        )
        quest, _dialogs = self._roundtrip(project)
        stage = quest.stages[0]
        self.assertEqual(
            [(item.text_ru, item.text_en) for item in stage.descr_variants],
            [("Первый", "First"), ("Второй", "Second")],
        )
        self.assertEqual(
            [item.value for item in stage.target_variants], ["one", "two"]
        )

    def test_cleanup_and_gates(self) -> None:
        """Поля доступности, очистки и возврата не теряются."""
        project = self._project(
            taken_info="taken",
            complete_info="complete",
            cleanup_infos=["tmp1", "tmp2"],
            available_info="available",
            done_info="done",
            requires_faction="army",
            return_to_giver_stage=0,
        )
        quest, _dialogs = self._roundtrip(project)
        self.assertEqual(quest.taken_info, "taken")
        self.assertEqual(quest.complete_info, "complete")
        self.assertEqual(quest.cleanup_infos, ["tmp1", "tmp2"])
        self.assertEqual(quest.available_info, "available")
        self.assertEqual(quest.done_info, "done")
        self.assertEqual(quest.requires_faction, "army")
        self.assertEqual(quest.return_to_giver_stage, 0)

    def test_stage_order_cycle_and_orphan(self) -> None:
        """Цикл и сирота дают предсказуемые GraphIssue."""
        from desktop_app.graph_model import (
            PIN_IN_PREV,
            PIN_OUT_NEXT,
            PIN_OUT_STAGES,
            _stage_order,
            root_node,
            stage_node,
        )

        root = root_node()
        first = stage_node("s1")
        second = stage_node("s2")
        orphan = stage_node("s3")
        graph = {
            "nodes": [root, first, second, orphan],
            "links": [
                {"id": "l1", "from": "root", "from_pin": PIN_OUT_STAGES, "to": "s1", "to_pin": PIN_IN_PREV},
                {"id": "l2", "from": "s1", "from_pin": PIN_OUT_NEXT, "to": "s2", "to_pin": PIN_IN_PREV},
                {"id": "l3", "from": "s2", "from_pin": PIN_OUT_NEXT, "to": "s1", "to_pin": PIN_IN_PREV},
            ],
        }
        ordered = _stage_order(graph)
        codes = {issue.code for issue in graph["issues"]}
        self.assertIn("GRAPH-STAGE-CYCLE", codes)
        self.assertIn("GRAPH-STAGE-ORPHAN", codes)
        self.assertEqual(ordered[-1]["id"], "s3")
        orphan_issue = next(
            issue for issue in graph["issues"] if issue.code == "GRAPH-STAGE-ORPHAN"
        )
        self.assertEqual(orphan_issue.severity, "warning")

    def test_phrase_parity_and_id_zero(self) -> None:
        """id=0 не актор и нарушение чётности дают ошибки компиляции."""
        from desktop_app.graph_model import (
            PIN_IN_PREV,
            PIN_IN_QUEST,
            PIN_OUT_DIALOGS,
            PIN_OUT_NEXT,
            PIN_OUT_START,
            compile_quest_graph,
            dialog_node,
            phrase_node,
            root_node,
        )

        root = root_node()
        dialog = dialog_node("d1")
        dialog["data"].update({"id": "q_take", "task_id": "q", "role": "take"})
        first = phrase_node("p1", speaker="npc")
        second = phrase_node("p2", speaker="actor")
        graph = {
            "nodes": [root, dialog, first, second],
            "links": [
                {"id": "l1", "from": "root", "from_pin": PIN_OUT_DIALOGS, "to": "d1", "to_pin": PIN_IN_QUEST},
                {"id": "l2", "from": "d1", "from_pin": PIN_OUT_START, "to": "p1", "to_pin": PIN_IN_PREV},
                {"id": "l3", "from": "p1", "from_pin": PIN_OUT_NEXT, "to": "p2", "to_pin": PIN_IN_PREV},
            ],
        }
        compile_quest_graph("q", graph)
        codes = {issue.code for issue in graph.get("issues", [])}
        self.assertIn("GRAPH-PARITY-000", codes)
        self.assertIn("GRAPH-PARITY-001", codes)


def _find_button(label: str, parent: int | str) -> int | None:
    """Рекурсивно ищет кнопку по подписи.

    Args:
        label (str): Подпись кнопки.
        parent (int | str): Корневой контейнер.

    Returns:
        int | None: Тег кнопки.
    """
    for child in dpg.get_item_children(parent, 1) or []:
        if "Button" in str(dpg.get_item_type(child)):
            if dpg.get_item_label(child) == label:
                return child
        found = _find_button(label, child)
        if found is not None:
            return found
    return None


def _find_button_with_data(
    label: str, parent: int | str, data: Any
) -> int | None:
    """Ищет кнопку по подписи и ``user_data``.

    Args:
        label (str): Подпись кнопки.
        parent (int | str): Контейнер поиска.
        data (Any): Ожидаемый ``user_data``.

    Returns:
        int | None: Тег кнопки.
    """
    for child in dpg.get_item_children(parent, 1) or []:
        if (
            "Button" in str(dpg.get_item_type(child))
            and dpg.get_item_label(child) == label
            and dpg.get_item_user_data(child) == data
        ):
            return child
        found = _find_button_with_data(label, child, data)
        if found is not None:
            return found
    return None


class TestNodeEditorDpg(unittest.TestCase):
    """Реальный DPG-тест кнопок, пинов и связей холста."""

    def setUp(self) -> None:
        """Создаёт контекст Dear PyGui и состояние."""
        dpg.create_context()
        self.state = make_state()
        with dpg.window(tag="graph_test_window"):
            self.left_tags = left_tools.build(
                "graph_test_window", self.state
            )
            self.tags = center_canvas.build("graph_test_window", self.state)

    def tearDown(self) -> None:
        """Уничтожает контекст Dear PyGui."""
        dpg.destroy_context()

    def test_buttons_create_nodes_and_delete_removes_them(self) -> None:
        """Кнопки «+ Этап квеста» и реплик реально создают узлы DPG."""
        label = "+ Этап квеста"
        button = _find_button(label, "graph_test_window")
        self.assertIsNotNone(button, "Кнопка добавления этапа не найдена")
        callback = dpg.get_item_callback(button)
        self.assertIsNotNone(callback)
        callback(button, None, dpg.get_item_user_data(button))
        self.assertEqual(
            len(self.state.quest_graph()["nodes"]), 2
        )
        stage_id = self.state.quest_graph()["nodes"][1]["id"]
        self.assertIsNotNone(center_canvas.get_node_tag(stage_id))
        self.assertTrue(
            dpg.does_item_exist(center_canvas.get_node_tag(stage_id))
        )
        self.assertIn("q_graph", self.state.live_python_code)

        self.state.delete_graph_node(stage_id)
        center_canvas.refresh_canvas(self.tags, self.state, force=True)
        self.assertFalse(
            dpg.does_item_exist(f"graph_node::q_graph::{stage_id}")
        )

    def test_real_pin_links_stage_chain_and_phrase_branching(self) -> None:
        """link_callback соединяет этапы и нелинейные ветки реплик."""
        first, second = build_two_stages(self.state)
        center_canvas.refresh_canvas(self.tags, self.state, force=True)
        root = self.state.quest_graph()["nodes"][0]["id"]
        root_out = center_canvas.get_pin_tag(root, PIN_OUT_STAGES)
        first_in = center_canvas.get_pin_tag(first, PIN_IN_PREV)
        self.assertIsNotNone(root_out)
        self.assertIsNotNone(first_in)
        center_canvas._on_link(None, (root_out, first_in), None)
        self.assertTrue(
            dpg.does_item_exist(
                center_canvas.get_node_tag(first)
            )
        )
        first_out = center_canvas.get_pin_tag(first, PIN_OUT_NEXT)
        second_in = center_canvas.get_pin_tag(second, PIN_IN_PREV)
        center_canvas._on_link(None, (first_out, second_in), None)
        links = self.state.quest_graph()["links"]
        self.assertTrue(
            any(link["from"] == first and link["to"] == second for link in links)
        )
        self.assertTrue(
            all(
                center_canvas.get_link_tag(link["id"]) is not None
                and dpg.does_item_exist(
                    center_canvas.get_link_tag(link["id"])
                )
                for link in links
            )
        )

        phrase_one, phrase_two, phrase_three = add_branching_phrases(
            self.state
        )
        center_canvas.refresh_canvas(self.tags, self.state, force=True)
        for target in (phrase_two, phrase_three):
            one_out = center_canvas.get_pin_tag(phrase_one, PIN_OUT_NEXT)
            target_in = center_canvas.get_pin_tag(target, PIN_IN_PREV)
            self.assertIsNotNone(one_out)
            self.assertIsNotNone(target_in)
            center_canvas._on_link(None, (one_out, target_in), None)
        dialog = self.state.project.dialogs["q_graph_take"]
        self.assertEqual(dialog.phrases[0].next_phrases, [1, 2])
        self.assertIn("Ответ A", self.state.live_python_code)
        restored = exec_project(self.state.live_python_code)
        self.assertEqual(
            restored.dialogs["q_graph_take"].phrases[0].next_phrases, [1, 2]
        )

    def test_zoom_scales_positions_and_resets(self) -> None:
        """Колёсико/кнопка меняют масштаб, сохраняя базовые координаты."""
        node_id = self.state.add_graph_node("stage")
        center_canvas.refresh_canvas(self.tags, self.state, force=True)
        graph_nodes = self.state.quest_graph()["nodes"]
        base = list(next(n for n in graph_nodes if n["id"] == node_id)["pos"])
        xs = [float(n["pos"][0]) for n in graph_nodes]
        ys = [float(n["pos"][1]) for n in graph_nodes]
        pivot_x = (min(xs) + max(xs)) / 2.0
        pivot_y = (min(ys) + max(ys)) / 2.0
        self.assertTrue(dpg.does_item_exist(center_canvas.ZOOM_LABEL_TAG))
        self.assertEqual(
            dpg.get_value(center_canvas.ZOOM_LABEL_TAG), "Масштаб: 100%"
        )
        center_canvas.set_canvas_zoom(self.state, 1.4)
        self.assertEqual(center_canvas._CANVAS_ZOOM, 1.4)
        self.assertEqual(
            dpg.get_value(center_canvas.ZOOM_LABEL_TAG), "Масштаб: 140%"
        )
        position = dpg.get_item_pos(center_canvas.get_node_tag(node_id))
        self.assertAlmostEqual(
            position[0], pivot_x + (base[0] - pivot_x) * 1.4, places=1
        )
        self.assertAlmostEqual(
            position[1], pivot_y + (base[1] - pivot_y) * 1.4, places=1
        )
        self.assertIn(
            f"graph_base:q_graph:{node_id}", self.state.node_positions
        )
        center_canvas._on_reset_zoom(None, None)
        self.assertEqual(center_canvas._CANVAS_ZOOM, 1.0)
        self.assertEqual(
            dpg.get_value(center_canvas.ZOOM_LABEL_TAG), "Масштаб: 100%"
        )
        restored = dpg.get_item_pos(center_canvas.get_node_tag(node_id))
        self.assertAlmostEqual(restored[0], base[0], places=1)
        self.assertAlmostEqual(restored[1], base[1], places=1)

    def test_info_portions_button_adds_and_removes(self) -> None:
        """Секция «Инфопоршни проекта» добавляет и удаляет имена."""
        dpg.set_value(left_tools.INFO_INPUT_TAG, "pda_new_event")
        left_tools._on_add_info(self.state)
        self.assertIn("pda_new_event", self.state.info_portions)
        self.assertTrue(dpg.does_item_exist(left_tools.INFO_LIST_TAG))
        self.assertTrue(
            dpg.does_item_exist(left_tools.INFO_LIST_TAG)
        )
        finder = _find_button_with_data(
            "X", left_tools.INFO_LIST_TAG, "pda_new_event"
        )
        self.assertIsNotNone(finder)
        callback = dpg.get_item_callback(finder)
        callback(finder, None, dpg.get_item_user_data(finder))
        self.assertNotIn("pda_new_event", self.state.info_portions)

    def test_middle_drag_moves_all_nodes(self) -> None:
        """СКМ поверх ноды сдвигает все узлы холста."""
        stage_id = self.state.add_graph_node("stage")
        center_canvas.refresh_canvas(self.tags, self.state, force=True)
        before = dpg.get_item_pos(center_canvas.get_node_tag(stage_id))
        with patch.object(
            center_canvas.dpg, "get_mouse_pos", side_effect=[(10, 10), (60, 40)]
        ), patch.object(center_canvas.dpg, "get_frame_count", return_value=1):
            center_canvas._on_middle_down(None, None)
            center_canvas._on_middle_drag(None, None, "canvas")
        after = dpg.get_item_pos(center_canvas.get_node_tag(stage_id))
        self.assertAlmostEqual(after[0] - before[0], 50.0, places=1)
        self.assertAlmostEqual(after[1] - before[1], 30.0, places=1)
        center_canvas._on_middle_release(None, None)

    def test_palette_refresh_updates_node_combos(self) -> None:
        """Обновление Палитры актуализирует списки выбора внутри узлов."""
        self.state.add_graph_node("stage")
        center_canvas.refresh_canvas(self.tags, self.state, force=True)
        self.state.add_to_palette("smarts", "smart_dynamic", "Новый смарт")
        left_tools.refresh_palette(
            self.left_tags.get("palette_container"), self.state
        )
        found = False
        for combo in list(center_canvas._CHOICE_TAGS):
            if dpg.does_item_exist(combo):
                items = dpg.get_item_configuration(combo).get("items") or []
                if "smart_dynamic" in items:
                    found = True
        self.assertTrue(found, "Новый смарт не попал в списки узла")
        self.assertIn("smart_dynamic", self.state.live_python_code)


class TestStudioAppHeadless(unittest.TestCase):
    """Проверяет полную сборку UI без запуска ``start_dearpygui()``."""

    def test_build_ui_and_refresh_all(self) -> None:
        """``_build_ui()`` и ``_refresh_all()`` не падают в headless-режиме."""
        from desktop_app.app import StudioApp

        dpg.create_context()
        try:
            state = make_state()
            app = StudioApp(state)
            app._build_ui()
            self.assertTrue(dpg.does_item_exist("main_window"))
            self.assertTrue(app.center_tags.get("node_editor"))
            self.assertTrue(dpg.does_item_exist(app.center_tags["node_editor"]))
            app._refresh_all()
            node_id = state.add_graph_node("stage")
            app._refresh_all()
            self.assertTrue(dpg.does_item_exist(f"graph_node::q_graph::{node_id}"))
            self.assertIn("q_graph", dpg.get_value(center_canvas.CODE_INPUT_TAG))
            state.clear_quest_graph()
            app._refresh_all()
            self.assertEqual(len(state.quest_graph()["nodes"]), 1)
        finally:
            dpg.destroy_context()


if __name__ == "__main__":
    unittest.main(verbosity=2)
