"""MVP-тесты Qt Studio: модели, компиляция и headless-интерфейс."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm import ModProject, SpawnSquad  # noqa: E402
from aqm.core.validator import ProjectValidator as ModValidator  # noqa: E402
from qt_studio.compiler import build_mod_project, generate_python_code  # noqa: E402
from qt_studio.io_project import (  # noqa: E402
    load_workspace_json,
    save_workspace_json,
)
from qt_studio.models import (  # noqa: E402
    DialogDraft,
    PhraseNode,
    StageDraft,
    make_default_workspace,
)


class WorkspaceModelTests(unittest.TestCase):
    """Черновики, этапы и ветвление реплик."""

    def test_default_workspace_is_ready(self) -> None:
        workspace = make_default_workspace("demo_mod")
        self.assertEqual(workspace.workspace_name, "demo_mod")
        self.assertEqual(len(workspace.quests), 1)
        quest = workspace.quests[0]
        self.assertEqual(quest.id, "starter_quest")
        self.assertEqual(quest.take_dialog.id, "starter_quest_take")
        self.assertTrue(quest.stages)
        self.assertTrue(quest.take_dialog.phrases)
        self.assertEqual(quest.take_dialog.phrases[0].speaker, "actor")
        self.assertEqual(
            quest.take_dialog.phrases[0].children[0].actions[0]["type"],
            "give_task",
        )
        self.assertEqual(
            [dialog.id for dialog in quest.stages[0].dialogs],
            ["starter_quest_turnin"],
        )

    def test_edit_and_reorder_stages(self) -> None:
        workspace = make_default_workspace()
        quest = workspace.quests[0]
        quest.title_ru = "Новый сюжет"
        quest.giver_npc = "esc_3_16_military_trader"
        quest.reward_money = 5000

        first = quest.stages[0]
        second = quest.add_stage("Второй этап")
        self.assertEqual(len(quest.stages), 2)
        self.assertIs(quest.stages[1], second)

        new_index = quest.move_stage(1, -1)
        self.assertEqual(new_index, 0)
        self.assertEqual(quest.stages[0].title_ru, "Второй этап")
        self.assertIs(quest.stages[1], first)

        project = build_mod_project(workspace)
        built = project.quests["starter_quest"]
        self.assertEqual(built.title_ru, "Новый сюжет")
        self.assertEqual(built.reward_money, 5000)
        self.assertEqual(built.stages[0].title_ru, "Второй этап")

    def test_phrase_node_branching_and_bfs(self) -> None:
        workspace = make_default_workspace()
        take = workspace.quests[0].take_dialog
        root = take.phrases[0]
        self.assertEqual(len(root.children), 1)

        root.children[0].children.append(
            PhraseNode(id="p9", speaker="actor", text_ru="Ветка игрока")
        )
        project = build_mod_project(workspace)
        dialog = project.dialogs["starter_quest_take"]

        self.assertEqual(dialog.phrases[0].next_phrases, [1])
        self.assertEqual(dialog.phrases[1].next_phrases, [2])
        self.assertEqual(dialog.phrases[2].text_ru, "Ветка игрока")
        self.assertTrue(all(key == phrase.id for key, phrase in dialog.phrases.items()))

    def test_squad_death_condition_registers_custom_squad(self) -> None:
        workspace = make_default_workspace("squad_mod")
        stage = workspace.quests[0].stages[0]
        stage.start_actions.append(
            {
                "type": "spawn_squad",
                "squad_alias": "bandit_squad",
                "smart_alias": "zat_b7",
            }
        )
        stage.transition_conditions.append(
            {
                "type": "squad_dead",
                "squad_id": "bandit_squad",
                "death_info": "bandits_dead",
            }
        )

        project = build_mod_project(workspace)
        built = project.quests["starter_quest"].stages[0]
        self.assertIsNotNone(built.target_squad_id)
        self.assertNotEqual(built.target_squad_id, "bandit_squad")
        self.assertNotIn("complete", project.quests["starter_quest"].transfer_conditions.get(0, {}))

        squad = project.squads[built.target_squad_id]
        self.assertEqual(squad.template_squad_id, "bandit_squad")
        self.assertEqual(squad.death_infos, ["bandits_dead"])

        spawn = built.on_start_actions[0]
        self.assertIsInstance(spawn, SpawnSquad)
        self.assertEqual(spawn.squad_alias, built.target_squad_id)

    def test_generated_code_executes_and_validates(self) -> None:
        workspace = make_default_workspace("code_mod")
        quest = workspace.quests[0]
        quest.stages[0].start_actions.append(
            {"type": "give_info", "info": "code_mod_started"}
        )
        quest.stages[0].transition_conditions.append(
            {"type": "has_item", "item_alias": "itm_pda_common", "count": 1}
        )

        code = generate_python_code(workspace)
        self.assertIn("from aqm import", code)
        self.assertIn("def create_project() -> ModProject:", code)
        compile(code, "<qt_studio_generated>", "exec")

        namespace: dict[str, object] = {}
        exec(code, namespace)  # noqa: S102 - проверяем именно исполняемость
        factory = namespace["create_project"]
        project = factory()

        self.assertIsInstance(project, ModProject)
        built = project.quests["starter_quest"]
        self.assertEqual(built.id, "starter_quest")
        self.assertEqual(len(built.stages), 1)
        self.assertEqual(built.stages[0].on_start_actions[0].info, "code_mod_started")

        validator = ModValidator(None)  # type: ignore[arg-type]
        self.assertTrue(validator.validate_project(project))


class QtStudioWindowTests(unittest.TestCase):
    """Headless-проверка окна и вкладки кода."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_and_code_tab(self) -> None:
        from qt_studio.app import MainWindow

        window = MainWindow()
        try:
            self.assertEqual(window.quest_count, 1)
            self.assertGreaterEqual(window.tabs.count(), 3)
            self.assertEqual(window.tabs.tabText(window.plus_index), "+")
            self.assertEqual(
                window.tabs.tabText(window.code_index), "Код (.py)"
            )

            window.select_code_tab()
            self.assertEqual(window.tabs.currentIndex(), window.code_index)
            code = window.code_page.editor.toPlainText()
            self.assertIn("def create_project", code)
            self.assertIn("ModProject(", code)
            self.assertTrue(window.code_page.editor.isReadOnly())
        finally:
            window.close()

    def test_stage_buttons_and_phrase_tree_widget(self) -> None:
        from qt_studio.app import MainWindow
        from qt_studio.models import DialogDraft

        window = MainWindow()
        try:
            editor = window.quest_editor(0)
            editor.add_stage()
            self.assertEqual(len(editor.quest.stages), 2)
            added_title = editor.quest.stages[-1].title_ru
            editor.move_stage(-1)
            self.assertEqual(editor.quest.stages[0].title_ru, added_title)
        finally:
            window.close()

        from qt_studio.widgets.phrase_tree import PhraseTreeWidget

        dialog = DialogDraft(id="widget_dialog")
        tree = PhraseTreeWidget()
        tree.set_dialog(dialog)
        tree.tree.setCurrentItem(tree.tree.topLevelItem(0))
        branch = tree.add_branch()
        self.assertIsNotNone(branch)
        self.assertEqual(len(dialog.phrases[0].children), 1)
        self.assertEqual(dialog.phrases[0].children[0].speaker, "npc")

    def test_wheel_guard_blocks_closed_combo_and_spin(self) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox

        from qt_studio.theme import install_wheel_guard

        install_wheel_guard(self.app)

        def wheel_event() -> QWheelEvent:
            return QWheelEvent(
                QPointF(1, 1),
                QPointF(1, 1),
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.NoButton,
                Qt.NoModifier,
                Qt.NoScrollPhase,
                False,
            )

        combo = QComboBox()
        combo.addItems(["a", "b"])
        combo.setCurrentIndex(0)
        QApplication.sendEvent(combo, wheel_event())
        self.assertEqual(combo.currentIndex(), 0)

        spin = QSpinBox()
        spin.setRange(0, 10)
        spin.setValue(5)
        QApplication.sendEvent(spin, wheel_event())
        self.assertEqual(spin.value(), 5)

    def test_remove_current_stage_dialog(self) -> None:
        from qt_studio.widgets.forms import StageForm

        stage = StageDraft(
            id="s1",
            dialogs=[DialogDraft(id="d1"), DialogDraft(id="d2")],
        )
        form = StageForm(stage)
        form.dialog_tabs.setCurrentIndex(0)
        form.remove_dialog()
        self.assertEqual([dialog.id for dialog in stage.dialogs], ["d2"])
        self.assertEqual(form.dialog_tabs.count(), 1)
        form.remove_dialog()
        self.assertEqual(stage.dialogs, [])


