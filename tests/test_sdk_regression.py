"""Golden Hash Regression для ``build_golden_test`` и ``build_story_relay``.

Сборка выполняется во временные каталоги; оригинальные эталоны в ``output/``
не перезаписываются. Проверяются побайтовое совпадение с эталонами (если они
есть в рабочем дереве) и идемпотентность повторной сборки.
"""

from __future__ import annotations

import hashlib
import logging
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from examples.build_golden_test import (  # noqa: E402
    create_golden_shield_project,
)
from examples.build_story_relay import build_project as build_story_relay  # noqa: E402

GOLDEN_SCRIPT_HASH = (
    "ac00a26c5c13472c0bcf8ab9a2233318789774532dd8834387bdd3b596e47e0d"
)
RELAY_SCRIPT_HASH = (
    "9605d0c215a31cee07475a8d63010ee1eb307f4d810a96659b94e68bd79a8f05"
)


def _hashes(root: Path) -> dict[str, str]:
    """Считает SHA-256 файлов дерева.

    Args:
        root (Path): Корень ``gamedata``.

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


class SdkGoldenRegressionTests(unittest.TestCase):
    """Проверяет неизменность и идемпотентность обоих эталонов."""

    @classmethod
    def setUpClass(cls) -> None:
        logging.disable(logging.CRITICAL)
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        vanilla = PROJECT_ROOT / "_unpacked"
        cls.vanilla = vanilla if vanilla.is_dir() else None
        cls.results: dict[str, tuple[Path, Path]] = {}
        for name, project, slug in (
            (
                "golden",
                create_golden_shield_project(),
                "golden_shield_test",
            ),
            ("relay", build_story_relay(), "last_relay"),
        ):
            roots = []
            for run in ("first", "second"):
                output = base / f"{name}_{run}"
                builder = ModBuilder(
                    output_dir=output,
                    vanilla_root=cls.vanilla,
                )
                try:
                    ok = builder.build_project(project)
                finally:
                    builder.close()
                if not ok:
                    raise AssertionError(f"{name}: build returned False")
                roots.append(output / slug / "gamedata")
            cls.results[name] = (roots[0], roots[1])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()
        logging.disable(logging.NOTSET)

    def test_both_references_are_idempotent(self) -> None:
        for name, (first, second) in self.results.items():
            with self.subTest(reference=name):
                self.assertEqual(_hashes(first), _hashes(second))

    def test_script_hashes_match_frozen_baseline(self) -> None:
        golden = self.results["golden"][0]
        relay = self.results["relay"][0]
        self.assertEqual(
            _hashes(golden)["scripts/golden_shield_test_quests.script"],
            GOLDEN_SCRIPT_HASH,
        )
        self.assertEqual(
            _hashes(relay)["scripts/last_relay_quests.script"],
            RELAY_SCRIPT_HASH,
        )

    def test_builds_match_output_reference_if_present(self) -> None:
        pairs = (
            ("golden", PROJECT_ROOT / "output" / "golden_shield_test" / "gamedata"),
            ("relay", PROJECT_ROOT / "output" / "last_relay" / "gamedata"),
        )
        for name, original in pairs:
            if not original.is_dir():
                continue
            with self.subTest(reference=name):
                built = self.results[name][0]
                self.assertEqual(_hashes(built), _hashes(original))


if __name__ == "__main__":
    unittest.main(verbosity=2)
