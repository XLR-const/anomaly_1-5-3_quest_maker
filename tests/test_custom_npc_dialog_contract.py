"""Юнит-тесты контракта start_dialog и сгенерированных артефактов.

Покрываются:
* ``ARTIFACT-CUSTOM-001`` — ``<start_dialog>`` в XML не совпадает с моделью;
* ``ARTIFACT-CUSTOM-002`` — ``start_dialog`` отсутствует/равен ``hello_dialog``;
* ``ARTIFACT-CUSTOM-003`` — условный ``start_dialog`` или ``role="take"``;
* ``ARTIFACT-VANILLA-001/002`` — изменённый ``start_dialog`` ванильного NPC;
* позитивные сборки эталонов из ``examples/test_sdk_v3.py`` и
  ``examples/build_golden_test.py`` / ``examples/build_story_relay.py``;
* жизненный цикл ``failed_gamedata_<timestamp>``.

Сборка выполняется ТОЛЬКО в ``output/`` (без ``TemporaryDirectory``).
"""

from __future__ import annotations

import inspect
import re
import shutil
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from aqm.core.models import (  # noqa: E402
    CustomNpc,
    Dialog,
    DontHasInfo,
    GiveInfo,
    HasInfo,
    ModProject,
    Phrase,
)
from aqm.validation import Severity  # noqa: E402
from aqm.validation.xray_linter import (  # noqa: E402
    GeneratedArtifactValidator,
)
from examples import build_golden_test, build_story_relay  # noqa: E402
from examples import test_sdk_v3  # noqa: E402

OUTPUT_DIR = PROJECT_ROOT / "output"
VANILLA_ROOT = PROJECT_ROOT / "_unpacked"
CUSTOM_DOC = "docs/API_v3.md §4.5 CustomNpc Dialog Contract"
VANILLA_DOC = "docs/API_v3.md §4.5 Vanilla NPC Inheritance"
VANILLA_FIX = "examples/build_golden_test.py (строка 66)"
TEST_FILE_SUFFIX = "tests/test_custom_npc_dialog_contract.py"

#: Эталонные ID ванильных NPC из примеров.
VANILLA_ZHUROV = build_golden_test.NPC_ID
VANILLA_BARMEN = build_story_relay.NPC_ID


def _remove_project(slug: str) -> None:
    """Удаляет только каталог конкретного тестового проекта в output/."""
    shutil.rmtree(OUTPUT_DIR / slug, ignore_errors=True)


def _make_project(
    slug: str,
    npc: CustomNpc | None = None,
    dialogs: list[Dialog] | None = None,
) -> ModProject:
    """Создаёт минимальный проект с заданным slug."""
    return ModProject(
        name=slug.replace("_", " ").title(),
        mod_slug=slug,
        npcs={npc.id: npc} if npc is not None else {},
        dialogs={dialog.id: dialog for dialog in (dialogs or [])},
    )


def _make_builder() -> ModBuilder:
    """Создаёт сборщик, направленный строго в output/."""
    vanilla = VANILLA_ROOT if VANILLA_ROOT.is_dir() else None
    return ModBuilder(output_dir=OUTPUT_DIR, vanilla_root=vanilla)


def _build(project: ModProject) -> bool:
    """Собирает проект в output/ и возвращает результат build_project."""
    builder = _make_builder()
    try:
        return builder.build_project(project, validate=True)
    finally:
        builder.close()