class RightPanelAndPersistenceTests(unittest.TestCase):
    """Поиск по БД, палитра, инфопоршни, JSON и сборка gamedata."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_database_search_and_palette_add(self) -> None:
        from qt_studio.widgets.db_search import DatabaseSearchWidget
        from qt_studio.widgets.palette_panel import PalettePanel

        workspace = make_default_workspace("search_mod")
        search = DatabaseSearchWidget(workspace)
        palette = PalettePanel(workspace)
        try:
            self.assertIsNotNone(search.db)
            ak_results = search.search("ак")
            self.assertTrue(ak_results, "Поиск «ак» не нашёл ни одного ассета")
            self.assertGreater(search.results_table.rowCount(), 0)
            self.assertTrue(search.add_result_to_palette(0))

            kordon_results = search.search("кордон")
            self.assertTrue(
                kordon_results, "Поиск «кордон» не нашёл ни одного ассета"
            )
            self.assertTrue(search.add_result_to_palette(0))

            total = sum(len(items) for items in workspace.palette.values())
            self.assertGreaterEqual(total, 2)
            palette.refresh()
            self.assertEqual(
                total, sum(widget.count() for widget in palette.lists.values())
            )
        finally:
            search.close()

    def test_palette_info_portions_add_and_remove(self) -> None:
        from qt_studio.widgets.palette_panel import PalettePanel

        workspace = make_default_workspace("palette_mod")
        panel = PalettePanel(workspace)
        self.assertTrue(panel.add_info("quest_started"))
        self.assertTrue(panel.add_info("quest_done"))
        self.assertEqual(
            workspace.info_portions, ["quest_started", "quest_done"]
        )
        self.assertEqual(panel.info_list.count(), 2)

        self.assertTrue(panel.remove_info(0))
        self.assertEqual(workspace.info_portions, ["quest_done"])
        self.assertEqual(panel.info_list.count(), 1)

        self.assertTrue(panel.add_palette_item("smarts", "zat_b7", "Затон"))
        self.assertEqual(workspace.palette["smarts"][0]["id"], "zat_b7")
        self.assertTrue(panel.remove_palette_item("smarts", 0))
        self.assertEqual(workspace.palette["smarts"], [])

    def test_workspace_json_roundtrip_with_palette_and_infos(self) -> None:
        workspace = make_default_workspace("json_mod")
        workspace.quests[0].title_ru = "Сохранённый квест"
        workspace.quests[0].stages[0].descr_ru = "Описание после загрузки"
        workspace.quests[0].take_dialog.phrases[0].text_ru = "Есть работа?"
        workspace.add_to_palette("items", "itm_pda_common", "ПДА")
        workspace.add_to_palette("npcs", "esc_2_12_stalker_wolf", "Волк")
        workspace.add_info_portion("json_mod_started")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.json"
            save_workspace_json(workspace, path)
            self.assertTrue(path.is_file())
            loaded = load_workspace_json(path)

        self.assertEqual(loaded.workspace_name, "json_mod")
        self.assertEqual(loaded.quests[0].title_ru, "Сохранённый квест")
        self.assertEqual(
            loaded.quests[0].stages[0].descr_ru, "Описание после загрузки"
        )
        self.assertEqual(
            loaded.quests[0].take_dialog.phrases[0].text_ru, "Есть работа?"
        )
        self.assertEqual(loaded.palette["items"][0]["id"], "itm_pda_common")
        self.assertEqual(loaded.palette["npcs"][0]["label"], "Волк")
        self.assertEqual(loaded.info_portions, ["json_mod_started"])

    def test_validate_and_build_panel(self) -> None:
        from qt_studio.widgets.build_panel import BuildPanel

        workspace = make_default_workspace("build_mod")
        panel = BuildPanel(workspace)
        with tempfile.TemporaryDirectory() as tmp:
            panel.output_edit.setText(str(Path(tmp) / "out"))
            self.assertTrue(panel.run_validation())
            log = panel.log.toPlainText()
            self.assertIn("[OK] Ошибок не обнаружено", log)

            self.assertTrue(panel.run_build())
            log = panel.log.toPlainText()
            self.assertIn("[OK] Сборка завершена", log)
            self.assertIsNotNone(panel.last_gamedata_dir)
            self.assertTrue(panel.last_gamedata_dir.is_dir())

            names = {path.name for path in panel.last_files}
            self.assertIn("tm_build_mod.ltx", names)
            self.assertIn("dialogs_build_mod.xml", names)
            self.assertIn("build_mod_quests.script", names)
            for relative in (
                "configs/misc/task/tm_build_mod.ltx",
                "configs/gameplay/dialogs_build_mod.xml",
                "scripts/build_mod_quests.script",
            ):
                self.assertTrue(
                    (panel.last_gamedata_dir / relative).is_file(),
                    f"Не создан файл gamedata/{relative}",
                )


if __name__ == "__main__":
    unittest.main()
