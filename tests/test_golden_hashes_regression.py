"""Golden-hash regression gate for the stable reference build.

The baseline hashes in ``tests/golden_hashes_baseline.json`` are recorded
before any spawn-related changes.  Only the quest script may change; every
other generated file (dialogs, character descriptions, system.ltx, string
tables, squad sections, etc.) must remain byte-identical.  The changed
script is additionally checked semantically so that dialog callbacks and
their signatures cannot silently disappear.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402

BASELINE_PATH = PROJECT_ROOT / "tests" / "golden_hashes_baseline.json"
SCRIPT_RELATIVE_PATH = "scripts/stable_reference_quests.script"


def _load_reference_module():
    path = PROJECT_ROOT / "examples" / "build_stable_reference.py"
    spec = importlib.util.spec_from_file_location(
        "build_stable_reference_gate", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _script_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class GoldenHashRegressionTests(unittest.TestCase):
    """Rebuild the reference and enforce the frozen non-spawn hashes."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.baseline = json.loads(
            BASELINE_PATH.read_text(encoding="utf-8")
        )
        module = _load_reference_module()
        cls.tmp = tempfile.TemporaryDirectory()
        builder = ModBuilder(
            output_dir=Path(cls.tmp.name) / "output",
            vanilla_root=PROJECT_ROOT / "_unpacked",
        )
        try:
            cls.built_ok = builder.build_project(
                module.create_project(), validate=True
            )
        finally:
            builder.close()
        cls.gamedata = (
            Path(cls.tmp.name) / "output" / "stable_reference" / "gamedata"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_only_spawn_script_changed(self) -> None:
        self.assertTrue(self.built_ok)
        current = _script_hashes(self.gamedata)
        self.assertEqual(set(current), set(self.baseline))
        changed = sorted(
            path
            for path, digest in current.items()
            if self.baseline.get(path) != digest
        )
        self.assertEqual(changed, [SCRIPT_RELATIVE_PATH])

    def test_script_contains_spawn_fix(self) -> None:
        script = (
            self.gamedata / SCRIPT_RELATIVE_PATH
        ).read_text(encoding="cp1251")

        # Story squad story_id reaches spawn_story_squad and is registered.
        self.assertIn(
            "function M.spawn_story_squad("
            "base_name, section, quest_id, once_key, hold, story_id)",
            script,
        )
        self.assertIn("SIMBOARD:create_squad(base, section)", script)
        self.assertIn(
            "story_objects.register(squad.id, story_id)", script
        )
        self.assertIn(
            "M.spawn_story_squad(spec.smart, spec.squad, "
            "quest_id, once_key, spec.hold, spec.story_id)",
            script,
        )
        self.assertIn(
            'story_id = "aqmdemo_ch1_courier_squad"', script
        )
        self.assertIn(
            'story_id = "aqmdemo_ch2_merc_squad"', script
        )

        # The spawn call is not guarded by `if quest then`; only once_key is.
        branch_start = script.index(
            'elseif kind == "spawn_story_squad" then'
        )
        branch_end = script.index(
            'elseif kind == "remove_squad" then', branch_start
        )
        branch = script[branch_start:branch_end]
        self.assertRegex(
            branch,
            r"(?m)^\t\t\tM\.spawn_story_squad\(",
        )
        self.assertNotRegex(
            branch,
            r"(?m)^\t\t\t\t+M\.spawn_story_squad\(",
        )

        # ClearSmart must stay before SpawnSquad in the same action list.
        clear_pos = script.index('kind = "clear_smart"')
        spawn_pos = script.index('kind = "spawn_story_squad"', clear_pos)
        self.assertLess(clear_pos, spawn_pos)

    def test_dialog_callbacks_and_signatures_unchanged(self) -> None:
        script = (
            self.gamedata / SCRIPT_RELATIVE_PATH
        ).read_text(encoding="cp1251")

        functions: dict[str, str] = {}
        for match in re.finditer(
            r"(?m)^function (?:M\.)?([A-Za-z0-9_]+)\(([^)]*)\)",
            script,
        ):
            functions[match.group(1)] = match.group(2).strip()

        registered_dialogs = re.findall(
            r'dialogs\["([^"]+)"\] = ([A-Za-z0-9_]+)', script
        )
        self.assertTrue(registered_dialogs)
        for key, function_name in registered_dialogs:
            self.assertIn(function_name, functions, key)
            self.assertEqual(functions[function_name], "actor, npc, p", key)

        required_dialog_funcs = (
            "aqmdemo_ch1_take_accept",
            "aqmdemo_ch1_take_turn_in",
            "aqmdemo_ch1_turnin_accept",
            "aqmdemo_ch1_envoy_trade_accept",
            "aqmdemo_ch1_envoy_trade_phrase_2_action",
            "aqmdemo_ch2_take_accept",
            "aqmdemo_ch2_turnin_accept",
        )
        for name in required_dialog_funcs:
            self.assertIn(name, functions)
            self.assertEqual(functions[name], "actor, npc, p")

        # Callback registration stays intact and unwrapped in pcall(register).
        self.assertIn("function on_game_start()", script)
        self.assertIn(
            'RegisterScriptCallback("on_game_load", '
            "function(binder) M.register() end)",
            script,
        )
        self.assertNotIn("pcall(M.register", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
