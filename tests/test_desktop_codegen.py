"""Быстрые тесты генератора кода и формата ``.aqmproj``.

Полный набор из 385 тестов ядра здесь не запускается. Запуск::

    .\\venv\\Scripts\\python.exe -m unittest tests\\test_desktop_codegen.py -v
"""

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
    CustomNpc,
    CustomSquad,
    Dialog,
    GiveInfo,
    GiveItem,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    SpawnSquad,
    Stage,
)
from desktop_app.codegen import (  # noqa: E402
    PALETTE_CATEGORIES,
    PaletteIndex,
    default_palette,
    generate_python_script,
    normalize_palette,
    render_literal,
)
from desktop_app.project_io import (  # noqa: E402
    AQMPROJ_VERSION,
    build_project_payload,
    export_python_script,
    import_python_script,
    load_project,
    save_project,
)
from desktop_app.state import StudioState  # noqa: E402


def make_project() -> ModProject:
    """Создаёт небольшой валидный проект для тестов.

    Returns:
        ModProject: Квест, диалог, NPC и отряд со ссылками палитры.
    """
    return ModProject(
        name="Тестовый проект",
        quests={
            "quest_1": Quest(
                id="quest_1",
                dialog_id="dlg_1",
                title_ru="Тестовый квест",
                title_en="Test quest",
                stages={
                    0: Stage(
                        id=0,
                        title_ru="Этап 1",
                        title_en="Stage 1",
                        target_alias="smart_test",
                        on_start_actions=[
                            GiveInfo(info="info_start"),
                            SpawnSquad(
                                squad_alias="squad_test",
                                smart_alias="smart_test",
                            ),
                        ],
                    )
                },
            )
        },
        dialogs={
            "dlg_1": Dialog(
                id="dlg_1",
                npc_alias="guide",
                task_id="quest_1",
                phrases={
                    0: Phrase(
                        id=0,
                        text_ru="Привет, сталкер.",
                        text_en="Hello, stalker.",
                        preconditions=[HasInfo(info="info_start")],
                        actions=[GiveItem(item_alias="item_test", count=1)],
                    )
                },
            )
        },
        npcs={
            "npc_test": CustomNpc(
                id="npc_test",
                faction="stalker",
                template_npc_id="stalker_1",
                name_ru="Гид",
                name_en="Guide",
            )
        },
        squads={
            "squad_test": CustomSquad(
                id="squad_test",
                faction="stalker",
                npc=["sim_default_stalker_1"],
            )
        },
    )


def exec_script(source: str) -> dict[str, object]:
    """Исполняет сгенерированный скрипт и возвращает его пространство имён.

    Args:
        source (str): Исходник проекта.

    Returns:
        dict[str, object]: Глобальные имена скрипта.
    """
    namespace: dict[str, object] = {"__name__": "_test_generated"}
    exec(compile(source, "<generated>", "exec"), namespace)
    return namespace


