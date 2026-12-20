"""Regression tests for the restored Stable Core and frozen features.

The golden gamedata is the working build from ``test_aqm_sdk``.  The new
reference script ``examples/build_stable_reference.py`` is built into a
temporary directory and compared with that golden structure.  Frozen features
(``CustomNpc.spawn_point`` and ``spawn_custom_npc_squads_safe()``) must remain
in code but must not affect generated ``gamedata``.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from aqm.compiler.ltx_gen import LtxGenerator  # noqa: E402
from aqm.compiler.lua_gen import LuaGenerator  # noqa: E402
from aqm.compiler.npc_gen import (  # noqa: E402
    DEFAULT_START_DIALOG,
    build_character_desc_xml,
    build_spawn_sections_ltx,
)
from aqm.core.models import (  # noqa: E402
    CustomNpc,
    Dialog,
    DontHasInfo,
    GiveMoney,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    Stage,
)

GOLDEN_CANDIDATES = (
    PROJECT_ROOT.parent
    / "test_aqm_sdk"
    / "output"
    / "aqm_demo_the_courier"
    / "gamedata",
    PROJECT_ROOT.parent / "test_aqm_sdk" / "gamedata",
)


def _load_reference_module():
    path = PROJECT_ROOT / "examples" / "build_stable_reference.py"
    spec = importlib.util.spec_from_file_location("build_stable_reference", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _relative_files(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
    }


def _normalize_names(files: set[str], slug: str) -> set[str]:
    return {item.replace(slug, "<SLUG>") for item in files}


def _xml_root(path: Path) -> ElementTree.Element:
    return ElementTree.fromstring(path.read_bytes())


def _ltx_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("[") and line.endswith("]") or (
            line.startswith("[") and "]:" in line
        ):
            current = line
            sections[current] = []
        elif current is not None and line:
            sections[current].append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}


class StableCoreModelTests(unittest.TestCase):
    """Stable Core defaults and frozen model-only fields."""

    def test_default_start_dialog_is_hello_dialog(self) -> None:
        self.assertEqual(DEFAULT_START_DIALOG, "hello_dialog")
        self.assertNotEqual(DEFAULT_START_DIALOG, "dm_hello_dialog")

    def test_start_dialog_inheritance_order(self) -> None:
        base_npc = dict(
            id="mymod_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            story_id="mymod_npc",
        )
        # 1) model override wins over template and default
        model_npc = CustomNpc(start_dialog="my_custom_start", **base_npc)
        project = ModProject(name="dialog", npcs={model_npc.id: model_npc})
        xml = build_character_desc_xml(
            project,
            {model_npc.id: {"visual": "actors\\stalker_black_stalker",
                            "start_dialog": "hello_dialog"}},
        ).decode("windows-1251")
        self.assertIn("<start_dialog>my_custom_start</start_dialog>", xml)

        # 2) template start_dialog wins over default
        template_npc = CustomNpc(**base_npc)
        project2 = ModProject(name="dialog2", npcs={template_npc.id: template_npc})
        xml2 = build_character_desc_xml(
            project2,
            {template_npc.id: {"visual": "actors\\stalker_black_stalker",
                               "start_dialog": "meet_my_template"}},
        ).decode("windows-1251")
        self.assertIn("<start_dialog>meet_my_template</start_dialog>", xml2)

        # 3) default is hello_dialog
        default_npc = CustomNpc(**base_npc)
        project3 = ModProject(name="dialog3", npcs={default_npc.id: default_npc})
        xml3 = build_character_desc_xml(
            project3,
            {default_npc.id: {"visual": "actors\\stalker_black_stalker"}},
        ).decode("windows-1251")
        self.assertIn("<start_dialog>hello_dialog</start_dialog>", xml3)
        self.assertNotIn("dm_hello_dialog", xml3)

    def test_custom_npc_spawn_point_is_serialized_but_not_generated(self) -> None:
        npc = CustomNpc(
            id="mymod_frozen_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart="esc_smart_terrain_2_12",
            spawn_point="mymod_frozen_spawn_point",
            story_id="mymod_frozen_npc",
        )
        restored = CustomNpc.model_validate_json(npc.model_dump_json())
        self.assertEqual(restored.spawn_point, "mymod_frozen_spawn_point")
        self.assertEqual(npc.spawn_point, "mymod_frozen_spawn_point")

        solo = ModBuilder._build_custom_npc_solo_squads({npc.id: npc})
        ltx = LtxGenerator().generate_squads_ltx(solo)
        self.assertNotIn("spawn_point", ltx)
        self.assertIn(f"target_smart = esc_smart_terrain_2_12", ltx)

        project = ModProject(name="frozen", mod_slug="mymod", npcs={npc.id: npc})
        self.assertNotIn("spawn_point", build_spawn_sections_ltx(project))
        xml = build_character_desc_xml(
            project,
            {npc.id: {"visual": "actors\\stalker_black_stalker"}},
        ).decode("windows-1251")
        self.assertNotIn("spawn_point", xml)


class FrozenLuaTests(unittest.TestCase):
    """``spawn_custom_npc_squads_safe`` exists but is not wired to callbacks."""

    def _project(self) -> ModProject:
        npc = CustomNpc(
            id="mymod_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart="esc_smart_terrain_2_12",
            spawn_point="mymod_ignored_spawn",
            story_id="mymod_npc",
        )
        quest = Quest(
            id="mymod_quest",
            npc_id="mymod_npc",
            giver_npc_id="mymod_npc",
            npc_location="escape",
            stages={0: Stage(id=0, target_alias="mymod_npc")},
        )
        dialog = Dialog(
            id="mymod_take",
            npc_id="mymod_npc",
            npc_location="escape",
            task_id="mymod_quest",
            role="take",
            preconditions=[DontHasInfo(info="mymod_taken")],
            phrases={
                0: Phrase(id=0, text_en="Hi", next_phrases=[1]),
                1: Phrase(id=1, text_en="Hello"),
            },
        )
        return ModProject(
            name="frozen_lua",
            mod_slug="mymod",
            npcs={npc.id: npc},
            quests={quest.id: quest},
            dialogs={dialog.id: dialog},
        )

    def test_safe_spawn_defined_but_not_called_and_release_registration(self) -> None:
        lua = LuaGenerator().generate_quests_script(
            self._project(), script_name="frozen_quests", mod_prefix="mymod"
        )
        self.assertIn("local function spawn_custom_npc_squads()", lua)
        self.assertIn("local function spawn_custom_npc_squads_safe()", lua)
        self.assertNotIn("spawn_point", lua)

        # Release registration: register() is not wrapped in pcall.
        self.assertIn("local function register()", lua)
        self.assertIn("function on_game_start()", lua)
        self.assertIn("register()", lua)
        self.assertNotIn("pcall(register", lua)
        self.assertNotIn("pcall(function() register", lua)

        on_game_start = lua.split("function on_game_start()", 1)[1]
        on_game_start = on_game_start.split("end", 1)[0]
        self.assertNotIn("spawn_custom_npc_squads", on_game_start)

        first_update = lua.split(
            'RegisterScriptCallback("actor_on_first_update"', 1
        )[1]
        self.assertIn("register()", first_update)
        self.assertIn("spawn_custom_npc_squads()", first_update)
        self.assertNotIn("spawn_custom_npc_squads_safe", first_update)

        callbacks = lua.split('RegisterScriptCallback("on_game_load"', 1)[1]
        self.assertIn("function(binder) register() end", callbacks)
        self.assertNotIn("spawn_custom_npc_squads_safe", callbacks)

    def test_stable_reference_project_avoids_frozen_constructs(self) -> None:
        module = _load_reference_module()
        project = module.create_project()
        for npc in project.npcs.values():
            self.assertIsNone(npc.spawn_point)
        for dialog in project.dialogs.values():
            for condition in dialog.preconditions:
                self.assertIsInstance(condition, (HasInfo, DontHasInfo))
            for phrase in dialog.phrases.values():
                for action in phrase.actions:
                    self.assertNotIsInstance(action, GiveMoney)


@unittest.skipUnless(
    any(path.is_dir() for path in GOLDEN_CANDIDATES),
    "golden gamedata from test_aqm_sdk is not available",
)
class GoldenStructureComparisonTests(unittest.TestCase):
    """Build the new stable reference in a temp dir and compare with golden."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.golden = next(path for path in GOLDEN_CANDIDATES if path.is_dir())
        module = _load_reference_module()
        cls.tmp = tempfile.TemporaryDirectory()
        builder = ModBuilder(
            output_dir=Path(cls.tmp.name) / "output",
            vanilla_root=PROJECT_ROOT / "_unpacked",
        )
        try:
            cls.built_ok = builder.build_project(module.create_project(), validate=True)
        finally:
            builder.close()
        cls.gamedata = Path(cls.tmp.name) / "output" / "stable_reference" / "gamedata"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_build_ok_and_file_structure_matches_golden(self) -> None:
        self.assertTrue(self.built_ok)
        self.assertTrue(self.gamedata.is_dir())
        ours = _relative_files(self.gamedata)
        golden = _relative_files(self.golden)
        self.assertEqual(
            _normalize_names(ours, "stable_reference"),
            _normalize_names(golden, "aqm_demo_the_courier"),
        )
        self.assertIn("scripts/stable_reference_quests.script", ours)
        self.assertIn("configs/misc/task/tm_stable_reference.ltx", ours)
        self.assertIn("configs/gameplay/dialogs_stable_reference.xml", ours)

    def test_build_is_idempotent(self) -> None:
        """Repeated build of the reference produces byte-identical gamedata."""

        def snapshot(root: Path) -> dict[str, str]:
            return {
                path.relative_to(root).as_posix(): hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
                for path in sorted(root.rglob("*"))
                if path.is_file()
            }

        module = _load_reference_module()
        with tempfile.TemporaryDirectory() as tmp:
            builder = ModBuilder(
                output_dir=Path(tmp) / "output",
                vanilla_root=PROJECT_ROOT / "_unpacked",
            )
            try:
                ok = builder.build_project(
                    module.create_project(), validate=True
                )
            finally:
                builder.close()
            second = Path(tmp) / "output" / "stable_reference" / "gamedata"
            self.assertTrue(ok)
            self.assertEqual(snapshot(self.gamedata), snapshot(second))

    def test_key_files_are_semantically_equivalent(self) -> None:
        # 1. tm_*.ltx: same quest sections and functors.
        ours_tm = _ltx_sections(
            (self.gamedata / "configs/misc/task/tm_stable_reference.ltx").read_text(
                encoding="cp1251"
            )
        )
        golden_tm = _ltx_sections(
            (self.golden / "configs/misc/task/tm_aqm_demo_the_courier.ltx").read_text(
                encoding="cp1251"
            )
        )
        self.assertEqual(set(ours_tm), set(golden_tm))
        for section in golden_tm:
            self.assertEqual(ours_tm[section], golden_tm[section])

        # 2. dialogs_*.xml: golden quest dialogs are present with same IDs/next.
        ours_dialogs = _xml_root(
            self.gamedata / "configs/gameplay/dialogs_stable_reference.xml"
        )
        golden_dialogs = _xml_root(
            self.golden / "configs/gameplay/dialogs_aqm_demo_the_courier.xml"
        )
        ours_dialog_map = {
            node.get("id"): node for node in ours_dialogs.findall("dialog")
        }
        golden_dialog_map = {
            node.get("id"): node for node in golden_dialogs.findall("dialog")
        }
        for dialog_id in (
            "aqmdemo_ch1_take",
            "aqmdemo_ch1_courier_talk",
            "aqmdemo_ch1_turnin",
            "aqmdemo_ch2_take",
            "aqmdemo_ch2_turnin",
        ):
            self.assertIn(dialog_id, ours_dialog_map)
            self.assertIn(dialog_id, golden_dialog_map)
            ours_phrases = [
                phrase.get("id")
                for phrase in ours_dialog_map[dialog_id].findall(
                    "phrase_list/phrase"
                )
            ]
            golden_phrases = [
                phrase.get("id")
                for phrase in golden_dialog_map[dialog_id].findall(
                    "phrase_list/phrase"
                )
            ]
            self.assertEqual(ours_phrases, golden_phrases)

        # 3. squad_descr_*.ltx: same Story squad sections and no spawn_point.
        ours_squads_text = (
            self.gamedata
            / "configs/misc/squad_descr/squad_descr_stable_reference.ltx"
        ).read_text(encoding="cp1251")
        golden_squads_text = (
            self.golden
            / "configs/misc/squad_descr/squad_descr_aqm_demo_the_courier.ltx"
        ).read_text(encoding="cp1251")
        self.assertEqual(
            _ltx_sections(ours_squads_text),
            _ltx_sections(golden_squads_text),
        )
        self.assertNotIn("spawn_point", ours_squads_text)

        # 4. character_desc_*.xml: same NPC profiles and hello_dialog default.
        ours_desc = _xml_root(
            self.gamedata / "configs/gameplay/character_desc_stable_reference.xml"
        )
        golden_desc = _xml_root(
            self.golden / "configs/gameplay/character_desc_aqm_demo_the_courier.xml"
        )
        self.assertEqual(
            [node.get("id") for node in ours_desc.findall("specific_character")],
            [node.get("id") for node in golden_desc.findall("specific_character")],
        )
        for node in ours_desc.findall("specific_character"):
            self.assertEqual(node.findtext("start_dialog"), "hello_dialog")

        # 5. Lua script: release spawn helper and registration wrapper.
        script = (
            self.gamedata / "scripts/stable_reference_quests.script"
        ).read_text(encoding="cp1251")
        self.assertIn("spawn_custom_npc_squads()", script)
        self.assertIn("spawn_custom_npc_squads_safe()", script)
        self.assertIn('RegisterScriptCallback("on_game_load"', script)
        self.assertIn('RegisterScriptCallback("actor_on_first_update"', script)
        self.assertNotIn("pcall(register", script)
        first_update = script.split(
            'RegisterScriptCallback("actor_on_first_update"', 1
        )[1]
        self.assertIn("spawn_custom_npc_squads()", first_update)
        self.assertNotIn("spawn_custom_npc_squads_safe", first_update)


if __name__ == "__main__":
    unittest.main(verbosity=2)
