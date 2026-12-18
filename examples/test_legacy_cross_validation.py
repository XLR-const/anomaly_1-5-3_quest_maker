"""Cross-validation build: legacy ``test_aqm_sdk`` script on current core.

Copied from ``C:\\python_files\\python_vs\\test_aqm_sdk\\scripts\\build_all.py``.
Only imports and output paths are adapted so that the legacy two-chapter
project is compiled by the current ``aqm`` package from this repository into
``output/stable_reference/gamedata``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_LEGACY_SCRIPTS = Path(r"C:\python_files\python_vs\test_aqm_sdk\scripts")

# Current repository root must win so that the current aqm core is imported;
# legacy scripts directory is kept for chapter1.py / chapter2.py.
for _entry in (str(_PROJECT_ROOT), str(_LEGACY_SCRIPTS)):
    if _entry in sys.path:
        sys.path.remove(_entry)
sys.path.insert(0, str(_LEGACY_SCRIPTS))
sys.path.insert(0, str(_PROJECT_ROOT))

from aqm.core.models import ModProject  # noqa: E402

from chapter1 import create_project as create_chapter1  # noqa: E402
from chapter2 import create_project as create_chapter2  # noqa: E402

MOD_SLUG = "aqmdemo"
MOD_TITLE = "AQM Demo: The Courier"
PROJECT_NAME = "stable_reference"


def create_project() -> ModProject:
    """Return the merged two-chapter project."""
    project = ModProject.merge(
        create_chapter1(),
        create_chapter2(),
        mod_slug=MOD_SLUG,
        mod_title=MOD_TITLE,
    )
    # Path adaptation only: ModBuilder derives output/<slug> from project.name.
    return project.model_copy(update={"name": PROJECT_NAME})


if __name__ == "__main__":
    from aqm.compiler.builder import ModBuilder

    builder = ModBuilder(
        output_dir=_PROJECT_ROOT / "output",
        vanilla_root=_PROJECT_ROOT / "_unpacked",
    )
    if not builder.build_project(create_project()):
        raise SystemExit("Сборка не удалась: смотрите logs/app.log.")
    print(
        "Мод собран в: "
        f"{_PROJECT_ROOT / 'output' / PROJECT_NAME / 'gamedata'}"
    )