class TestGeneratePythonScript(unittest.TestCase):
    """Проверяет чистоту, исполняемость и перегенерацию скрипта."""

    def setUp(self) -> None:
        """Готовит эталонный проект."""
        self.project = make_project()

    def test_script_has_valid_syntax(self) -> None:
        """Скрипт компилируется без SyntaxError."""
        source = generate_python_script(self.project)
        compile(source, "<generated>", "exec")

    def test_script_imports_aqm_and_defines_factory(self) -> None:
        """Скрипт содержит публичный импорт и фабрику create_project."""
        source = generate_python_script(self.project)
        self.assertIn(
            "from aqm import CustomNpc, CustomSquad, ModProject", source
        )
        self.assertIn("def create_project() -> ModProject:", source)
        self.assertLess(source.index("PALETTE"), source.index("def create_project"))

    def test_create_project_restores_model(self) -> None:
        """create_project() возвращает эквивалентную модель."""
        namespace = exec_script(generate_python_script(self.project))
        factory = namespace["create_project"]
        self.assertTrue(callable(factory))
        restored = factory()
        self.assertIsInstance(restored, ModProject)
        self.assertEqual(restored.model_dump(), self.project.model_dump())

    def test_palette_constants_are_embedded(self) -> None:
        """Пользовательская палитра попадает в PALETTE и SMART/NPC/... константы."""
        palette = {
            "smarts": [
                {"id": "smart_a", "label": "Смарт A", "is_custom": False}
            ],
            "npcs": ["npc_a", "npc_a"],
            "squads": [{"id": "squad_a", "label": "Отряд"}],
            "items": [],
            "infos": ["info_a"],
        }
        source = generate_python_script(self.project, palette)
        namespace = exec_script(source)
        self.assertEqual(namespace["PALETTE"]["smarts"][0]["id"], "smart_a")
        self.assertEqual(namespace["PALETTE"]["npcs"][0]["id"], "npc_a")
        self.assertEqual(len(namespace["PALETTE"]["npcs"]), 1)
        self.assertNotIn("infos", namespace["PALETTE"])
        self.assertIn("SMART_SMART_A: str", source)
        self.assertIn("NPC_NPC_A: str", source)
        self.assertEqual(namespace["SMART_SMART_A"], "smart_a")
        self.assertEqual(namespace["NPC_NPC_A"], "npc_a")

    def test_palette_change_regenerates_script(self) -> None:
        """Изменение палитры полностью меняет скрипт и константу."""
        first = generate_python_script(
            self.project, {"smarts": ["smart_a"]}
        )
        second = generate_python_script(
            self.project, {"smarts": ["smart_b"]}
        )
        self.assertNotEqual(first, second)
        palette = exec_script(second)["PALETTE"]
        self.assertEqual(palette["smarts"][0]["id"], "smart_b")

    def test_model_change_regenerates_script(self) -> None:
        """Изменение модели меняет код и восстанавливается фабрикой."""
        first = generate_python_script(self.project)
        self.project.quests["quest_1"].title_ru = "Обновлённый квест"
        second = generate_python_script(self.project)
        self.assertNotEqual(first, second)
        restored = exec_script(second)["create_project"]()
        self.assertEqual(
            restored.quests["quest_1"].title_ru, "Обновлённый квест"
        )

    def test_default_palette_collects_references(self) -> None:
        """Палитра по умолчанию собирает 4 категории без инфопоршней."""
        palette = default_palette(self.project)
        self.assertEqual(tuple(palette), PALETTE_CATEGORIES)
        ids = {
            category: [entry["id"] for entry in palette[category]]
            for category in PALETTE_CATEGORIES
        }
        self.assertIn("npc_test", ids["npcs"])
        self.assertIn("squad_test", ids["squads"])
        self.assertIn("smart_test", ids["smarts"])
        self.assertIn("item_test", ids["items"])
        self.assertNotIn("infos", palette)

    def test_normalize_palette_accepts_dict_entries(self) -> None:
        """Палитра принимает строки/словари и убирает дубликаты."""
        normalized = normalize_palette(
            {
                "smarts": [{"alias": "smart_a"}, {"section": "smart_a"}],
                "npcs": {"id": "npc_a"},
            }
        )
        self.assertEqual(normalized["smarts"][0]["id"], "smart_a")
        self.assertEqual(len(normalized["smarts"]), 1)
        self.assertEqual(normalized["npcs"][0]["id"], "npc_a")
        self.assertEqual(normalized["items"], [])

    def test_wrong_project_type_raises(self) -> None:
        """Не-ModProject отклоняется генератором."""
        with self.assertRaises(TypeError):
            generate_python_script("not a project")  # type: ignore[arg-type]

    def test_info_constants_emitted(self) -> None:
        """Каждый инфопоршень даёт константу INFO_* и попадает в INFO_PORTIONS."""
        source = generate_python_script(
            self.project,
            info_portions=["info_start", "pda_found", "esc-port"],
        )
        namespace = exec_script(source)
        self.assertEqual(
            namespace["INFO_PORTIONS"],
            ["info_start", "pda_found", "esc-port"],
        )
        self.assertIn("INFO_INFO_START: str = 'info_start'", source)
        self.assertIn("INFO_PDA_FOUND: str = 'pda_found'", source)
        self.assertIn("INFO_ESC_PORT: str = 'esc-port'", source)
        self.assertEqual(namespace["INFO_INFO_START"], "info_start")

    def test_palette_constants_substituted(self) -> None:
        """PROJECT_DATA ссылается на константы палитры, а не на сырые строки."""
        palette = {
            "smarts": ["smart_test"],
            "npcs": ["npc_test"],
            "squads": ["squad_test"],
            "items": ["item_test"],
        }
        source = generate_python_script(self.project, palette)
        self.assertIn("ITEM_ITEM_TEST", source)
        self.assertIn("SMART_SMART_TEST", source)
        self.assertIn("SQUAD_SQUAD_TEST", source)
        self.assertIn("'item_alias': ITEM_ITEM_TEST", source)
        self.assertIn("'smart_alias': SMART_SMART_TEST", source)
        self.assertIn("'squad_alias': SQUAD_SQUAD_TEST", source)
        self.assertNotIn("'item_alias': 'item_test'", source)
        namespace = exec_script(source)
        self.assertEqual(namespace["ITEM_ITEM_TEST"], "item_test")
        restored = namespace["create_project"]()
        self.assertEqual(restored.model_dump(), self.project.model_dump())

    def test_generated_script_exec_roundtrip(self) -> None:
        """exec сгенерированного файла восстанавливает model_dump проекта."""
        state = StudioState(self.project, auto_en=True)
        state.add_to_palette("items", "item_test", "item_test")
        state.add_info_portion("pda_found")
        namespace = exec_script(state.live_python_code)
        restored = namespace["create_project"]()
        self.assertEqual(restored.model_dump(), state.project.model_dump())
        self.assertIn("pda_found", namespace["INFO_PORTIONS"])

    def test_model_extra_preserved(self) -> None:
        """Неизвестные поля модели сохраняются в .py и обратно."""
        payload = make_project().model_dump(mode="python")
        payload["custom_flag"] = {"nested": [1, 2]}
        project = ModProject.model_validate(payload)
        source = generate_python_script(project)
        restored = exec_script(source)["create_project"]()
        self.assertEqual(
            restored.model_dump()["custom_flag"], {"nested": [1, 2]}
        )

    def test_deterministic_output(self) -> None:
        """Две генерации одного состояния дают идентичную строку."""
        palette = default_palette(self.project)
        first = generate_python_script(
            self.project, palette, ["info_start", "pda_found"]
        )
        second = generate_python_script(
            self.project, palette, ["info_start", "pda_found"]
        )
        self.assertEqual(first, second)
        self.assertEqual(first.encode("utf-8"), second.encode("utf-8"))

    def test_float_non_finite_rejected(self) -> None:
        """NaN/inf в литерале отклоняются кодом GRAPH-FLOAT-001."""
        with self.assertRaises(ValueError) as caught:
            render_literal({"bad": float("nan")})
        self.assertIn("GRAPH-FLOAT-001", str(caught.exception))
        with self.assertRaises(ValueError) as caught_inf:
            render_literal({"bad": float("inf")})
        self.assertIn("GRAPH-FLOAT-001", str(caught_inf.exception))

    def test_palette_index_collision_and_lookup(self) -> None:
        """PaletteIndex разрешает коллизии и индексирует инфопоршни."""
        index = PaletteIndex(
            {"smarts": ["a-b", "a_b"], "infos": []},
            ["a-b"],
        )
        self.assertEqual(index.constant_for("smarts", "a-b"), "SMART_A_B")
        self.assertEqual(index.constant_for("smarts", "a_b"), "SMART_A_B_2")
        self.assertEqual(index.constant_for("infos", "a-b"), "INFO_A_B")
        self.assertIsNone(index.constant_for("smarts", "missing"))


