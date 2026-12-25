"""SDK-тесты CustomNpc: spawn_point, start_dialog, default_talk, snd_config.

Проверяются перенесённые из студии возможности без тяжёлого UI-слоя.
"""

from __future__ import annotations

import contextlib
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from aqm.compiler.ltx_gen import LtxGenerator  # noqa: E402
from aqm.compiler.npc_gen import (  # noqa: E402
    DEFAULT_START_DIALOG,
    build_character_desc_xml,
    build_default_talk_dialog,
    build_spawn_sections_ltx,
    default_talk_dialog_id,
    default_talk_dialog_ids,
    ensure_default_talk_dialogs,
    resolve_npc_template,
)
from aqm.core.models import (  # noqa: E402
    CustomNpc,
    Dialog,
    DontHasInfo,
    GiveInfo,
    ModProject,
    Phrase,
)
from aqm.db.repository import GameDatabase  # noqa: E402
from aqm.paths import get_default_db_path  # noqa: E402


class SdkCustomNpcModelTests(unittest.TestCase):
    """Модель и генераторы CustomNpc."""

    def test_spawn_point_serialized_but_not_generated(self) -> None:
        npc = CustomNpc(
            id="sdk_marker_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart="esc_smart_terrain_2_12",
            spawn_point="sdk_spawn_point_marker",
            story_id="sdk_marker_npc",
        )
        restored = CustomNpc.model_validate_json(npc.model_dump_json())
        self.assertEqual(restored.spawn_point, "sdk_spawn_point_marker")

        solo = ModBuilder._build_custom_npc_solo_squads({npc.id: npc})
        ltx = LtxGenerator().generate_squads_ltx(solo)
        self.assertNotIn("spawn_point", ltx)
        project = ModProject(
            name="SDK spawn point",
            mod_slug="sdk_spawn_point",
            npcs={npc.id: npc},
        )
        self.assertNotIn("spawn_point", build_spawn_sections_ltx(project))
        xml = build_character_desc_xml(
            project,
            {npc.id: {"visual": "actors\\stalker_black_stalker"}},
        ).decode("windows-1251")
        self.assertNotIn("spawn_point", xml)

    def test_default_start_dialog_is_hello_dialog(self) -> None:
        self.assertEqual(DEFAULT_START_DIALOG, "hello_dialog")

    def test_start_dialog_inheritance_order(self) -> None:
        base = dict(
            id="sdk_dialog_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            story_id="sdk_dialog_npc",
        )
        model_npc = CustomNpc(start_dialog="sdk_model_start", **base)
        project = ModProject(
            name="SDK model start",
            mod_slug="sdk_model_start",
            npcs={model_npc.id: model_npc},
        )
        xml = build_character_desc_xml(
            project,
            {
                model_npc.id: {
                    "visual": "actors\\stalker_black_stalker",
                    "start_dialog": "hello_dialog",
                }
            },
        ).decode("windows-1251")
        self.assertIn(
            "<start_dialog>sdk_model_start</start_dialog>", xml
        )

        template_npc = CustomNpc(**base)
        project2 = ModProject(
            name="SDK template start",
            mod_slug="sdk_template_start",
            npcs={template_npc.id: template_npc},
        )
        xml2 = build_character_desc_xml(
            project2,
            {
                template_npc.id: {
                    "visual": "actors\\stalker_black_stalker",
                    "start_dialog": "meet_template_start",
                }
            },
        ).decode("windows-1251")
        self.assertIn(
            "<start_dialog>meet_template_start</start_dialog>", xml2
        )

        default_npc = CustomNpc(**base)
        project3 = ModProject(
            name="SDK default start",
            mod_slug="sdk_default_start",
            npcs={default_npc.id: default_npc},
        )
        xml3 = build_character_desc_xml(
            project3,
            {default_npc.id: {"visual": "actors\\stalker_black_stalker"}},
        ).decode("windows-1251")
        self.assertIn("<start_dialog>hello_dialog</start_dialog>", xml3)

    def test_template_inherits_snd_config_crouch_type_and_common_dialog(
        self,
    ) -> None:
        npc = CustomNpc(
            id="sdk_inherit_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            story_id="sdk_inherit_npc",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gameplay = root / "configs" / "gameplay"
            gameplay.mkdir(parents=True)
            (gameplay / "character_desc_escape.xml").write_text(
                '<?xml version="1.0"?>\n'
                '<game>\n'
                '  <specific_character id="esc_2_12_stalker_wolf">\n'
                "    <visual>actors\\stalker_black_stalker</visual>\n"
                "    <start_dialog>dm_hello_dialog</start_dialog>\n"
                "    <snd_config>scripts\\stalker_snd</snd_config>\n"
                "    <crouch_type>2</crouch_type>\n"
                "  </specific_character>\n"
                "</game>\n",
                encoding="windows-1251",
            )
            with GameDatabase(get_default_db_path()) as db:
                resolved = resolve_npc_template(npc, db, root)
        self.assertEqual(resolved["start_dialog"], "dm_hello_dialog")
        self.assertEqual(resolved["snd_config"], "scripts\\stalker_snd")
        self.assertEqual(resolved["crouch_type"], 2)

        project = ModProject(
            name="SDK inherit",
            mod_slug="sdk_inherit",
            npcs={npc.id: npc},
        )
        xml = build_character_desc_xml(project, {npc.id: resolved})
        text = xml.decode("windows-1251")
        self.assertIn("<start_dialog>dm_hello_dialog</start_dialog>", text)
        self.assertIn(
            "<snd_config>scripts\\stalker_snd</snd_config>", text
        )
        self.assertIn("<crouch_type>2</crouch_type>", text)

    def test_template_quest_start_dialog_is_not_inherited(self) -> None:
        npc = CustomNpc(
            id="sdk_filter_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            story_id="sdk_filter_npc",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gameplay = root / "configs" / "gameplay"
            gameplay.mkdir(parents=True)
            (gameplay / "character_desc_escape.xml").write_text(
                '<game><specific_character id="esc_2_12_stalker_wolf">'
                "<visual>actors\\stalker_black_stalker</visual>"
                "<start_dialog>quest_secret_start</start_dialog>"
                "</specific_character></game>",
                encoding="windows-1251",
            )
            with GameDatabase(get_default_db_path()) as db:
                resolved = resolve_npc_template(npc, db, root)
        self.assertIsNone(resolved["start_dialog"])
        project = ModProject(
            name="SDK filter",
            mod_slug="sdk_filter",
            npcs={npc.id: npc},
        )
        xml = build_character_desc_xml(project, {npc.id: resolved})
        text = xml.decode("windows-1251")
        self.assertIn("<start_dialog>hello_dialog</start_dialog>", text)
        self.assertNotIn("quest_secret_start", text)

    def test_foundation_parse_error_fallback_to_db_is_preserved(self) -> None:
        """Сломанный XML шаблона откатывается на строку БД (foundation-fix)."""

        npc = CustomNpc(
            id="sdk_fallback_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            story_id="sdk_fallback_npc",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gameplay = root / "configs" / "gameplay"
            gameplay.mkdir(parents=True)
            (gameplay / "character_desc_escape.xml").write_text(
                "<game><specific_character id=\"esc_2_12_stalker_wolf\">",
                encoding="windows-1251",
            )
            with GameDatabase(get_default_db_path()) as db:
                resolved = resolve_npc_template(npc, db, root)
        self.assertEqual(resolved["template_npc_id"], "esc_2_12_stalker_wolf")
        self.assertTrue(resolved["visual"])

    def test_default_talk_dialog_is_generated_and_bound(self) -> None:
        npc = CustomNpc(
            id="sdk_talk_npc",
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart="esc_smart_terrain_2_12",
            story_id="sdk_talk_npc",
        )
        dialog = build_default_talk_dialog(npc)
        self.assertEqual(dialog.id, default_talk_dialog_id(npc))
        self.assertEqual(sorted(dialog.phrases), [0, 1])
        self.assertEqual(dialog.phrases[0].next_phrases, [1])

        project = ModProject(
            name="SDK default talk",
            mod_slug="sdk_default_talk",
            npcs={npc.id: npc},
        )
        self.assertEqual(
            default_talk_dialog_ids(project), {"sdk_talk_npc_default_talk"}
        )
        added = ensure_default_talk_dialogs(project)
        self.assertEqual(added, ["sdk_talk_npc_default_talk"])
        self.assertEqual(ensure_default_talk_dialogs(project), [])
        xml = build_character_desc_xml(
            project,
            {npc.id: {"visual": "actors\\stalker_black_stalker"}},
        ).decode("windows-1251")
        self.assertIn(
            "<actor_dialog>sdk_talk_npc_default_talk</actor_dialog>", xml
        )

    def test_builder_registers_default_talk_without_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "aqm.json").write_text(
                '{"output_dir": "output", "db_path": null, '
                '"vanilla_dir": null}',
                encoding="utf-8",
            )
            npc = CustomNpc(
                id="sdk_build_talk_npc",
                template_npc_id="esc_2_12_stalker_wolf",
                faction="stalker",
                name_ru="Тестовый NPC",
                name_en="Test NPC",
                story_id="sdk_build_talk_npc",
                start_dialog="sdk_build_talk_greeting",
            )
            project = ModProject(
                name="SDK Build Talk",
                mod_slug="sdk_build_talk",
                npcs={npc.id: npc},
                dialogs={
                    "sdk_build_talk_greeting": Dialog(
                        id="sdk_build_talk_greeting",
                        npc_location="escape",
                        role="branch",
                        preconditions=[
                            DontHasInfo(info="sdk_build_talk_greeted")
                        ],
                        phrases={
                            0: Phrase(
                                id=0,
                                text_ru="Здравствуй.",
                                next_phrases=[1],
                            ),
                            1: Phrase(
                                id=1,
                                text_ru="Привет.",
                                next_phrases=[2],
                                actions=[
                                    GiveInfo(info="sdk_build_talk_greeted")
                                ],
                            ),
                            2: Phrase(id=2, text_ru="Слушаю."),
                        },
                    )
                },
            )
            with contextlib.chdir(root):
                builder = ModBuilder()
                try:
                    self.assertTrue(builder.build_project(project))
                finally:
                    builder.close()
            self.assertIn("sdk_build_talk_npc_default_talk", project.dialogs)
            dialogs_xml = (
                root
                / "output"
                / "sdk_build_talk"
                / "gamedata"
                / "configs"
                / "gameplay"
                / "dialogs_sdk_build_talk.xml"
            ).read_text(encoding="windows-1251")
            self.assertIn(
                'id="sdk_build_talk_npc_default_talk"', dialogs_xml
            )
            script = (
                root
                / "output"
                / "sdk_build_talk"
                / "gamedata"
                / "scripts"
                / "sdk_build_talk_quests.script"
            ).read_text(encoding="windows-1251")
            self.assertIn("sdk_build_talk_npc_default_talk", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
