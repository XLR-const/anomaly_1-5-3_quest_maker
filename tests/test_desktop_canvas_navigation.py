"""Тесты навигации холста: ImNodes, сброс вида и авто-раскладка."""

from __future__ import annotations

import inspect
import sys
import tempfile
import unittest
from pathlib import Path

import dearpygui.dearpygui as dpg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import ModProject, Quest  # noqa: E402
from desktop_app.graph_model import (  # noqa: E402
    NODE_QUEST_ROOT,
    auto_layout_graph,
)
from desktop_app.panels import center_canvas  # noqa: E402
from desktop_app.state import StudioState  # noqa: E402


def make_state(name: str = "Nav") -> StudioState:
    """Создаёт проект с цепочкой этапов.

    Args:
        name (str): Имя проекта.

    Returns:
        StudioState: Состояние с квестом ``q_nav``.
    """
    state = StudioState(ModProject(name=name))
    state.add_quest("q_nav", "Навигация")
    state.add_graph_node("stage")
    state.add_graph_node("stage")
    return state


class CanvasNavigationTest(unittest.TestCase):
    """Проверяет отсутствие самодельной камеры и работу reset/auto-layout."""

    @classmethod
    def setUpClass(cls) -> None:
        """Создаёт DPG-контекст без запуска цикла отрисовки."""
        dpg.create_context()
        dpg.create_viewport(title="nav-test", width=1000, height=700)
        dpg.setup_dearpygui()

    @classmethod
    def tearDownClass(cls) -> None:
        """Уничтожает DPG-контекст."""
        dpg.destroy_context()

    def _build(self, state: StudioState) -> dict[str, int]:
        """Строит окно и холст.

        Args:
            state (StudioState): Состояние редактора.

        Returns:
            dict[str, int]: Теги центральной панели.
        """
        if dpg.does_item_exist("nav_root"):
            dpg.delete_item("nav_root")
        with dpg.window(tag="nav_root"):
            return center_canvas.build("nav_root", state)

    def test_no_custom_canvas_handlers(self) -> None:
        """Самодельные зум/панорама полностью удалены."""
        for name in (
            "ZOOM_MIN",
            "ZOOM_MAX",
            "ZOOM_STEP",
            "_CANVAS_ZOOM",
            "_ZOOM_PIVOT",
            "_ZOOM_FONTS",
            "_ZOOM_FONT_PATH",
            "ZOOM_FONT_REGISTRY",
            "CANVAS_WHEEL_REGISTRY",
            "_LAST_WHEEL_FRAME",
            "_LAST_PAN_POS",
            "_LAST_PAN_FRAME",
            "_font_path",
            "_zoom_font",
            "_update_pivot",
            "_display_position",
            "_base_position",
            "set_canvas_zoom",
            "_is_canvas_hovered",
            "_on_mouse_wheel",
            "_on_reset_zoom",
            "_on_middle_down",
            "_on_middle_release",
            "_on_middle_drag",
        ):
            self.assertFalse(
                hasattr(center_canvas, name), f"Остался атрибут {name}"
            )

    def test_no_set_item_pos_in_pan(self) -> None:
        """``set_item_pos`` не используется для панорамы."""
        source = inspect.getsource(center_canvas)
        self.assertNotIn("dpg.set_item_pos", source)

    def test_sync_positions_roundtrip(self) -> None:
        """grid-позиция DPG возвращается в модель без искажений."""
        state = make_state()
        self._build(state)
        node = state.quest_graph()["nodes"][1]
        tag = center_canvas.get_node_tag(node["id"])
        dpg.set_item_pos(tag, [123.0, 77.0])
        center_canvas._sync_positions(state)
        self.assertEqual(node["pos"], [123.0, 77.0])
        self.assertEqual(
            state.node_positions[f"graph_base:q_nav:{node['id']}"],
            {"x": 123.0, "y": 77.0},
        )

    def test_reset_view_recreates_editor(self) -> None:
        """Сброс вида пересоздаёт editor context и все реестры."""
        state = make_state()
        tags = self._build(state)
        old_editor = tags["node_editor"]
        center_canvas.reset_view(state)
        self.assertTrue(dpg.does_item_exist(center_canvas.NODE_EDITOR_TAG))
        self.assertEqual(
            len(center_canvas._NODE_TAGS), len(state.quest_graph()["nodes"])
        )
        self.assertTrue(dpg.does_item_exist(tags["canvas_host"]))
        self.assertIsNotNone(center_canvas._NODE_TAGS)
        self.assertTrue(dpg.does_item_exist(old_editor))

    def test_auto_layout_deterministic(self) -> None:
        """Две одинаковые модели дают одинаковые координаты."""
        first = make_state("A")
        second = make_state("B")
        first.auto_layout_all()
        second.auto_layout_all()
        first_pos = [n["pos"] for n in first.quest_graph()["nodes"]]
        second_pos = [n["pos"] for n in second.quest_graph()["nodes"]]
        self.assertEqual(first_pos, second_pos)

    def test_auto_layout_cycle(self) -> None:
        """Цикл в графе не вешает раскладку."""
        state = make_state()
        graph = state.quest_graph()
        stages = [n for n in graph["nodes"] if n["type"] == "stage"]
        graph["links"] = [
            {"id": "l1", "from": stages[0]["id"], "from_pin": "out_next",
             "to": stages[1]["id"], "to_pin": "in_prev"},
            {"id": "l2", "from": stages[1]["id"], "from_pin": "out_next",
             "to": stages[0]["id"], "to_pin": "in_prev"},
        ]
        auto_layout_graph(graph)
        for node in graph["nodes"]:
            self.assertEqual(len(node["pos"]), 2)

    def test_import_applies_layout(self) -> None:
        """Импорт ``.py`` раскладывает граф и сбрасывает вид."""
        from desktop_app.app import StudioApp
        from desktop_app.project_io import export_python_script

        source_state = make_state("Import")
        quest = source_state.project.quests["q_nav"]
        self.assertIsInstance(quest, Quest)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.py"
            export_python_script(
                source_state.project, path, source_state.palette
            )
            target = StudioState(ModProject(name="Target"))
            app = StudioApp(target)
            with dpg.window(tag="nav_import_root"):
                app._build_ui()
            app._on_import_selected(None, {"file_path_name": str(path)})
            graph = target.quest_graph("q_nav")
            root = next(
                n for n in graph["nodes"] if n["type"] == NODE_QUEST_ROOT
            )
            stage = next(n for n in graph["nodes"] if n["type"] == "stage")
            self.assertEqual(root["pos"], [40.0, 40.0])
            self.assertEqual(stage["pos"], [470.0, 40.0])
            self.assertTrue(
                dpg.does_item_exist(center_canvas.NODE_EDITOR_TAG)
            )
        if dpg.does_item_exist("main_window"):
            dpg.delete_item("main_window")


if __name__ == "__main__":
    unittest.main(verbosity=2)
