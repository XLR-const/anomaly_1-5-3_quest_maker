"""Р РµРіСЂРµСЃСЃРёСЏ Р±Р°Р№С‚-РёРґРµРЅС‚РёС‡РЅРѕСЃС‚Рё Warfare-РєРѕРјРїРёР»СЏС‚РѕСЂР°.

Р­С‚Р°Р»РѕРЅРЅС‹Р№ РїСЂРѕРµРєС‚ ``examples/build_golden_test.py`` РіРµРЅРµСЂРёСЂСѓРµС‚СЃСЏ **РІ РїР°РјСЏС‚Рё**:
С‚РµСЃС‚ РЅРµ С‡РёС‚Р°РµС‚ Рё РЅРµ РїРёС€РµС‚ РєР°С‚Р°Р»РѕРі ``output/`` Рё РЅРµ РѕР±СЂР°С‰Р°РµС‚СЃСЏ Рє
``_unpacked/``. Р”Р»СЏ РєР°Р¶РґРѕРіРѕ С„Р°Р№Р»Р° СЃС‡РёС‚Р°РµС‚СЃСЏ SHA-256 РѕС‚ С‚РµС… Р¶Рµ Р±Р°Р№С‚РѕРІ,
РєРѕС‚РѕСЂС‹Рµ Р·Р°РїРёСЃР°Р» Р±С‹ :class:`aqm.compiler.builder.ModBuilder`
(Windows-1251 Р±РµР· BOM).

РҐСЌС€Рё ``SHA256_BEFORE`` СЃРЅСЏС‚С‹ РґРѕ РїСЂР°РІРѕРє Р¤Р°Р·С‹ 2, РёС‚РµСЂР°С†РёРё 1, Р°
``SHA256_AFTER`` С„РёРєСЃРёСЂСѓРµС‚ РѕР¶РёРґР°РµРјС‹Р№ СЂРµР·СѓР»СЊС‚Р°С‚ РїРѕСЃР»Рµ Р°РґРґРёС‚РёРІРЅС‹С… РёР·РјРµРЅРµРЅРёР№.
РћР±Р° СЃР»РѕРІР°СЂСЏ РѕР±СЏР·Р°РЅС‹ СЃРѕРІРїР°РґР°С‚СЊ: РіРµРЅРµСЂР°С†РёСЏ СЃС‚Р°СЂС‹С… РјРѕРґРµР»РµР№ РЅРµ РґРѕР»Р¶РЅР° РјРµРЅСЏС‚СЊСЃСЏ.
РСЃРєР»СЋС‡РµРЅРёРµ вЂ” ``golden_shield_test_quests.script``: Р±РµР·СѓСЃР»РѕРІРЅС‹Р№ РіРµР№С‚
``last_stage`` РІ ``*_can_turn_in`` (WARN-2) РјРµРЅСЏРµС‚ С‚РѕР»СЊРєРѕ С‚РµР»Р° СЌС‚РёС… С„СѓРЅРєС†РёР№.

Р—Р°РїСѓСЃРє::

    .\\venv\\Scripts\\python.exe -m unittest tests.test_warfare_regression -v
"""

from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from examples.build_golden_test import (  # noqa: E402
    PROJECT_NAME,
    create_golden_shield_project,
)
from aqm.compiler.builder import _slugify  # noqa: E402
from aqm.compiler.ltx_gen import LtxGenerator  # noqa: E402
from aqm.compiler.lua_gen import LuaGenerator  # noqa: E402
from aqm.compiler.xml_gen import XmlGenerator  # noqa: E402

#: РҐСЌС€Рё, СЃРЅСЏС‚С‹Рµ РґРѕ Р»СЋР±С‹С… РёР·РјРµРЅРµРЅРёР№ ``src/`` (СЌС‚Р°Р»РѕРЅ Р¤Р°Р·С‹ 1).
SHA256_BEFORE: dict[str, str] = {
    "tm_golden_shield_test.ltx": (
        "f35c797b1c42e1c233fc170d8cf74d3cfd1133168e05bb1766e3a05869acd68b"
    ),
    "squad_descr_golden_shield_test.ltx": (
        "5a91fb453780cb1a3a478c048d4b0f277c291256ce9fffa6fa2aa50d5abe626b"
    ),
    "dialogs_golden_shield_test.xml": (
        "79c4c4d37ce7b6ce4c1244844b1f2c14d27668aec499827dd47907f6116ab038"
    ),
    "st_golden_shield_test.xml (rus)": (
        "9071fdc4dc364960d2bdddc45a6b96647d05ed86b66168f7328e6e86494c0578"
    ),
    "st_golden_shield_test.xml (eng)": (
        "3ec1157feb25f9a10e91c38952fde341600b226b25eba18dd87b6c0a34c27c79"
    ),
    "golden_shield_test_quests.script": (
        "2adcf598774f43c049bc042748738e2a7f4b09eecebdb4617c294b5b8ce34187"
    ),
}

