"""Полный интеграционный пример SDK v2.

Сценарий объединяет все перенесённые возможности:

* кастомный NPC с наследуемым шаблоном и автономным ``default_talk``;
* нелинейный квест с ``return_to_giver_stage`` раньше bridge-этапа и
  ранней сдачей через turnin-диалог;
* несколько Story-спавнов в одном списке (уникальные ключи
  ``_init_spawn_<n>`` / ``_story_spawn_<n>``) и ``SetTarget``;
* регистрацию Story-ID через ``story_objects.register``;
* награды квеста и реплик через ``dialogs.relocate_*``;
* ``actor_item_fix`` для предметного условия на нечётной реплике NPC.

Запуск::

    python examples/build_full_integration_test.py --output temp_output/full
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder  # noqa: E402
from aqm.core.models import (  # noqa: E402
    CompleteTask,
    CustomNpc,
    CustomSquad,
    Dialog,
    DontHasInfo,
    GiveInfo,
    GiveItem,
    GiveMoney,
    GiveTask,
    HasInfo,
    HasItem,
    ModProject,
    Phrase,
    Quest,
    SetTarget,
    SpawnSquad,
    Stage,
    TakeItem,
)

PROJECT_NAME = "Full Integration Test"
PROJECT_SLUG = "full_integration_test"

NPC_ID = "full_integration_test_guide"
NPC_LOCATION = "escape"
QUEST_ID = "fit_main_quest"
TAKE_DIALOG_ID = "fit_take"
TURNIN_DIALOG_ID = "fit_turnin"
TRADE_DIALOG_ID = "fit_trade"
GREETING_DIALOG_ID = "fit_initial_greeting"
INFO_GREETED = "fit_guide_greeted"
INFO_TAKEN = "fit_main_taken"
INFO_PACKAGE = "fit_package"
INFO_BRIDGE = "fit_bridge_ready"
INFO_DONE = "fit_main_done"
ITEM_PDA = "itm_pda_common"
SMART_A = "esc_smart_terrain_2_12"
SMART_B = "zat_b7"


def _squad(squad_id: str, story_id: str, smart: str) -> CustomSquad:
    """Создаёт Story-отряд для интеграционного примера.

    Args:
        squad_id (str): Идентификатор секции отряда.
        story_id (str): Story-ID для ``story_objects.register``.
        smart (str): Целевой смарт отряда.

    Returns:
        CustomSquad: Модель отряда.
    """
    return CustomSquad(
        id=squad_id,
        faction="killer",
        npc=["sim_default_killer_1"],
        target_smart=smart,
        story_id=story_id,
        death_infos=[f"{squad_id}_dead"],
        relationship="enemy",
    )


def create_project() -> ModProject:
    """Собирает проект полного интеграционного сценария.

    Returns:
        ModProject: Проект с нелинейным квестом, несколькими Story-спавнами,
        SetTarget, наградами и кастомным NPC.
    """
    squads = {
        "fit_init_a_squad": _squad(
            "fit_init_a_squad", "fit_init_a_story", SMART_A
        ),
        "fit_init_b_squad": _squad(
            "fit_init_b_squad", "fit_init_b_story", SMART_B
        ),
        "fit_main_a_squad": _squad(
            "fit_main_a_squad", "fit_main_a_story", SMART_A
        ),
        "fit_main_b_squad": _squad(
            "fit_main_b_squad", "fit_main_b_story", SMART_B
        ),
    }

    init_spawns = [
        SpawnSquad(
            squad_alias="fit_init_a_squad",
            smart_alias=SMART_A,
            mode="story",
        ),
        SpawnSquad(
            squad_alias="fit_init_b_squad",
            smart_alias=SMART_B,
            mode="story",
        ),
    ]
    stage_spawns = [
        SpawnSquad(
            squad_alias="fit_main_a_squad",
            smart_alias=SMART_A,
            mode="story",
        ),
        SpawnSquad(
            squad_alias="fit_main_b_squad",
            smart_alias=SMART_B,
            mode="story",
        ),
        SetTarget(squad_alias="fit_main_a_squad", smart_alias=SMART_B),
    ]

    quest = Quest(
        id=QUEST_ID,
        npc_id=NPC_ID,
        giver_npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        dialog_id=TAKE_DIALOG_ID,
        dialog_ids=[
            GREETING_DIALOG_ID,
            TAKE_DIALOG_ID,
            TURNIN_DIALOG_ID,
            TRADE_DIALOG_ID,
        ],
        title_ru="Полная интеграция",
        title_en="Full Integration",
        descr_ru="Проверка нелинейного квеста и всех возможностей SDK v2.",
        descr_en="Exercise the nonlinear quest and all SDK v2 features.",
        taken_info=INFO_TAKEN,
        complete_info=INFO_DONE,
        return_to_giver_stage=1,
        return_distance=30.0,
        reward_money=5000,
        reward_item_alias=ITEM_PDA,
        reward_item_count=1,
        on_init_actions=init_spawns,
        stages={
            0: Stage(
                id=0,
                title_ru="Проверить смарты",
                title_en="Check the smart terrains",
                descr_ru="Отряды направлены в две точки.",
                descr_en="Squads are sent to two locations.",
                target_alias=SMART_A,
                on_start_actions=stage_spawns,
            ),
            1: Stage(
                id=1,
                title_ru="Вернуться к проводнику",
                title_en="Return to the guide",
                descr_ru="Ранняя сдача доступна уже на этом этапе.",
                descr_en="Early turn-in is available at this stage.",
                target_alias=NPC_ID,
            ),
            2: Stage(
                id=2,
                title_ru="Связующий этап",
                title_en="Bridge stage",
                descr_ru="Bridge-этап после этапа возврата.",
                descr_en="Bridge stage after the return stage.",
                target_alias=SMART_A,
            ),
        },
        transfer_conditions={
            0: {
                "complete": [
                    HasItem(item_alias=ITEM_PDA, count=1),
                    HasInfo(info=INFO_PACKAGE),
                ]
            },
        },
    )

    greeting_dialog = Dialog(
        id=GREETING_DIALOG_ID,
        npc_location=NPC_LOCATION,
        role="branch",
        preconditions=[DontHasInfo(info=INFO_GREETED)],
        phrases={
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
                actions=[GiveInfo(info=INFO_GREETED)],
            ),
            2: Phrase(
                id=2,
                text_ru="Слушаю.",
                text_en="I am listening.",
            ),
        },
    )

    take_dialog = Dialog(
        id=TAKE_DIALOG_ID,
        npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        task_id=QUEST_ID,
        role="take",
        preconditions=[DontHasInfo(info=INFO_TAKEN)],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Есть работа?",
                text_en="Any work?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Проверь две точки и принеси ПДА.",
                text_en="Check both locations and bring the PDA.",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Берусь.",
                text_en="I am in.",
                actions=[
                    GiveInfo(info=INFO_PACKAGE),
                    GiveTask(task_id=QUEST_ID),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Не подведи.",
                text_en="Do not let me down.",
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )

    turnin_dialog = Dialog(
        id=TURNIN_DIALOG_ID,
        npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        task_id=QUEST_ID,
        role="turnin",
        preconditions=[
            HasInfo(info=INFO_TAKEN),
            DontHasInfo(info=INFO_DONE),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Я вернулся с проверки.",
                text_en="I am back from the check.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Отчёт принят.",
                text_en="Report accepted.",
                preconditions=[HasItem(item_alias=ITEM_PDA, count=1)],
                actions=[
                    TakeItem(item_alias=ITEM_PDA, count=1),
                    CompleteTask(task_id=QUEST_ID),
                ],
            ),
        },
    )

    trade_dialog = Dialog(
        id=TRADE_DIALOG_ID,
        npc_id=NPC_ID,
        npc_location=NPC_LOCATION,
        role="branch",
        task_id=None,
        phrases={
            0: Phrase(
                id=0,
                text_ru="Купишь лишний ПДА?",
                text_en="Buying a spare PDA?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Давай, вот плата.",
                text_en="Sure, here is the payment.",
                actions=[
                    GiveItem(item_alias=ITEM_PDA, count=1),
                    GiveMoney(amount=250),
                ],
            ),
        },
    )

    guide = CustomNpc(
        id=NPC_ID,
        character_profile=NPC_ID,
        template_npc_id="esc_2_12_stalker_wolf",
        faction="stalker",
        npc_location=NPC_LOCATION,
        name_ru="Проводник",
        name_en="Guide",
        story_id=NPC_ID,
        spawn_smart=SMART_A,
        start_dialog=GREETING_DIALOG_ID,
    )

    return ModProject(
        name=PROJECT_NAME,
        mod_slug=PROJECT_SLUG,
        mod_title="Full Integration Test",
        required_mods=[],
        quests={quest.id: quest},
        dialogs={
            greeting_dialog.id: greeting_dialog,
            take_dialog.id: take_dialog,
            turnin_dialog.id: turnin_dialog,
            trade_dialog.id: trade_dialog,
        },
        squads=squads,
        npcs={guide.id: guide},
    )


def build_project(output_dir: Path) -> Path:
    """Собирает интеграционный пример в указанный каталог.

    Args:
        output_dir (Path): Каталог вывода (внутри создаётся slug-папка).

    Returns:
        Path: Путь к собранному каталогу мода.
    """
    output_dir = Path(output_dir)
    vanilla_root = _PROJECT_ROOT / "_unpacked"
    builder = ModBuilder(
        output_dir=output_dir,
        vanilla_root=vanilla_root if vanilla_root.is_dir() else None,
    )
    try:
        if not builder.build_project(create_project(), validate=True):
            raise SystemExit("Сборка не удалась: смотрите logs/app.log.")
    finally:
        builder.close()
    return output_dir / PROJECT_SLUG


def main() -> None:
    """CLI-точка входа интеграционного примера."""
    parser = argparse.ArgumentParser(
        description="Build the full SDK v2 integration example."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_PROJECT_ROOT / "output",
        help="Каталог вывода (по умолчанию output репозитория).",
    )
    args = parser.parse_args()
    mod_root = build_project(args.output)
    print(f"Мод собран: {mod_root}")


if __name__ == "__main__":
    main()
