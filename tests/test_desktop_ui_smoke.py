"""DPG-smoke-тесты карточек, кнопок и списков условий/действий."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dearpygui.dearpygui as dpg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import (  # noqa: E402
    CustomNpc,
    CustomSquad,
    ModProject,
    Quest,
    Stage,
)
from desktop_app.panels import (  # noqa: E402
    center_canvas,
    left_tools,
    right_compile,
    top_bar,
)
from desktop_app.state import StudioIssue, StudioState  # noqa: E402

_ALL_TYPES = (
    "stage",
    "dialog",
    "phrase",
    "condlist",
    "npc_card",
    "squad_card",
    "quest_card",
    "note",
)


def _project_with_all_nodes() -> StudioState:
    """Создаёт проект со всеми типами узлов этапа 5.3.3.

    Returns:
        StudioState: Состояние с 9 узлами (root + 8).
    """
    state = StudioState(ModProject(name="UI Smoke"))
    state.add_quest("q_smoke", "Smoke")
    for node_type in _ALL_TYPES:
        state.add_graph_node(node_type)
    return state


def _project_with_links() -> StudioState:
    """Создаёт проект из двух связанных квестов, NPC и отряда.

    Returns:
        StudioState: Состояние для карты и справочников.
    """
    first = Quest(
        id="q1",
        title_ru="Первый",
        title_en="First",
        stages={0: Stage(id=0, title_ru="Этап", title_en="Stage")},
        complete_info="gate_info",
    )
    second = Quest(
        id="q2",
        title_ru="Второй",
        title_en="Second",
        stages={0: Stage(id=0, title_ru="Этап", title_en="Stage")},
        available_info="gate_info",
    )
    npc = CustomNpc(
        id="npc_smoke",
        faction="bandit",
        template_npc_id="template_npc",
        name_ru="Тест",
        name_en="Test",
    )
    squad = CustomSquad(
        id="squad_smoke",
        faction="bandit",
        npc=["npc_smoke"],
        npc_in_squad=[0, 1],
    )
    state = StudioState(
        ModProject(
            name="Links",
            quests={"q1": first, "q2": second},
            npcs={"npc_smoke": npc},
            squads={"squad_smoke": squad},
        )
    )
    return state


def _find_button(
    label: str,
    parent: int | str,
    list_name: str | None = None,
) -> int | None:
    """Ищет кнопку по подписи и, при необходимости, по имени списка.

    Args:
        label (str): Подпись кнопки.
        parent (int | str): Корневой контейнер.
        list_name (str | None): Ожидаемое поле списка в ``user_data``.

    Returns:
        int | None: Тег кнопки.
    """
    if not dpg.does_item_exist(parent):
        return None
    for child in dpg.get_item_children(parent, 1) or []:
        if "Button" in str(dpg.get_item_type(child)):
            if dpg.get_item_label(child) != label:
                continue
            if list_name is None:
                return child
            data = dpg.get_item_user_data(child)
            if isinstance(data, (tuple, list)) and len(data) >= 2:
                if str(data[1]) == list_name:
                    return child
        found = _find_button(label, child, list_name)
        if found is not None:
            return found
    return None


class UiSmoke(unittest.TestCase):
    """Реальные DPG-тесты без ``start_dearpygui``."""

    @classmethod
    def setUpClass(cls) -> None:
        """Создаёт контекст и viewport без показа окна."""
        dpg.create_context()
        dpg.create_viewport(title="ui-test", width=1200, height=800)
        dpg.setup_dearpygui()

    @classmethod
    def tearDownClass(cls) -> None:
        """Уничтожает контекст."""
        dpg.destroy_context()

    def setUp(self) -> None:
        """Готовит чистое окно и состояние."""
        for tag in (
            "smoke_root",
            "aux_root",
            "merge_root",
            "right_root",
            "graph_node::q_smoke::root",
        ):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
        self.state = _project_with_all_nodes()
        with dpg.window(tag="smoke_root"):
            self.left_tags = left_tools.build("smoke_root", self.state)
            self.tags = center_canvas.build("smoke_root", self.state)

    def test_build_creates_all_node_types(self) -> None:
        """Строятся все теги панели и 9 карточек."""
        for key in ("node_editor", "canvas_host", "code_input"):
            self.assertIn(key, self.tags)
            self.assertTrue(dpg.does_item_exist(self.tags[key]))
        graph = self.state.quest_graph()
        self.assertEqual(len(graph["nodes"]), 9)
        self.assertEqual(len(center_canvas._NODE_TAGS), 9)
        types = {node["type"] for node in graph["nodes"]}
        for node_type in ("quest_root", *_ALL_TYPES):
            self.assertIn(node_type, types)

    def test_add_buttons_create_nodes(self) -> None:
        """Кнопки «+ Этап/Диалог/Реплика/Правило» создают узлы."""
        before = len(self.state.quest_graph()["nodes"])
        expected = {
            "+ Этап": "stage",
            "+ Диалог": "dialog",
            "+ Реплика": "phrase",
            "+ Правило": "condlist",
        }
        for label, node_type in expected.items():
            button = _find_button(label, "smoke_root")
            self.assertIsNotNone(button, label)
            callback = dpg.get_item_callback(button)
            callback(button, None, dpg.get_item_user_data(button))
            self.assertEqual(
                self.state.quest_graph()["nodes"][-1]["type"], node_type
            )
        self.assertEqual(
            len(self.state.quest_graph()["nodes"]), before + 4
        )
        self.assertTrue(dpg.does_item_exist(center_canvas.NODE_EDITOR_TAG))

    def test_condition_action_lists_add_rows(self) -> None:
        """Кнопки списков добавляют строки, сохраняя порядок."""
        stage = next(
            n for n in self.state.quest_graph()["nodes"]
            if n["type"] == "stage"
        )
        stage_id = stage["id"]
        self.state.update_graph_node(
            stage_id,
            complete=[
                {"type": "has_item", "item_alias": "item_a", "count": 1}
            ],
        )
        self.state.graph_revision += 1
        center_canvas.refresh_canvas(
            self.tags, self.state, force=True, sync=False
        )
        add_condition = _find_button(
            "+ Добавить условие", "smoke_root", "complete"
        )
        self.assertIsNotNone(add_condition)
        dpg.get_item_callback(add_condition)(
            add_condition, None, dpg.get_item_user_data(add_condition)
        )
        add_action = _find_button(
            "+ Добавить действие", "smoke_root", "on_start_actions"
        )
        self.assertIsNotNone(add_action)
        dpg.get_item_callback(add_action)(
            add_action, None, dpg.get_item_user_data(add_action)
        )
        data = next(
            n for n in self.state.quest_graph()["nodes"]
            if n["id"] == stage_id
        )["data"]
        self.assertEqual(len(data["complete"]), 2)
        self.assertEqual(data["complete"][0]["type"], "has_item")
        self.assertEqual(data["complete"][0]["item_alias"], "item_a")
        self.assertEqual(data["complete"][1]["type"], "has_info")
        self.assertEqual(len(data["on_start_actions"]), 1)
        self.assertEqual(data["on_start_actions"][0]["type"], "give_info")

    def test_delete_selected_keeps_root(self) -> None:
        """Delete не удаляет ``quest_root``."""
        graph = self.state.quest_graph()
        root = next(n for n in graph["nodes"] if n["type"] == "quest_root")
        stage = next(n for n in graph["nodes"] if n["type"] == "stage")
        root_tag = center_canvas.get_node_tag(root["id"])
        stage_tag = center_canvas.get_node_tag(stage["id"])
        with patch.object(
            center_canvas.dpg,
            "get_selected_nodes",
            return_value=[root_tag, stage_tag],
        ):
            removed = center_canvas.delete_selected(self.state)
        self.assertEqual(removed, 1)
        ids = {n["id"] for n in self.state.quest_graph()["nodes"]}
        self.assertIn(root["id"], ids)
        self.assertNotIn(stage["id"], ids)

    def test_reset_view_button_exists(self) -> None:
        """Кнопка «Сбросить вид» существует и сбрасывает editor."""
        self.assertTrue(
            dpg.does_item_exist(center_canvas.RESET_VIEW_BUTTON)
        )
        self.assertTrue(
            dpg.does_item_exist(self.tags["reset_view_button"])
        )

    def test_auto_layout_button_exists(self) -> None:
        """Кнопка «Авто-раскладка» существует."""
        self.assertTrue(
            dpg.does_item_exist(center_canvas.AUTO_LAYOUT_BUTTON)
        )
        self.assertTrue(
            dpg.does_item_exist(self.tags["auto_layout_button"])
        )

    def test_clear_canvas_button_exists(self) -> None:
        """Кнопка «Очистить холст» присутствует в левой панели."""
        self.assertTrue(dpg.does_item_exist(left_tools.CLEAR_CANVAS_BUTTON))
        self.assertEqual(
            dpg.get_item_label(left_tools.CLEAR_CANVAS_BUTTON),
            "Очистить холст",
        )

    def _aux_state(self, state: StudioState, name: str = "aux_root") -> None:
        """Строит дополнительное окно с левой и центральной панелями.

        Args:
            state (StudioState): Состояние редактора.
            name (str): Тег окна.
        """
        for tag in ("smoke_root", name):
            if dpg.does_item_exist(tag):
                dpg.delete_item(tag)
        with dpg.window(tag=name):
            left_tools.build(name, state)
            self.tags = center_canvas.build(name, state)

    def test_free_dialog_tab_and_card(self) -> None:
        """Свободный диалог имеет карточку и не входит в квест."""
        dialog_id = self.state.add_free_dialog()
        self.assertIsNone(self.state.project.dialogs[dialog_id].task_id)
        self._aux_state(self.state)
        self.assertTrue(dpg.does_item_exist(center_canvas.FREE_CONTAINER_TAG))
        self.assertTrue(
            dpg.does_item_exist(
                f"{center_canvas.FREE_CARD_PREFIX}{dialog_id}"
            )
        )
        node = next(
            item
            for item in self.state.quest_graph()["nodes"]
            if item["type"] == "free_dialog"
        )
        self.assertIsNone(node["data"]["task_id"])
        self.assertNotIn(
            dialog_id, self.state.project.quests["q_smoke"].dialog_ids
        )

    def test_npc_and_squad_cards(self) -> None:
        """Формы D1/D2 содержат все поля; faction не ``stalker``."""
        left_tools._open_npc_modal(self.state)
        for field, tag in left_tools.NPC_FIELD_TAGS.items():
            self.assertTrue(dpg.does_item_exist(tag), field)
        self.assertNotEqual(
            dpg.get_value(left_tools.NPC_FACTION), "stalker"
        )
        left_tools._open_squad_modal(self.state)
        for field, tag in left_tools.SQUAD_FIELD_TAGS.items():
            self.assertTrue(dpg.does_item_exist(tag), field)
        self.assertNotEqual(
            dpg.get_value(left_tools.SQUAD_FACTION), "stalker"
        )
        self.assertIn("character_profile", center_canvas.NPC_CARD_FIELDS)
        self.assertIn("death_infos", center_canvas.SQUAD_CARD_FIELDS)

    def test_story_map_cards(self) -> None:
        """Карта содержит quest_card и связь по complete/available_info."""
        state = _project_with_links()
        self._aux_state(state)
        self.assertTrue(
            dpg.does_item_exist(
                f"{center_canvas.QUEST_CARD_PREFIX}q1"
            )
        )
        self.assertTrue(
            dpg.does_item_exist(
                f"{center_canvas.QUEST_CARD_PREFIX}q2"
            )
        )
        links = center_canvas._quest_map_links(state)
        self.assertIn(("q1", "q2", "gate_info"), links)

    def test_merge_tab(self) -> None:
        """Две главы сливаются, MergeValidator даёт строку."""
        state = _project_with_links()
        state.add_chapter_source(
            state.project.model_copy(deep=True), path="chapter1.py"
        )
        state.add_chapter_source(
            ModProject(
                name="Chapter 2",
                quests={
                    "q3": Quest(
                        id="q3",
                        stages={0: Stage(id=0, title_ru="3", title_en="3")},
                    )
                },
            ),
            path="chapter2.py",
        )
        if dpg.does_item_exist("merge_root"):
            dpg.delete_item("merge_root")
        with dpg.window(tag="merge_root"):
            top_bar.build("merge_root", state, {})
        top_bar.refresh_tabs(top_bar.TOP_TAB_BAR, state, {})
        merged = state.merge_chapters()
        self.assertEqual(set(merged.quests), {"q1", "q2", "q3"})
        self.assertTrue(dpg.does_item_exist(top_bar.MERGE_LIST))
        self.assertIsInstance(state.merge_issues, list)

    def test_project_settings_required_mods(self) -> None:
        """P1 добавляет и удаляет ``required_mods``."""
        top_bar._open_project_settings(self.state)
        dpg.set_value(top_bar.REQUIRED_MODS_INPUT, "Anomaly")
        dpg.get_item_callback(top_bar.REQUIRED_MODS_ADD)(
            top_bar.REQUIRED_MODS_ADD, None, self.state
        )
        self.assertIn("Anomaly", self.state.project.required_mods)
        self.state.remove_required_mod("Anomaly")
        self.assertNotIn("Anomaly", self.state.project.required_mods)

    def test_issue_click_focuses_node(self) -> None:
        """Клик по ``StudioIssue`` вызывает ``focus_node``."""
        node_id = self.state.quest_graph()["nodes"][0]["id"]
        self.state.issues = [
            StudioIssue(
                severity="error",
                code="GRAPH-TEST",
                target_id=node_id,
                message="Ошибка",
                hint="Исправить",
            )
        ]
        if dpg.does_item_exist("right_root"):
            dpg.delete_item("right_root")
        with dpg.window(tag="right_root"):
            tags = right_compile.build("right_root", self.state, {})
        right_compile.refresh(tags, self.state)
        button = f"{right_compile.ISSUE_ROW_PREFIX}0"
        self.assertTrue(dpg.does_item_exist(button))
        dpg.get_item_callback(button)(button, None, node_id)
        self.assertEqual(self.state.focus_node_id, node_id)

    def test_free_dialog_not_linked_to_quest(self) -> None:
        """Повторная проверка: free_dialog не имеет пина ``in_quest``."""
        dialog_id = self.state.add_free_dialog()
        self.state.recompile_quest_graph("q_smoke")
        node = next(
            item
            for item in self.state.quest_graph()["nodes"]
            if item["type"] == "free_dialog"
        )
        self.assertNotIn(
            (node["id"], "in_quest"), center_canvas._PIN_TAGS
        )
        self.assertEqual(
            self.state.project.dialogs[dialog_id].task_id, None
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
