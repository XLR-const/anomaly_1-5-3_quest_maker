"""Эталонный сюжетный мод «story_mod_for_guide» на чистом Python SDK ``aqm``."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from aqm.compiler.builder import ModBuilder
from aqm.core.models import (
    ClearSmart,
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
    HasMoney,
    ModProject,
    Phrase,
    Quest,
    QuestCondlist,
    RemoveItem,
    SetTarget,
    SpawnNpcItem,
    SpawnSquad,
    Stage,
    TakeMoney,
)

PROJECT_NAME = "story_mod_for_guide"
LOCATION = "escape"

NPC_WOLF = "story_mod_for_guide_custom_wolf_liaison"
NPC_FANAT = "story_mod_for_guide_custom_fanat_liaison"
SQUAD_LONERS = "story_mod_for_guide_custom_loners_help"
SQUAD_MERCS = "story_mod_for_guide_mymercs"

Q_STARTER = "starter_quest"
Q_DOLG = "dolg_pered_derevney"

INFO_WOLF_TAKEN = "loner_wolf_taken"
INFO_WOLF_DONE = "loner_wolf_done"
INFO_WOLF_REPORTED = "wolf_supplies_reported"
INFO_FANAT_TAKEN = "loner_fanat_taken"
INFO_FANAT_DONE = "loner_fanat_done"
INFO_FANAT_REPORTED = "fanat_supplies_reported"
INFO_MERCS_DEAD = "atp_mercs_dead"

PDA_ITEM = "zat_b40_sarge_pda"


def create_npcs() -> dict[str, CustomNpc]:
    return {
        NPC_WOLF: CustomNpc(
            id=NPC_WOLF,
            faction="stalker",
            template_npc_id="esc_2_12_stalker_wolf",
            spawn_smart="esc_smart_terrain_2_12",
            story_id=NPC_WOLF,
            immortal=True,
            name_ru="Связной Волк",
            name_en="Wolf Liaison",
        ),
        NPC_FANAT: CustomNpc(
            id=NPC_FANAT,
            faction="stalker",
            template_npc_id="esc_2_12_stalker_fanat",
            spawn_smart="esc_smart_terrain_2_12",
            story_id=NPC_FANAT,
            immortal=True,
            name_ru="Связной Фанат",
            name_en="Fanat Liaison",
        ),
    }


def create_squads() -> dict[str, CustomSquad]:
    return {
        SQUAD_LONERS: CustomSquad(
            id=SQUAD_LONERS,
            faction="stalker",
            template_squad_id="stalker_sim_squad_advanced",
            npc_in_squad=[3, 3],
            target_smart="esc_smart_terrain_7_11",
            story_id=SQUAD_LONERS,
            relationship="friend",
        ),
        SQUAD_MERCS: CustomSquad(
            id=SQUAD_MERCS,
            faction="killer",
            template_squad_id="killer_sim_squad_alpha",
            npc_in_squad=[6, 6],
            target_smart="esc_smart_terrain_7_11",
            story_id=SQUAD_MERCS,
            death_infos=[INFO_MERCS_DEAD],
            relationship="enemy",
        ),
    }


def create_quests() -> dict[str, Quest]:
    starter = Quest(
        id=Q_STARTER,
        npc_id=NPC_WOLF,
        giver_npc_id=NPC_WOLF,
        npc_location=LOCATION,
        dialog_id="starter_quest_take",
        dialog_ids=["starter_quest_take", "starter_quest_turnin"],
        title_ru="Снабжение Волка",
        title_en="Supplies for Wolf",
        descr_ru="Принесите Волку бинт и аптечку, затем найдите Фаната.",
        descr_en="Bring Wolf a bandage and a medkit, then find Fanat.",
        is_storyline=True,
        stages={
            0: Stage(
                id=0,
                title_ru="Принести бинт и аптечку",
                title_en="Bring a bandage and a medkit",
                descr_ru="Принесите Волку бинт и аптечку.",
                descr_en="Bring Wolf a bandage and a medkit.",
                target_alias=NPC_WOLF,
            ),
            1: Stage(
                id=1,
                title_ru="Найти связного Фаната",
                title_en="Find Fanat, the liaison",
                descr_ru="Найдите связного Фаната.",
                descr_en="Find Fanat, the liaison.",
                target_alias=NPC_FANAT,
            ),
        },
        transfer_conditions={
            0: {"complete": [HasInfo(info=INFO_WOLF_REPORTED)]},
        },
        extra_condlists=[
            QuestCondlist(when=[HasInfo(info=INFO_WOLF_DONE)], result="complete"),
        ],
        taken_info=INFO_WOLF_TAKEN,
        complete_info=INFO_WOLF_DONE,
        return_to_giver_stage=0,
        fail_on_giver_death=False,
    )

    dolg = Quest(
        id=Q_DOLG,
        npc_id=NPC_FANAT,
        giver_npc_id=NPC_FANAT,
        npc_location=LOCATION,
        dialog_id="dolg_pered_derevney_take",
        dialog_ids=[
            "dolg_pered_derevney_take",
            "dolg_pered_derevney_turnin",
            "s2_dialog1",
        ],
        title_ru="Долг перед деревней",
        title_en="Debt to the Village",
        descr_ru="Принесите Фанату медикаменты, зачистите АТП и заберите КПК.",
        descr_en="Bring Fanat medical supplies, clear the ATP and recover the PDA.",
        is_storyline=True,
        stages={
            0: Stage(
                id=0,
                title_ru="Принести аптечку и бинт",
                title_en="Bring a medkit and a bandage",
                descr_ru="Принесите Фанату аптечку и бинт.",
                descr_en="Bring Fanat a medkit and a bandage.",
                target_alias=NPC_FANAT,
            ),
            1: Stage(
                id=1,
                title_ru="Зачистить АТП и забрать КПК",
                title_en="Clear the ATP and take the PDA",
                descr_ru="Зачистите АТП и заберите КПК.",
                descr_en="Clear the ATP and recover the PDA.",
                target_alias="esc_smart_terrain_7_11",
                on_start_actions=[
                    ClearSmart(smart_alias="esc_smart_terrain_7_11"),
                    SpawnSquad(
                        squad_alias=SQUAD_MERCS,
                        smart_alias="esc_smart_terrain_7_11",
                        mode="story",
                    ),
                    SpawnSquad(
                        squad_alias=SQUAD_LONERS,
                        smart_alias="esc_smart_terrain_2_12",
                        mode="story",
                    ),
                    SetTarget(
                        squad_alias=SQUAD_LONERS,
                        smart_alias="esc_smart_terrain_7_11",
                    ),
                    SpawnNpcItem(
                        item_alias=PDA_ITEM,
                        target_alias=SQUAD_MERCS,
                        count=1,
                    ),
                ],
            ),
            2: Stage(
                id=2,
                title_ru="Вернуться к Фанату",
                title_en="Return to Fanat",
                descr_ru="Вернитесь к Фанату.",
                descr_en="Return to Fanat.",
                target_alias=NPC_FANAT,
            ),
        },
        transfer_conditions={
            0: {"complete": [HasInfo(info=INFO_FANAT_REPORTED)]},
            1: {
                "complete": [
                    HasInfo(info=INFO_MERCS_DEAD),
                    HasItem(item_alias=PDA_ITEM, count=1),
                ],
            },
        },
        on_init_actions=[
            CompleteTask(task_id=Q_STARTER),
        ],
        on_fail_actions=[
            RemoveItem(item_alias=PDA_ITEM, count=1),
        ],
        taken_info=INFO_FANAT_TAKEN,
        reward_money=4000,
        reward_item_alias="wpn_rpg7",
        reward_item_count=1,
        fail_on_giver_death=False,
    )

    side = Quest(
        id="side_perimeter_check",
        npc_id=NPC_WOLF,
        giver_npc_id=NPC_WOLF,
        npc_location=LOCATION,
        dialog_id="side_perimeter_take",
        dialog_ids=["side_perimeter_take", "side_perimeter_turnin"],
        title_ru="Проверка периметра",
        title_en="Perimeter Check",
        descr_ru="Принесите Волку трофейный КПК для проверки периметра.",
        descr_en="Bring Wolf a trophy PDA for the perimeter check.",
        is_storyline=False,
        stages={
            0: Stage(
                id=0,
                title_ru="Найти трофейный КПК",
                title_en="Find a trophy PDA",
                descr_ru="Найдите трофейный КПК на смарте.",
                descr_en="Find a trophy PDA at the smart terrain.",
                target_alias="esc_smart_terrain_5_7",
            ),
            1: Stage(
                id=1,
                title_ru="Вернуться к Волку",
                title_en="Return to Wolf",
                descr_ru="Вернитесь к Волку с трофейным КПК.",
                descr_en="Return to Wolf with the trophy PDA.",
                target_alias=NPC_WOLF,
            ),
        },
        transfer_conditions={
            0: {"complete": [HasItem(item_alias="itm_pda_common", count=1)]},
        },
        taken_info="side_perimeter_taken",
        complete_info="side_perimeter_done",
        return_to_giver_stage=1,
        reward_money=1500,
        fail_on_giver_death=False,
    )

    return {starter.id: starter, dolg.id: dolg, side.id: side}


def create_dialogs() -> list[Dialog]:
    starter_take = Dialog(
        id="starter_quest_take",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=Q_STARTER,
        role="take",
        preconditions=[
            DontHasInfo(info=INFO_WOLF_TAKEN),
            DontHasInfo(info=INFO_WOLF_DONE),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Волк, есть работёнка?",
                text_en="Wolf, got any work?",
                preconditions=[
                    DontHasInfo(info=INFO_WOLF_TAKEN),
                    DontHasInfo(info=INFO_WOLF_DONE),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Принеси бинт и аптечку. Возьмёшься?",
                text_en="Bring a bandage and a medkit. Will you take it?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Берусь.",
                text_en="I'm in.",
                actions=[
                    GiveInfo(info=INFO_WOLF_TAKEN),
                    GiveTask(task_id=Q_STARTER),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Не подведи.",
                text_en="Don't let me down.",
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )

    starter_turnin = Dialog(
        id="starter_quest_turnin",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=Q_STARTER,
        role="turnin",
        preconditions=[
            HasInfo(info=INFO_WOLF_TAKEN),
            DontHasInfo(info=INFO_WOLF_REPORTED),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Волк, я насчёт бинта и аптечки.",
                text_en="Wolf, about the bandage and medkit.",
                preconditions=[
                    HasInfo(info=INFO_WOLF_TAKEN),
                    DontHasInfo(info=INFO_WOLF_REPORTED),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Принёс, что просил?",
                text_en="Did you bring what I asked?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Держи, бинт и аптечка.",
                text_en="Here are the bandage and medkit.",
                preconditions=[
                    HasItem(item_alias="medkit", count=1),
                    HasItem(item_alias="bandage", count=1),
                    HasInfo(info=INFO_WOLF_TAKEN),
                    DontHasInfo(info=INFO_WOLF_REPORTED),
                ],
                actions=[
                    RemoveItem(item_alias="medkit", count=1),
                    RemoveItem(item_alias="bandage", count=1),
                    GiveMoney(amount=5000),
                    GiveInfo(info=INFO_WOLF_REPORTED),
                ],
            ),
            4: Phrase(
                id=4,
                text_ru="Ещё не готово",
                text_en="Not ready yet",
            ),
        },
    )

    dolg_take = Dialog(
        id="dolg_pered_derevney_take",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="take",
        preconditions=[
            HasInfo(info=INFO_WOLF_REPORTED),
            DontHasInfo(info=INFO_FANAT_TAKEN),
            DontHasInfo(info=INFO_FANAT_DONE),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Фанат, Волк направил меня к тебе.",
                text_en="Fanat, Wolf sent me to you.",
                preconditions=[
                    HasInfo(info=INFO_WOLF_REPORTED),
                    DontHasInfo(info=INFO_FANAT_TAKEN),
                    DontHasInfo(info=INFO_FANAT_DONE),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Нужны медикаменты и помощь на АТП. Возьмёшься?",
                text_en="I need medical supplies and help at the ATP. Will you take it?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Берусь.",
                text_en="I'm in.",
                actions=[
                    GiveInfo(info=INFO_FANAT_TAKEN),
                    GiveTask(task_id=Q_DOLG),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Сначала принеси аптечку и бинт.",
                text_en="First bring me a medkit and a bandage.",
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )

    dolg_turnin = Dialog(
        id="dolg_pered_derevney_turnin",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="branch",
        preconditions=[
            HasInfo(info=INFO_FANAT_TAKEN),
            DontHasInfo(info=INFO_FANAT_REPORTED),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Фанат, я насчёт аптечки и бинта.",
                text_en="Fanat, about the medkit and bandage.",
                preconditions=[
                    HasInfo(info=INFO_FANAT_TAKEN),
                    DontHasInfo(info=INFO_FANAT_REPORTED),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Принёс, что я просил?",
                text_en="Did you bring what I asked?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Вот аптечка и бинт.",
                text_en="Here are the medkit and bandage.",
                preconditions=[
                    HasItem(item_alias="medkit", count=1),
                    HasItem(item_alias="bandage", count=1),
                    HasInfo(info=INFO_FANAT_TAKEN),
                    DontHasInfo(info=INFO_FANAT_REPORTED),
                ],
                actions=[
                    RemoveItem(item_alias="bandage", count=1),
                    RemoveItem(item_alias="medkit", count=1),
                    GiveInfo(info=INFO_FANAT_REPORTED),
                ],
            ),
            4: Phrase(
                id=4,
                text_ru="Ещё не готово",
                text_en="Not ready yet",
            ),
        },
    )

    wolf_greeting = Dialog(
        id="wolf_greeting",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        preconditions=[
            DontHasInfo(info="wolf_greeting_disabled"),
            HasMoney(amount=0),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Здорово, сталкер.",
                text_en="Hello, stalker.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Не стой без дела.",
                text_en="Don't stand idle.",
            ),
        },
    )

    fanat_greeting = Dialog(
        id="fanat_greeting",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        preconditions=[
            DontHasInfo(info="fanat_greeting_disabled"),
            HasMoney(amount=0),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Здорово, сталкер.",
                text_en="Hello, stalker.",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Если что нужно — спрашивай.",
                text_en="If you need anything, just ask.",
            ),
        },
    )

    final_turnin = Dialog(
        id="s2_dialog1",
        npc_id=NPC_FANAT,
        npc_location=LOCATION,
        task_id=Q_DOLG,
        role="turnin",
        preconditions=[
            HasInfo(info=INFO_FANAT_TAKEN),
            HasInfo(info=INFO_MERCS_DEAD),
            DontHasInfo(info=INFO_FANAT_DONE),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Фанат, я насчёт КПК с АТП.",
                text_en="Fanat, about the PDA from the ATP.",
                preconditions=[
                    HasInfo(info=INFO_FANAT_TAKEN),
                    HasInfo(info=INFO_MERCS_DEAD),
                    DontHasInfo(info=INFO_FANAT_DONE),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="КПК у тебя?",
                text_en="Do you have the PDA?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Держи КПК.",
                text_en="Here is the PDA.",
                preconditions=[
                    HasItem(item_alias=PDA_ITEM, count=1),
                    HasInfo(info=INFO_MERCS_DEAD),
                    HasInfo(info=INFO_FANAT_TAKEN),
                    DontHasInfo(info=INFO_FANAT_DONE),
                ],
                actions=[
                    RemoveItem(item_alias=PDA_ITEM, count=1),
                    GiveInfo(info=INFO_FANAT_DONE),
                    CompleteTask(task_id=Q_DOLG),
                ],
            ),
            4: Phrase(
                id=4,
                text_ru="Ещё не готово",
                text_en="Not ready yet",
            ),
        },
    )

    wolf_ammo_deal = Dialog(
        id="wolf_ammo_deal",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id=None,
        role="branch",
        preconditions=[
            DontHasInfo(info="wolf_ammo_bought"),
            HasMoney(amount=500),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Волк, продашь патронов?",
                text_en="Wolf, will you sell me some ammo?",
                preconditions=[
                    DontHasInfo(info="wolf_ammo_bought"),
                    HasMoney(amount=500),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Пачка 5.45 есть, отдам за пятьсот.",
                text_en="I have a box of 5.45, yours for five hundred.",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Беру.",
                text_en="I'll take it.",
                preconditions=[HasMoney(amount=500)],
                actions=[
                    TakeMoney(amount=500),
                    GiveItem(item_alias="ammo_5.45x39_fmj", count=1),
                    GiveInfo(info="wolf_ammo_bought"),
                ],
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )

    side_take = Dialog(
        id="side_perimeter_take",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id="side_perimeter_check",
        role="take",
        preconditions=[
            DontHasInfo(info="side_perimeter_taken"),
            DontHasInfo(info="side_perimeter_done"),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Волк, есть мелкое поручение?",
                text_en="Wolf, got a small errand?",
                preconditions=[
                    DontHasInfo(info="side_perimeter_taken"),
                    DontHasInfo(info="side_perimeter_done"),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Проверь периметр и принеси трофейный КПК. Возьмёшься?",
                text_en="Check the perimeter and bring a trophy PDA. Will you take it?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Берусь.",
                text_en="I'm in.",
                actions=[
                    GiveInfo(info="side_perimeter_taken"),
                    GiveTask(task_id="side_perimeter_check"),
                ],
                next_phrases=[3],
            ),
            3: Phrase(
                id=3,
                text_ru="Не подведи.",
                text_en="Don't let me down.",
            ),
            4: Phrase(
                id=4,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )

    side_turnin = Dialog(
        id="side_perimeter_turnin",
        npc_id=NPC_WOLF,
        npc_location=LOCATION,
        task_id="side_perimeter_check",
        role="turnin",
        preconditions=[
            HasInfo(info="side_perimeter_taken"),
            DontHasInfo(info="side_perimeter_done"),
        ],
        phrases={
            0: Phrase(
                id=0,
                text_ru="Волк, я насчёт трофейного КПК.",
                text_en="Wolf, about the trophy PDA.",
                preconditions=[
                    HasInfo(info="side_perimeter_taken"),
                    DontHasInfo(info="side_perimeter_done"),
                ],
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Принёс КПК?",
                text_en="Did you bring the PDA?",
                next_phrases=[2, 4],
            ),
            2: Phrase(
                id=2,
                text_ru="Держи.",
                text_en="Here you go.",
                preconditions=[
                    HasItem(item_alias="itm_pda_common", count=1),
                    HasInfo(info="side_perimeter_taken"),
                    DontHasInfo(info="side_perimeter_done"),
                ],
                actions=[
                    RemoveItem(item_alias="itm_pda_common", count=1),
                    CompleteTask(task_id="side_perimeter_check"),
                ],
            ),
            4: Phrase(
                id=4,
                text_ru="Ещё не готово",
                text_en="Not ready yet",
            ),
        },
    )

    return [
        starter_take,
        starter_turnin,
        dolg_take,
        dolg_turnin,
        wolf_greeting,
        fanat_greeting,
        final_turnin,
        wolf_ammo_deal,
        side_take,
        side_turnin,
    ]


def create_project() -> ModProject:
    quests = create_quests()
    dialogs = create_dialogs()
    return ModProject(
        name=PROJECT_NAME,
        required_mods=[],
        quests=quests,
        dialogs={dialog.id: dialog for dialog in dialogs},
        npcs=create_npcs(),
        squads=create_squads(),
    )


build_project = create_project


def main() -> None:
    project = create_project()
    out_dir = Path("output/guide_story_pure")
    builder = ModBuilder(output_dir=out_dir)
    if not builder.build_project(project, validate=True):
        raise SystemExit("Сборка не удалась: смотрите logs/app.log.")

    nested = out_dir / project.name
    target = out_dir / "gamedata"
    if nested.is_dir() and (nested / "gamedata").is_dir():
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(nested / "gamedata"), str(target))
        shutil.rmtree(nested, ignore_errors=True)

    print(f"Проект: {project.name}")
    print("validate=True -> 0 errors")
    print(f"Готовый мод: {target}")


if __name__ == "__main__":
    main()