def _greeting_dialog(
    dialog_id: str,
    *,
    npc_id: str | None = None,
    role: str = "branch",
    preconditions: list | None = None,
    phrases: dict[int, Phrase] | None = None,
) -> Dialog:
    """Создаёт эталонный трёхрепличный start_dialog или тестовую вариацию."""
    default_phrases = {
        0: Phrase(
            id=0,
            text_ru="Здравствуй. Что-то нужно?",
            text_en="Hello. Need something?",
            next_phrases=[1],
        ),
        1: Phrase(
            id=1,
            text_ru="Привет.",
            text_en="Hi.",
            next_phrases=[2],
            actions=[GiveInfo(info=f"{dialog_id}_greeted")],
        ),
        2: Phrase(
            id=2,
            text_ru="Слушаю.",
            text_en="Listening.",
        ),
    }
    return Dialog(
        id=dialog_id,
        npc_id=npc_id,
        npc_location="escape",
        role=role,
        preconditions=list(
            preconditions
            if preconditions is not None
            else [DontHasInfo(info=f"{dialog_id}_greeted")]
        ),
        phrases=phrases or default_phrases,
    )


def _tamper_start_dialog(
    character_desc: Path, npc_id: str, new_start: str | None
) -> None:
    """Меняет или удаляет ``<start_dialog>`` в сгенерированном профиле."""
    text = character_desc.read_bytes().decode("windows-1251")
    pattern = re.compile(
        r"(<specific_character\b[^>]*\bid=\""
        + re.escape(npc_id)
        + r"\"[^>]*>)(.*?)(</specific_character>)",
        re.S,
    )
    match = pattern.search(text)
    if match is None:
        raise AssertionError(f"Не найден профиль {npc_id} в {character_desc}")
    block = match.group(2)
    if re.search(r"<start_dialog>.*?</start_dialog>", block, re.S):
        if new_start is None:
            updated_block = re.sub(
                r"\s*<start_dialog>.*?</start_dialog>", "", block, flags=re.S
            )
        else:
            updated_block = re.sub(
                r"<start_dialog>.*?</start_dialog>",
                f"<start_dialog>{new_start}</start_dialog>",
                block,
                flags=re.S,
            )
    elif new_start is not None:
        updated_block = (
            block
            + f"\t\t<start_dialog>{new_start}</start_dialog>\n\t"
        )
    else:
        updated_block = block
    new_text = (
        text[: match.start(2)]
        + updated_block
        + text[match.end(2) :]
    )
    character_desc.write_bytes(new_text.encode("windows-1251"))


def _custom_character_desc(project: ModProject) -> Path:
    """Возвращает путь character_desc_<slug>.xml собранного проекта."""
    return (
        OUTPUT_DIR
        / str(project.mod_slug)
        / "gamedata"
        / "configs"
        / "gameplay"
        / f"character_desc_{project.mod_slug}.xml"
    )