class TestProjectFormat(unittest.TestCase):
    """Проверяет round-trip ``.aqmproj`` и импорт/экспорт ``.py``."""

    def setUp(self) -> None:
        """Готовит проект, палитру и позиции узлов."""
        self.project = make_project()
        self.palette = {
            "smarts": [
                {"id": "smart_test", "label": "smart_test", "is_custom": False}
            ],
            "npcs": [
                {
                    "id": "npc_test",
                    "label": "Гид",
                    "is_custom": True,
                }
            ],
            "squads": [
                {
                    "id": "squad_test",
                    "label": "squad_test",
                    "is_custom": True,
                }
            ],
            "items": [
                {"id": "item_test", "label": "item_test", "is_custom": False}
            ],
        }
        self.positions = {
            "quest_1": {"x": 120.5, "y": -40.0},
            "dlg_1": {"x": 320.0, "y": 80.0},
        }

    def test_payload_contains_required_keys(self) -> None:
        """Payload содержит версию, скрипт, палитру и позиции узлов."""
        payload = build_project_payload(
            self.project,
            palette=self.palette,
            node_positions=self.positions,
        )
        self.assertEqual(payload["version"], AQMPROJ_VERSION)
        self.assertIn("def create_project", payload["python_script"])
        self.assertEqual(payload["palette"], self.palette)
        self.assertEqual(
            payload["node_positions"]["quest_1"],
            {"x": 120.5, "y": -40.0},
        )
        json.dumps(payload, ensure_ascii=False)

    def test_aqmproj_roundtrip(self) -> None:
        """Сохранение и загрузка .aqmproj сохраняют проект и метаданные."""
        with tempfile.TemporaryDirectory() as tmp:
            path = save_project(
                Path(tmp) / "roundtrip",
                self.project,
                palette=self.palette,
                node_positions=self.positions,
                settings={"mod_slug": "test_mod", "author": "tester"},
            )
            self.assertEqual(path.suffix, ".aqmproj")
            self.assertTrue(path.is_file())
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(raw),
                {
                    "version",
                    "python_script",
                    "palette",
                    "node_positions",
                    "search_history",
                    "settings",
                    "quest_graphs",
                    "info_portions",
                    "free_dialog_ids",
                    "chapter_sources",
                    "auto_en",
                    "graph_format_version",
                },
            )
            document = load_project(path)
            self.assertEqual(document.version, AQMPROJ_VERSION)
            self.assertEqual(
                document.project.model_dump(), self.project.model_dump()
            )
            self.assertEqual(document.palette, self.palette)
            self.assertEqual(document.node_positions, self.positions)
            self.assertEqual(document.settings["mod_slug"], "test_mod")

    def test_python_export_import_roundtrip(self) -> None:
        """Экспорт в .py и импорт восстанавливают эквивалентный проект."""
        with tempfile.TemporaryDirectory() as tmp:
            path = export_python_script(
                self.project, Path(tmp) / "exported", self.palette
            )
            self.assertEqual(path.suffix, ".py")
            source = path.read_text(encoding="utf-8")
            self.assertIn(
            "from aqm import CustomNpc, CustomSquad, ModProject", source
        )
            restored = import_python_script(path)
            self.assertEqual(
                restored.model_dump(), self.project.model_dump()
            )

    def test_load_rejects_newer_version(self) -> None:
        """Файл с более новой версией формата не загружается."""
        payload = build_project_payload(self.project, palette=self.palette)
        payload["version"] = AQMPROJ_VERSION + 1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "future.aqmproj"
            path.write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                load_project(path)

    def test_import_requires_factory(self) -> None:
        """Скрипт без create_project() отклоняется."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.py"
            path.write_text("X = 1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                import_python_script(path)


class TestStudioStateQuestOps(unittest.TestCase):
    """Проверяет автоматические ID, переименование и удаление квестов."""

    def setUp(self) -> None:
        """Готовит состояние с проектом ``quest_1`` и диалогом ``dlg_1``."""
        self.state = StudioState(make_project())

    def test_auto_quest_id_increments(self) -> None:
        """Свободный ID продолжает нумерацию quest_1, quest_2, ..."""
        self.assertEqual(self.state.next_quest_id(), "quest_2")
        created = self.state.add_quest()
        self.assertEqual(created, "quest_2")
        self.assertEqual(self.state.next_quest_id(), "quest_3")

    def test_add_quest_accepts_title_and_regenerates_code(self) -> None:
        """Новый квест получает RUS-название и попадает в live-код."""
        created = self.state.add_quest("custom_quest", "Свой квест")
        self.assertEqual(created, "custom_quest")
        self.assertEqual(
            self.state.project.quests[created].title_ru, "Свой квест"
        )
        self.assertEqual(self.state.active_quest, "custom_quest")
        self.assertIn("custom_quest", self.state.live_python_code)
        self.assertIn("Свой квест", self.state.live_python_code)

    def test_rename_quest_updates_key_references_and_code(self) -> None:
        """Переименование меняет ключ, ID, task_id диалога и позицию узла."""
        self.state.node_positions["quest_1"] = {"x": 10.0, "y": 20.0}
        renamed = self.state.rename_quest(
            "quest_1", "quest_main", "Главный квест"
        )
        self.assertEqual(renamed, "quest_main")
        self.assertEqual(list(self.state.project.quests), ["quest_main"])
        quest = self.state.project.quests["quest_main"]
        self.assertEqual(quest.id, "quest_main")
        self.assertEqual(quest.title_ru, "Главный квест")
        self.assertEqual(
            self.state.project.dialogs["dlg_1"].task_id, "quest_main"
        )
        self.assertIn("quest_main", self.state.node_positions)
        self.assertNotIn("quest_1", self.state.node_positions)
        self.assertEqual(self.state.active_quest, "quest_main")
        self.assertIn("quest_main", self.state.live_python_code)

    def test_rename_to_existing_id_raises(self) -> None:
        """Нельзя переименовать квест в занятый ID."""
        self.state.add_quest("quest_2", "Второй")
        with self.assertRaises(ValueError):
            self.state.rename_quest("quest_1", "quest_2")

    def test_delete_quest_removes_linked_dialogs(self) -> None:
        """Удаление квеста убирает его диалоги и сбрасывает активную вкладку."""
        removed = self.state.delete_quest("quest_1")
        self.assertEqual(removed, ["dlg_1"])
        self.assertEqual(self.state.project.quests, {})
        self.assertEqual(self.state.project.dialogs, {})
        self.assertIsNone(self.state.active_quest)
        self.assertEqual(self.state.active_tab, "Карта всего сюжета")
        self.assertNotIn("quest_1", self.state.live_python_code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
