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

from aqm import ModProject  # noqa: E402
from desktop_app.panels import center_canvas, left_tools  # noqa: E402
from desktop_app.state import StudioState  # noqa: E402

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
        if dpg.does_item_exist("smoke_root"):
            dpg.delete_item("smoke_root")
        if dpg.does_item_exist("graph_node::q_smoke::root"):
            dpg.delete_item("graph_node::q_smoke::root")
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