#: РћР¶РёРґР°РµРјС‹Рµ С…СЌС€Рё РїРѕСЃР»Рµ РёС‚РµСЂР°С†РёРё 1 (Р°РґРґРёС‚РёРІРЅС‹Рµ РёР·РјРµРЅРµРЅРёСЏ РЅРµ РІР»РёСЏСЋС‚).
SHA256_AFTER: dict[str, str] = dict(SHA256_BEFORE)


def _generate_reference_files() -> dict[str, str]:
    """Р“РµРЅРµСЂРёСЂСѓРµС‚ СЌС‚Р°Р»РѕРЅРЅС‹Рµ С„Р°Р№Р»С‹ РІ РїР°РјСЏС‚Рё Р±РµР· Р·Р°РїРёСЃРё РЅР° РґРёСЃРє.

    Returns:
        dict[str, str]: РљР°СЂС‚Р° В«РёРјСЏ Р°СЂС‚РµС„Р°РєС‚Р° -> С‚РµРєСЃС‚ РІ РєРѕРґРёСЂРѕРІРєРµ РјРѕРґР°В».
    """
    project = create_golden_shield_project()
    slug = _slugify(PROJECT_NAME)

    ltx = LtxGenerator()
    xml = XmlGenerator()
    lua = LuaGenerator()
    string_tables = xml.generate_string_tables(project)

    return {
        f"tm_{slug}.ltx": ltx.generate_tasks_ltx(project.quests),
        f"squad_descr_{slug}.ltx": ltx.generate_squads_ltx(project.squads),
        f"dialogs_{slug}.xml": xml.generate_dialogs_xml(project.dialogs),
        f"st_{slug}.xml (rus)": string_tables["rus"],
        f"st_{slug}.xml (eng)": string_tables["eng"],
        f"{slug}_quests.script": lua.generate_quests_script(
            project,
            script_name=f"{slug}_quests",
            mod_prefix=slug,
        ),
    }


def _sha256_cp1251(text: str) -> str:
    """РЎС‡РёС‚Р°РµС‚ SHA-256 С‚РµС… Р¶Рµ Р±Р°Р№С‚РѕРІ, С‡С‚Рѕ РїРёС€РµС‚ СЃР±РѕСЂС‰РёРє.

    Args:
        text (str): РўРµРєСЃС‚ СЃРіРµРЅРµСЂРёСЂРѕРІР°РЅРЅРѕРіРѕ С„Р°Р№Р»Р°.

    Returns:
        str: SHA-256 РІ hex-РїСЂРµРґСЃС‚Р°РІР»РµРЅРёРё.
    """
    return hashlib.sha256(text.encode("windows-1251")).hexdigest()


class TestWarfareByteIdentity(unittest.TestCase):
    """Р“Р°СЂР°РЅС‚РёСЂСѓРµС‚ РЅРµРёР·РјРµРЅРЅРѕСЃС‚СЊ РІС‹РІРѕРґР° Warfare-РїСЂРѕРµРєС‚Р°."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.files = _generate_reference_files()
        cls.hashes = {
            name: _sha256_cp1251(text)
            for name, text in cls.files.items()
        }

    def test_before_and_after_snapshots_match(self) -> None:
        """РЎРЅРёРјРєРё В«РґРѕВ» Рё В«РїРѕСЃР»РµВ» РїСЂР°РІРѕРє СЃРѕРІРїР°РґР°СЋС‚."""
        self.assertEqual(SHA256_BEFORE, SHA256_AFTER)

    def test_all_reference_files_are_generated(self) -> None:
        """Р“РµРЅРµСЂРёСЂСѓСЋС‚СЃСЏ РІСЃРµ С€РµСЃС‚СЊ РѕР¶РёРґР°РµРјС‹С… Р°СЂС‚РµС„Р°РєС‚РѕРІ."""
        self.assertEqual(set(self.files), set(SHA256_BEFORE))

    def test_generated_hashes_match_baseline(self) -> None:
        """SHA-256 РєР°Р¶РґРѕРіРѕ С„Р°Р№Р»Р° СЃРѕРІРїР°РґР°РµС‚ СЃ СЌС‚Р°Р»РѕРЅРѕРј РґРѕ/РїРѕСЃР»Рµ."""
        for name, expected_before in SHA256_BEFORE.items():
            with self.subTest(file=name):
                self.assertEqual(self.hashes[name], expected_before)
                self.assertEqual(self.hashes[name], SHA256_AFTER[name])


if __name__ == "__main__":
    unittest.main(verbosity=2)
