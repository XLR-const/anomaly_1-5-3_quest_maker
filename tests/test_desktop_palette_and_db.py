"""Быстрые тесты Палитры, поиска по БД и конструкторов объектов."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

import dearpygui.dearpygui as dpg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import (  # noqa: E402
    CustomNpc,
    CustomSquad,
    ModProject,
)
from desktop_app.codegen import (  # noqa: E402
    PALETTE_CATEGORIES,
    normalize_palette,
)
from desktop_app.panels import left_db_search, left_tools  # noqa: E402
from desktop_app.panels.left_db_search import search_database  # noqa: E402
from desktop_app.project_io import (  # noqa: E402
    AQMPROJ_VERSION,
    build_project_payload,
    load_project,
    save_project,
)
from desktop_app.state import StudioState  # noqa: E402


def execute_project(source: str) -> ModProject:
    """Исполняет сгенерированный скрипт и возвращает проект.

    Args:
        source (str): Полный исходник проекта.

    Returns:
        ModProject: Результат ``create_project()``.
    """
    namespace: dict[str, object] = {"__name__": "_palette_test"}
    exec(compile(source, "<generated>", "exec"), namespace)
    factory = namespace["create_project"]
    project = factory()
    if not isinstance(project, ModProject):
        raise AssertionError("create_project() вернул не ModProject.")
    return project


def palette_ids(state: StudioState, category: str) -> list[str]:
    """Возвращает ID записей категории Палитры.

    Args:
        state (StudioState): Состояние редактора.
        category (str): Категория.

    Returns:
        list[str]: Список ID.
    """
    return [entry["id"] for entry in state.palette[category]]


class TestDatabaseSearch(unittest.TestCase):
    """Проверяет реальный поиск по встроенной ``anomaly_db.sqlite``."""

    def test_browse_all_categories(self) -> None:
        """Все категории UI возвращают записи из реальной БД."""
        for category, expected in (
            ("Смарты", "smarts"),
            ("NPC", "npcs"),
            ("Отряды", "squads"),
            ("Предметы", "items"),
        ):
            with self.subTest(category=category):
                rows = search_database("", category, limit=5)
                self.assertTrue(rows)
                self.assertTrue(all(row["category"] == expected for row in rows))
                self.assertTrue(all(row["id"] for row in rows))

    def test_factions_are_built_from_db(self) -> None:
        """Категория «Фракции» собирает faction из NPC и отрядов."""
        rows = search_database("", "Фракции", limit=20)
        self.assertTrue(rows)
        identifiers = {row["id"] for row in rows}
        self.assertIn("bandit", identifiers)
        self.assertTrue(rows[0]["description"].startswith("Фракция"))

    def test_query_returns_matching_item(self) -> None:
        """Поиск по точному ID предмета находит ту же запись."""
        samples = search_database("", "Предметы", limit=3)
        target = samples[0]["id"]
        found = search_database(target, "Предметы", limit=10)
        self.assertIn(target, {row["id"] for row in found})

    def test_cyrillic_location_and_name_search(self) -> None:
        """«кордон» находит смарты/NPC локации esc, «волк» — имя NPC."""
        smarts = search_database("кордон", "Смарты", limit=30)
        npcs = search_database("кордон", "NPC", limit=30)
        self.assertTrue(smarts)
        self.assertTrue(npcs)
        self.assertTrue(all(row["location"] == "esc" for row in smarts))
        self.assertTrue(all(row["location"] == "esc" for row in npcs))
        wolves = search_database("волк", "NPC", limit=30)
        self.assertTrue(
            any("волк" in row["label"].casefold() for row in wolves)
        )

    def test_russian_alias_search_and_palette_add(self) -> None:
        """Русские алиасы находят объекты БД и добавляются в Палитру."""
        for query in ("ак", "оружие", "бинт"):
            with self.subTest(query=query):
                self.assertTrue(
                    search_database(query, "Все", limit=30)
                )
        ak_rows = search_database("ак", "Предметы", limit=30)
        ak_item = next(row for row in ak_rows if row["id"] == "wpn_ak")
        self.assertEqual(ak_item["category"], "items")
        bandage_rows = search_database("бинт", "Предметы", limit=30)
        self.assertEqual(bandage_rows[0]["id"], "bandage")

        state = StudioState(ModProject(name="Alias Test"))
        added = state.add_to_palette(
            ak_item["category"], ak_item["id"], ak_item["label"]
        )
        self.assertTrue(added)
        self.assertIn(
            "wpn_ak", [entry["id"] for entry in state.palette["items"]]
        )
        self.assertIn("wpn_ak", state.live_python_code)

    def test_unknown_category_falls_back_to_all(self) -> None:
        """Неизвестная категория обрабатывается как «Все»."""
        rows = search_database("", "Неизвестно", limit=20)
        self.assertTrue(rows)
        self.assertGreaterEqual(
            len({row["category"] for row in rows}), 2
        )


class TestPaletteState(unittest.TestCase):
    """Проверяет Палитру, историю и перегенерацию кода."""

    def setUp(self) -> None:
        """Создаёт пустой проект и состояние редактора."""
        self.state = StudioState(ModProject(name="Palette Test"))

    def test_palette_has_exactly_four_categories(self) -> None:
        """Палитра строго из четырёх категорий без инфопоршней."""
        self.assertEqual(tuple(self.state.palette), PALETTE_CATEGORIES)
        self.assertNotIn("infos", self.state.palette)

    def test_add_and_remove_four_categories(self) -> None:
        """Добавление/удаление работает во всех категориях и меняет код."""
        samples = {
            "smarts": "smart_alpha",
            "npcs": "npc_alpha",
            "squads": "squad_alpha",
            "items": "item_alpha",
        }
        for category, item_id in samples.items():
            with self.subTest(category=category):
                before = self.state.live_python_code
                self.assertTrue(
                    self.state.add_to_palette(category, item_id, "Label")
                )
                self.assertIn(item_id, palette_ids(self.state, category))
                self.assertNotEqual(self.state.live_python_code, before)
                self.assertIn(item_id, self.state.live_python_code)
                self.assertFalse(
                    self.state.add_to_palette(category, item_id, "Label")
                )
                self.assertTrue(
                    self.state.remove_from_palette(category, item_id)
                )
                self.assertNotIn(item_id, palette_ids(self.state, category))
                self.assertFalse(
                    self.state.remove_from_palette(category, item_id)
                )

    def test_search_history_limited_to_25(self) -> None:
        """История хранит последние 25 записей, новые — первыми."""
        for index in range(30):
            self.state.record_search(
                f"query_{index}", "NPC", f"npc_{index}", f"NPC {index}"
            )
        self.assertEqual(len(self.state.search_history), 25)
        self.assertEqual(self.state.search_history[0]["query"], "query_29")
        self.assertEqual(self.state.search_history[0]["item_id"], "npc_29")
        self.assertEqual(
            self.state.search_history[-1]["query"], "query_5"
        )

    def test_aqmproj_roundtrip_palette_and_history(self) -> None:
        """``.aqmproj`` сохраняет и восстанавливает Палитру и историю."""
        self.state.add_to_palette("smarts", "smart_save", "Смарт")
        self.state.record_search("журов", "NPC", "esc_mayor_zhurov", "Журов")
        with tempfile.TemporaryDirectory() as tmp:
            path = save_project(
                Path(tmp) / "palette",
                self.state.project,
                palette=self.state.palette,
                node_positions={"npc": {"x": 1.0, "y": 2.0}},
                search_history=self.state.search_history,
            )
            document = load_project(path)
            self.assertEqual(document.version, AQMPROJ_VERSION)
            self.assertEqual(document.palette, self.state.palette)
            self.assertEqual(
                document.search_history, self.state.search_history
            )
            self.assertEqual(
                document.project.model_dump(),
                self.state.project.model_dump(),
            )
            self.assertEqual(
                set(document.palette), set(PALETTE_CATEGORIES)
            )

    def test_custom_npc_and_squad_render_to_executable_code(self) -> None:
        """CustomNpc/CustomSquad попадают в Палитру и исполняемый код."""
        npc = CustomNpc(
            id="npc_custom",
            name_ru="Проводник",
            name_en="Guide",
            faction="stalker",
            template_npc_id="stalker_1",
            spawn_smart="smart_custom",
            immortal=True,
            money_infinitive=True,
        )
        squad = CustomSquad(
            id="squad_custom",
            faction="bandit",
            npc=["npc_custom"],
            target_smart="smart_custom",
        )
        self.state.create_custom_npc(npc)
        self.state.create_custom_squad(squad)
        self.assertIn("npc_custom", self.state.project.npcs)
        self.assertIn("squad_custom", self.state.project.squads)
        self.assertTrue(
            any(
                entry["id"] == "npc_custom" and entry["is_custom"]
                for entry in self.state.palette["npcs"]
            )
        )
        self.assertTrue(
            any(
                entry["id"] == "squad_custom" and entry["is_custom"]
                for entry in self.state.palette["squads"]
            )
        )
        source = self.state.live_python_code
        self.assertIn("CustomNpc(", source)
        self.assertIn("CustomSquad(", source)
        restored = execute_project(source)
        self.assertEqual(
            restored.npcs["npc_custom"].name_ru, "Проводник"
        )
        self.assertTrue(restored.npcs["npc_custom"].immortal)
        self.assertTrue(
            restored.npcs["npc_custom"].money_infinitive
        )
        self.assertEqual(
            restored.squads["squad_custom"].npc, ["npc_custom"]
        )
        self.assertEqual(
            restored.squads["squad_custom"].target_smart, "smart_custom"
        )

    def test_normalize_palette_drops_infos(self) -> None:
        """Старый формат с ``infos`` приводится к четырём категориям."""
        normalized = normalize_palette(
            {"smarts": ["a"], "infos": ["secret"], "npcs": []}
        )
        self.assertNotIn("infos", normalized)
        self.assertEqual(normalized["smarts"][0]["id"], "a")

    def test_payload_contains_search_history(self) -> None:
        """Payload ``.aqmproj`` содержит palette и search_history."""
        payload = build_project_payload(
            self.state.project,
            palette=self.state.palette,
            search_history=[{"query": "x", "category": "NPC"}],
        )
        self.assertEqual(
            set(payload["palette"]), set(PALETTE_CATEGORIES)
        )
        self.assertEqual(payload["search_history"][0]["query"], "x")

    def test_palette_categories_are_four(self) -> None:
        """Ровно четыре категории; инфопоршни хранятся отдельно."""
        self.assertEqual(len(PALETTE_CATEGORIES), 4)
        self.assertNotIn("infos", PALETTE_CATEGORIES)
        self.assertEqual(tuple(self.state.palette), PALETTE_CATEGORIES)

    def test_info_portions_list_add_remove(self) -> None:
        """add/remove инфопоршня обновляют список и генерируемый код."""
        self.assertTrue(self.state.add_info_portion("pda_found"))
        self.assertIn("pda_found", self.state.info_portions)
        self.assertIn("INFO_PDA_FOUND", self.state.live_python_code)
        self.assertIn("INFO_PORTIONS", self.state.live_python_code)
        self.assertFalse(self.state.add_info_portion("pda_found"))
        self.assertTrue(self.state.remove_info_portion("pda_found"))
        self.assertNotIn("pda_found", self.state.info_portions)
        self.assertNotIn("INFO_PDA_FOUND", self.state.live_python_code)
        self.assertFalse(self.state.remove_info_portion("pda_found"))

    def test_palette_constant_collision(self) -> None:
        """Два похожих ID дают константы с суффиксом ``_2``."""
        self.assertTrue(self.state.add_to_palette("smarts", "a-b"))
        self.assertTrue(self.state.add_to_palette("smarts", "a_b"))
        self.assertIn("SMART_A_B: str = 'a-b'", self.state.live_python_code)
        self.assertIn(
            "SMART_A_B_2: str = 'a_b'", self.state.live_python_code
        )


class TestPaletteButtonGuiIntegration(unittest.TestCase):
    """Проверяет реальный DPG-колбэк кнопки «+ Палитра»."""

    def test_real_button_adds_item_to_palette_tree_and_code(self) -> None:
        """Клик через DPG callback добавляет предмет, виджет и ITEM-константу."""
        dpg.create_context()
        try:
            state = StudioState(ModProject(name="GUI Test"))
            with dpg.window(tag="gui_test_window"):
                left_tools.build("gui_test_window", state)
                db_tags = left_db_search.build("gui_test_window", state)

            dpg.set_value(db_tags["search_input"], "ак")
            dpg.set_value(db_tags["category_combo"], "Предметы")
            left_db_search._run_search(state, db_tags)

            table = db_tags["results_table"]
            button_tag = None
            for row in dpg.get_item_children(table, 1) or []:
                for child in dpg.get_item_children(row, 1) or []:
                    if (
                        "Button" in str(dpg.get_item_type(child))
                        and dpg.get_item_label(child) == "+ Палитра"
                    ):
                        button_tag = child
                        break
                if button_tag is not None:
                    break
            self.assertIsNotNone(button_tag, "Кнопка + Палитра не создана")
            user_data = dpg.get_item_user_data(button_tag)
            self.assertIsInstance(user_data, tuple)
            self.assertEqual(len(user_data), 3)
            category, item_id, _label = user_data
            callback = dpg.get_item_callback(button_tag)
            self.assertIsNotNone(callback, "DPG callback не зарегистрирован")

            callback(button_tag, None, user_data)

            self.assertEqual(category, "items")
            self.assertIn(
                item_id,
                [entry["id"] for entry in state.palette["items"]],
            )
            palette_tag = left_tools.get_palette_item_tag(
                "items", item_id
            )
            self.assertIsNotNone(palette_tag)
            self.assertTrue(dpg.does_item_exist(palette_tag))
            self.assertIn(
                item_id, str(dpg.get_value(palette_tag))
            )
            self.assertRegex(
                state.live_python_code,
                rf"ITEM_[A-Z0-9_]+: str = {re.escape(repr(item_id))}",
            )
            self.assertEqual(
                dpg.get_item_label(button_tag), "Добавлено [OK]"
            )
        finally:
            dpg.destroy_context()


    def test_real_remove_button_clears_palette_widgets_and_code(self) -> None:
        """Клик по «X» удаляет элемент из Палитры, дерева DPG и кода."""
        dpg.create_context()
        try:
            state = StudioState(ModProject(name="GUI Remove Test"))
            with dpg.window(tag="gui_remove_window"):
                left_tools.build("gui_remove_window", state)
                db_tags = left_db_search.build("gui_remove_window", state)

            dpg.set_value(db_tags["search_input"], "ак")
            dpg.set_value(db_tags["category_combo"], "Предметы")
            left_db_search._run_search(state, db_tags)

            table = db_tags["results_table"]
            add_button = None
            for row in dpg.get_item_children(table, 1) or []:
                for child in dpg.get_item_children(row, 1) or []:
                    if (
                        "Button" in str(dpg.get_item_type(child))
                        and dpg.get_item_label(child) == "+ Палитра"
                    ):
                        add_button = child
                        break
                if add_button is not None:
                    break
            self.assertIsNotNone(add_button)
            add_data = dpg.get_item_user_data(add_button)
            dpg.get_item_callback(add_button)(add_button, None, add_data)
            category, item_id, _label = add_data
            item_tag = left_tools.get_palette_item_tag(category, item_id)
            self.assertIsNotNone(item_tag)

            remove_tag = left_tools.get_palette_remove_tag(
                category, item_id
            )
            self.assertIsNotNone(remove_tag, "Кнопка X не создана")
            remove_data = dpg.get_item_user_data(remove_tag)
            self.assertEqual(remove_data, (category, item_id))
            remove_callback = dpg.get_item_callback(remove_tag)
            self.assertIsNotNone(remove_callback)
            remove_callback(remove_tag, None, remove_data)

            self.assertNotIn(
                item_id,
                [entry["id"] for entry in state.palette[category]],
            )
            self.assertIsNone(
                left_tools.get_palette_item_tag(category, item_id)
            )
            self.assertFalse(dpg.does_item_exist(item_tag))
            self.assertNotRegex(
                state.live_python_code,
                rf"ITEM_[A-Z0-9_]+: str = {re.escape(repr(item_id))}",
            )
            restored = [
                child
                for row in dpg.get_item_children(table, 1) or []
                for child in dpg.get_item_children(row, 1) or []
                if "Button" in str(dpg.get_item_type(child))
                and dpg.get_item_label(child) == "+ Палитра"
            ]
            self.assertTrue(restored)
        finally:
            dpg.destroy_context()


class PaletteDpgTest(unittest.TestCase):
    """DPG-интеграция Палитры и инфопоршней без ``start_dearpygui``."""

    @classmethod
    def setUpClass(cls) -> None:
        """Создаёт контекст и viewport без показа окна."""
        dpg.create_context()
        dpg.create_viewport(title="test", width=800, height=600)
        dpg.setup_dearpygui()

    @classmethod
    def tearDownClass(cls) -> None:
        """Уничтожает контекст Dear PyGui."""
        dpg.destroy_context()

    def test_info_list_widgets(self) -> None:
        """Вкладка Палитры создаёт список инфопоршней и обновляется."""
        state = StudioState(ModProject(name="DPG Palette"))
        with dpg.window(tag="main"):
            tags = left_tools.build("main", state)
        self.assertTrue(
            dpg.does_item_exist(tags["palette_container"])
        )
        self.assertTrue(dpg.does_item_exist(left_tools.INFO_LIST_TAG))
        self.assertTrue(dpg.does_item_exist(left_tools.INFO_INPUT_TAG))
        self.assertTrue(dpg.does_item_exist(left_tools.INFO_ADD_BUTTON))
        state.add_info_portion("pda_found")
        left_tools.refresh_info_portions(state)
        self.assertIn("pda_found", state.info_portions)
        texts: list[str] = []

        def collect(tag: int | str) -> None:
            item_type = str(dpg.get_item_type(tag))
            if "Text" in item_type:
                texts.append(str(dpg.get_value(tag)))
            for child in dpg.get_item_children(tag, 1) or []:
                collect(child)

        collect(left_tools.INFO_LIST_TAG)
        self.assertIn("pda_found", texts)


if __name__ == "__main__":
    unittest.main(verbosity=2)