class TestCustomNpcDialogContractArtifacts(unittest.TestCase):
    """Контракт ARTIFACT-CUSTOM-* / ARTIFACT-VANILLA-* и failed_gamedata."""

    def tearDown(self) -> None:
        """Не оставляет мусор в output/ от конкретных тестовых slug."""
        for slug in (
            "contract_missing_start",
            "contract_conditional_start",
            "contract_take_start",
            "contract_mismatch_start",
            "contract_vanilla_bad",
            "contract_vanilla_ok",
            "contract_failed_lifecycle",
        ):
            _remove_project(slug)

    def _assert_custom_issue_contract(
        self,
        issue,
        *,
        expected_code: str,
        expected_line: int,
    ) -> None:
        """Проверяет обязательные поля замечания CustomNpc."""
        self.assertEqual(issue.code, expected_code)
        self.assertEqual(issue.severity, Severity.ERROR)
        self.assertTrue(
            issue.file_path.replace("\\", "/").endswith(TEST_FILE_SUFFIX),
            issue.file_path,
        )
        self.assertEqual(issue.line_number, expected_line)
        self.assertEqual(issue.doc_reference, CUSTOM_DOC)
        self.assertIn("start_dialog", issue.fix_example)
        self.assertIn("fanat_initial_greeting", issue.fix_example)
        self.assertIn("story_mod_for_guide_custom_fanat_liaison", issue.fix_example)
        self.assertIn("CustomNpc(", issue.fix_example)

    def test_custom_npc_without_start_dialog_is_artifact_custom_002_error(
        self,
    ) -> None:
        """CustomNpc без start_dialog даёт ARTIFACT-CUSTOM-002 ERROR."""
        slug = "contract_missing_start"
        _remove_project(slug)
        expected_line = inspect.currentframe().f_lineno + 1
        npc = CustomNpc(id=f"{slug}_npc", faction="stalker", template_npc_id="esc_2_12_stalker_fanat", name_ru="Без старта", name_en="No Start")
        project = _make_project(slug, npc=npc)

        self.assertFalse(_build(project))

        project_dir = OUTPUT_DIR / slug
        failed_dirs = sorted(project_dir.glob("failed_gamedata_*"))
        self.assertEqual(len(failed_dirs), 1)
        self.assertFalse((project_dir / "gamedata").exists())
        self.assertTrue(
            list(
                (failed_dirs[0] / "configs" / "gameplay").glob(
                    f"character_desc_{slug}.xml"
                )
            )
        )

        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(project_dir, project)
        matching = [i for i in issues if i.code == "ARTIFACT-CUSTOM-002"]
        self.assertEqual(len(matching), 1, [i.code for i in issues])
        self._assert_custom_issue_contract(
            matching[0],
            expected_code="ARTIFACT-CUSTOM-002",
            expected_line=expected_line,
        )
        xml_text = next(
            (failed_dirs[0] / "configs" / "gameplay").glob(
                f"character_desc_{slug}.xml"
            )
        ).read_bytes().decode("windows-1251")
        self.assertIn("<start_dialog>hello_dialog</start_dialog>", xml_text)

    def test_custom_npc_with_conditional_start_dialog_is_artifact_custom_003_error(
        self,
    ) -> None:
        """Условный start_dialog (сюжетные preconditions) → ARTIFACT-CUSTOM-003."""
        slug = "contract_conditional_start"
        _remove_project(slug)
        dialog_id = f"{slug}_greeting"
        expected_line = inspect.currentframe().f_lineno + 1
        npc = CustomNpc(id=f"{slug}_npc", faction="stalker", template_npc_id="esc_2_12_stalker_fanat", name_ru="Условный", name_en="Conditional", start_dialog=dialog_id)
        dialog = Dialog(
            id=dialog_id,
            npc_location="escape",
            role="branch",
            preconditions=[HasInfo(info=f"{slug}_ready")],
            phrases={
                0: Phrase(
                    id=0,
                    text_ru="Здравствуй. Что-то нужно?",
                    text_en="Hello.",
                    next_phrases=[1],
                ),
                1: Phrase(
                    id=1,
                    text_ru="Привет.",
                    text_en="Hi.",
                    next_phrases=[2],
                    actions=[
                        GiveInfo(info=f"{dialog_id}_greeted"),
                        GiveInfo(info=f"{slug}_ready"),
                    ],
                ),
                2: Phrase(
                    id=2,
                    text_ru="Слушаю.",
                    text_en="Listening.",
                ),
            },
        )
        project = _make_project(slug, npc=npc, dialogs=[dialog])

        self.assertFalse(_build(project))

        project_dir = OUTPUT_DIR / slug
        self.assertEqual(
            len(list(project_dir.glob("failed_gamedata_*"))), 1
        )
        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(project_dir, project)
        matching = [i for i in issues if i.code == "ARTIFACT-CUSTOM-003"]
        self.assertEqual(len(matching), 1, [i.code for i in issues])
        self.assertIn("preconditions", matching[0].message)
        self._assert_custom_issue_contract(
            matching[0],
            expected_code="ARTIFACT-CUSTOM-003",
            expected_line=expected_line,
        )

    def test_custom_npc_with_take_start_dialog_is_artifact_custom_003_error(
        self,
    ) -> None:
        """role='take' у start_dialog → ARTIFACT-CUSTOM-003 ERROR."""
        slug = "contract_take_start"
        _remove_project(slug)
        dialog_id = f"{slug}_greeting"
        expected_line = inspect.currentframe().f_lineno + 1
        npc = CustomNpc(id=f"{slug}_npc", faction="stalker", template_npc_id="esc_2_12_stalker_fanat", name_ru="Взятие", name_en="Take", start_dialog=dialog_id)
        dialog = _greeting_dialog(dialog_id, role="take")
        project = _make_project(slug, npc=npc, dialogs=[dialog])

        self.assertFalse(_build(project))

        project_dir = OUTPUT_DIR / slug
        self.assertEqual(
            len(list(project_dir.glob("failed_gamedata_*"))), 1
        )
        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(project_dir, project)
        matching = [i for i in issues if i.code == "ARTIFACT-CUSTOM-003"]
        self.assertEqual(len(matching), 1, [i.code for i in issues])
        self.assertIn("role='take'", matching[0].message)
        self._assert_custom_issue_contract(
            matching[0],
            expected_code="ARTIFACT-CUSTOM-003",
            expected_line=expected_line,
        )

    def test_custom_npc_mismatch_is_artifact_custom_001_error(self) -> None:
        """XML start_dialog != CustomNpc.start_dialog → ARTIFACT-CUSTOM-001."""
        slug = "contract_mismatch_start"
        _remove_project(slug)
        dialog_id = f"{slug}_greeting"
        expected_line = inspect.currentframe().f_lineno + 1
        npc = CustomNpc(id=f"{slug}_npc", faction="stalker", template_npc_id="esc_2_12_stalker_fanat", name_ru="Рассинхрон", name_en="Mismatch", start_dialog=dialog_id)
        dialog = _greeting_dialog(dialog_id)
        project = _make_project(slug, npc=npc, dialogs=[dialog])
        self.assertTrue(_build(project))

        character_desc = _custom_character_desc(project)
        _tamper_start_dialog(character_desc, npc.id, "other_dialog")
        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(OUTPUT_DIR / slug, project)
        matching = [i for i in issues if i.code == "ARTIFACT-CUSTOM-001"]
        self.assertEqual(len(matching), 1, [i.code for i in issues])
        self.assertIn(
            f"start_dialog 'other_dialog' не соответствует модели "
            f"CustomNpc '{npc.id}'",
            matching[0].message,
        )
        self._assert_custom_issue_contract(
            matching[0],
            expected_code="ARTIFACT-CUSTOM-001",
            expected_line=expected_line,
        )

    def test_vanilla_npc_modified_start_dialog_is_artifact_vanilla_error(
        self,
    ) -> None:
        """Изменённый start_dialog ванильного NPC → ARTIFACT-VANILLA-*."""
        slug = "contract_vanilla_bad"
        _remove_project(slug)
        expected_line = inspect.currentframe().f_lineno + 1
        dialog = Dialog(id=f"{slug}_talk", npc_id=VANILLA_ZHUROV, npc_location="escape", phrases={0: Phrase(id=0, text_ru="Здравствуйте.", text_en="Hello.")})
        project = _make_project(slug, dialogs=[dialog])
        self.assertTrue(_build(project))

        character_desc = (
            OUTPUT_DIR
            / slug
            / "gamedata"
            / "configs"
            / "gameplay"
            / "character_desc_escape.xml"
        )
        self.assertTrue(character_desc.is_file())
        _tamper_start_dialog(character_desc, VANILLA_ZHUROV, "tampered_start")

        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(OUTPUT_DIR / slug, project)
        matching = [
            i for i in issues if i.code.startswith("ARTIFACT-VANILLA-")
        ]
        self.assertEqual(len(matching), 1, [i.code for i in issues])
        issue = matching[0]
        self.assertIn(
            issue.code, {"ARTIFACT-VANILLA-001", "ARTIFACT-VANILLA-002"}
        )
        self.assertIn(issue.severity, (Severity.WARNING, Severity.ERROR))
        self.assertTrue(
            issue.file_path.replace("\\", "/").endswith(TEST_FILE_SUFFIX),
            issue.file_path,
        )
        self.assertEqual(issue.line_number, expected_line)
        self.assertEqual(issue.doc_reference, VANILLA_DOC)
        self.assertIn("examples/build_golden_test.py (строка 66)", issue.fix_example)

    def test_valid_custom_npc_from_reference_sdk_builds_and_validates_ok(
        self,
    ) -> None:
        """Эталон examples/test_sdk_v3.py собирается и проходит валидацию."""
        project = test_sdk_v3.create_project()
        npcs = test_sdk_v3.create_npcs()
        self.assertIn(test_sdk_v3.NPC_WOLF, npcs)
        self.assertIn(test_sdk_v3.NPC_FANAT, npcs)
        wolf_location = npcs[test_sdk_v3.NPC_WOLF]._definition_file
        fanat_location = npcs[test_sdk_v3.NPC_FANAT]._definition_file
        self.assertTrue(str(wolf_location).endswith("test_sdk_v3.py"))
        self.assertTrue(str(fanat_location).endswith("test_sdk_v3.py"))

        self.assertTrue(_build(project))
        project_dir = OUTPUT_DIR / test_sdk_v3.PROJECT_SLUG
        self.assertTrue((project_dir / "gamedata").is_dir())
        self.assertEqual(
            list(project_dir.glob("failed_gamedata_*")), []
        )
        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(project_dir, project)
        self.assertEqual(
            [i.code for i in issues if i.code.startswith("ARTIFACT-")],
            [],
        )

    def test_valid_vanilla_npcs_from_references_build_and_validate_ok(
        self,
    ) -> None:
        """Ванильные NPC из эталонов сохраняют start_dialog без замечаний."""
        slug = "contract_vanilla_ok"
        _remove_project(slug)
        zhurov_dialog = Dialog(
            id=f"{slug}_zhurov",
            npc_id=VANILLA_ZHUROV,
            npc_location="escape",
            phrases={0: Phrase(id=0, text_ru="Здравствуйте.", text_en="Hello.")},
        )
        barmen_dialog = Dialog(
            id=f"{slug}_barmen",
            npc_id=VANILLA_BARMEN,
            npc_location="zaton",
            phrases={0: Phrase(id=0, text_ru="Здравствуйте.", text_en="Hello.")},
        )
        project = _make_project(
            slug, dialogs=[zhurov_dialog, barmen_dialog]
        )
        self.assertTrue(_build(project))
        issues = GeneratedArtifactValidator(
            vanilla_root=VANILLA_ROOT
        ).validate(OUTPUT_DIR / slug, project)
        self.assertEqual(
            [i.code for i in issues if i.code.startswith("ARTIFACT-")],
            [],
        )

    def test_failed_gamedata_preserved_until_successful_build(self) -> None:
        """Брак сохраняется при ERROR и удаляется только после успешной сборки."""
        slug = "contract_failed_lifecycle"
        _remove_project(slug)
        dialog_id = f"{slug}_greeting"
        npc = CustomNpc(id=f"{slug}_npc", faction="stalker", template_npc_id="esc_2_12_stalker_fanat", name_ru="Жизненный цикл", name_en="Lifecycle")
        project = _make_project(slug, npc=npc)
        self.assertFalse(_build(project))
        project_dir = OUTPUT_DIR / slug
        failed_dirs = sorted(project_dir.glob("failed_gamedata_*"))
        self.assertEqual(len(failed_dirs), 1)
        self.assertFalse((project_dir / "gamedata").exists())

        # Повторный брак не уничтожает уже сохранённый failed_gamedata_*.
        self.assertFalse(_build(project))
        self.assertEqual(
            len(list(project_dir.glob("failed_gamedata_*"))), 2
        )

        # Исправленная модель: успешная сборка оставляет gamedata и чистит брак.
        npc.start_dialog = dialog_id
        project.dialogs[dialog_id] = _greeting_dialog(dialog_id)
        self.assertTrue(_build(project))
        self.assertTrue((project_dir / "gamedata").is_dir())
        self.assertEqual(
            list(project_dir.glob("failed_gamedata_*")), []
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
