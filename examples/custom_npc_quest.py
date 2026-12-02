"""Эталонный пример Qt Studio: кастомный NPC/отряд в простом квесте.

Скрипт можно запускать напрямую (``python examples/custom_npc_quest.py``) или
импортировать в Qt Studio через «Файл → Импорт проекта из .py...».
"""

from __future__ import annotations

from aqm.core.models import (
    CompleteTask,
    CustomNpc,
    CustomSquad,
    Dialog,
    GiveInfo,
    GiveTask,
    HasInfo,
    ModProject,
    Phrase,
    Quest,
    Stage,
)

QUEST_ID = "custom_npc_quest"
NPC_ID = "custom_mod_envoy"
SQUAD_ID = "custom_mod_envoy_squad"
TAKEN_INFO = "custom_npc_quest_taken"
READY_INFO = "custom_npc_quest_ready"


def create_project() -> ModProject:
    """Собирает проект с кастомным NPC, отрядом и одним квестом."""
    take_dialog = Dialog(
        id=f"{QUEST_ID}_take",
        npc_id=NPC_ID,
        task_id=QUEST_ID,
        role="take",
        phrases={
            0: Phrase(
                id=0,
                text_ru="Связной, есть поручение?",
                text_en="Envoy, do you have a task?",
                next_phrases=[1],
            ),
            1: Phrase(
                id=1,
                text_ru="Есть. Проверь точку и доложи.",
                text_en="Yes. Check the point and report back.",
                next_phrases=[2, 3],
            ),
            2: Phrase(
                id=2,
                text_ru="Принято.",
                text_en="Understood.",
                actions=[GiveInfo(info=TAKEN_INFO), GiveTask(task_id=QUEST_ID)],
            ),
            3: Phrase(
                id=3,
                text_ru="Не сейчас.",
                text_en="Not now.",
            ),
        },
    )
    turnin_dialog = Dialog(
        id=f"{QUEST_ID}_turnin",
        npc_id=NPC_ID,
        task_id=QUEST_ID,
        role="turnin",
        phrases={
            0: Phrase(
                id=0,
                text_ru="Всё чисто.",
                text_en="All clear.",
                actions=[CompleteTask(task_id=QUEST_ID)],
            )
        },
    )
    quest = Quest(
        id=QUEST_ID,
        npc_id=NPC_ID,
        giver_npc_id=NPC_ID,
        dialog_id=take_dialog.id,
        dialog_ids=[take_dialog.id, turnin_dialog.id],
        title_ru="Проверка связного",
        title_en="Envoy Inspection",
        descr_ru="Помогите кастомному связному проверить точку.",
        descr_en="Help the custom envoy inspect the point.",
        taken_info=TAKEN_INFO,
        complete_info=READY_INFO,
        stages={
            0: Stage(
                id=0,
                title_ru="Проверить точку",
                title_en="Inspect the point",
                descr_ru="Дойдите до точки и проверьте обстановку.",
                descr_en="Reach the point and inspect the situation.",
                target_alias="zat_b7",
                target_squad_id=SQUAD_ID,
            ),
            1: Stage(
                id=1,
                title_ru="Доложить связному",
                title_en="Report to the envoy",
                descr_ru="Вернитесь к связному.",
                descr_en="Return to the envoy.",
                target_alias=NPC_ID,
                on_start_actions=[GiveInfo(info=READY_INFO)],
            ),
        },
        transfer_conditions={
            0: {"complete": [HasInfo(info=READY_INFO)]},
        },
    )
    return ModProject(
        name="Custom NPC Quest",
        quests={quest.id: quest},
        dialogs={
            take_dialog.id: take_dialog,
            turnin_dialog.id: turnin_dialog,
        },
        npcs={
            NPC_ID: CustomNpc(
                id=NPC_ID,
                name_ru="Связной",
                name_en="Envoy",
                faction="stalker",
                template_npc_id="esc_2_12_stalker_wolf",
                spawn_smart="zat_b7",
            )
        },
        squads={
            SQUAD_ID: CustomSquad(
                id=SQUAD_ID,
                faction="stalker",
                template_squad_id="stalker_squad",
                target_smart="zat_b7",
            )
        },
    )


if __name__ == "__main__":
    project = create_project()
    print(f"Готово: {project.name}; квестов: {len(project.quests)}")
