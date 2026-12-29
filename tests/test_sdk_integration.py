"""Интеграционный тест полного примера ``build_full_integration_test.py``."""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402


def _load_example():
    """Загружает модуль интеграционного примера.

    Returns:
        module: Загруженный Python-модуль примера.
    """
    path = PROJECT_ROOT / "examples" / "build_full_integration_test.py"
    spec = importlib.util.spec_from_file_location(
        "build_full_integration_test", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _hashes(root: Path) -> dict[str, str]:
    """Считает SHA-256 всех файлов дерева.

    Args:
        root (Path): Корень дерева.

    Returns:
        dict[str, str]: Карта относительный путь -> SHA-256.
    """
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class SdkFullIntegrationTests(unittest.TestCase):
    """Собирает пример дважды и проверяет все новые фичи в выводе."""

    @classmethod
    def setUpClass(cls) -> None:
        logging.disable(logging.CRITICAL)
        cls.module = _load_example()
        vanilla = PROJECT_ROOT / "_unpacked"
        cls.vanilla = vanilla if vanilla.is_dir() else None
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.first_root = base / "first" / cls.module.PROJECT_SLUG / "gamedata"
        cls.second_root = base / "second" / cls.module.PROJECT_SLUG / "gamedata"
        for output in (base / "first", base / "second"):
            builder = ModBuilder(
                output_dir=output,
                vanilla_root=cls.vanilla,
            )
            try:
                cls.built = builder.build_project(
                    cls.module.create_project(), validate=True
                )
            finally:
                builder.close()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()
        logging.disable(logging.NOTSET)

    def _script(self) -> str:
        return (
            self.first_root
            / "scripts"
            / f"{self.module.PROJECT_SLUG}_quests.script"
        ).read_text(encoding="windows-1251")

    def test_build_succeeds_and_is_idempotent(self) -> None:
        self.assertTrue(self.built)
        self.assertTrue(self.first_root.is_dir())
        self.assertEqual(
            _hashes(self.first_root), _hashes(self.second_root)
        )

    def test_nonlinear_quest_and_early_turnin(self) -> None:
        script = self._script()
        self.assertIn("complete_stage = 1", script)
        self.assertIn("turnin_dialog = true", script)
        self.assertIn("last_stage = 2", script)
        self.assertIn(
            "if quest.return_stage >= 0 and not quest.turnin_dialog",
            script,
        )
        self.assertIn(
            "local complete_stage = quest.complete_stage or -1", script
        )

    def test_multiple_story_spawns_and_set_target(self) -> None:
        script = self._script()
        self.assertIn(
            "story_objects.register(squad.id, story_id)", script
        )
        self.assertIn('story_id = "fit_init_a_story"', script)
        self.assertIn('story_id = "fit_main_b_story"', script)
        self.assertIn('.. "_" .. tostring(action_index)', script)
        self.assertIn(
            'vset(quest.key_prefix .. "_init_spawn_" .. tostring(i), 0)',
            script,
        )
        self.assertIn(
            "set_squad_target(spec.squad, spec.smart)", script
        )
        self.assertIn("squad.scripted_target = smart_name", script)

    def test_dialog_rewards_and_actor_item_fix(self) -> None:
        script = self._script()
        self.assertIn("dialogs.relocate_money_to_actor", script)
        self.assertIn("dialogs.relocate_item_section_to_actor", script)
        self.assertIn(
            "give_money_dialog(spec.amount, actor or db.actor, npc)", script
        )
        self.assertIn(
            "give_item_dialog(spec.item, spec.count, actor or db.actor, npc)",
            script,
        )
        self.assertIn(
            "local obj = db.actor or actor", script
        )
        self.assertIn("take_item(spec.item, spec.count, db.actor)", script)

    def test_default_talk_and_npc_profile(self) -> None:
        dialogs_xml = (
            self.first_root
            / "configs"
            / "gameplay"
            / f"dialogs_{self.module.PROJECT_SLUG}.xml"
        ).read_text(encoding="windows-1251")
        self.assertIn(
            f'id="{self.module.NPC_ID}_default_talk"', dialogs_xml
        )
        character_xml = (
            self.first_root
            / "configs"
            / "gameplay"
            / f"character_desc_{self.module.PROJECT_SLUG}.xml"
        ).read_text(encoding="windows-1251")
        self.assertIn(
            f"<actor_dialog>{self.module.NPC_ID}_default_talk</actor_dialog>",
            character_xml,
        )
        self.assertIn(
            f"<actor_dialog>{self.module.TAKE_DIALOG_ID}</actor_dialog>",
            character_xml,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
