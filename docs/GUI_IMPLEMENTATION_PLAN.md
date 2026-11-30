# GUI Implementation Plan — Anomaly Quest Studio

**Основание:** `docs/GUI_ARCHITECTURE_REPORT.md` (5 разделов, 73 карточки).  
**Цель:** разбить переделку `desktop_app/` на 4 компактных этапа, каждый из которых выполняется в отдельном чистом окне за один проход.  
**Жёсткие ограничения для всех этапов:**

- Не изменять `aqm/**` (модели, компиляторы, шаблоны, БД).
- Не изменять `tests/test_warfare_regression.py`; он должен проходить с исходными SHA-256.
- Не читать и не использовать `_unpacked/` и `tools/standart_manual_mod_snapshot.txt`.
- Не запускать весь набор из ~385 тестов ядра; только быстрые desktop-тесты + regression.
- Любой этап заканчивается рабочим состоянием `python -m desktop_app` (ручной smoke) и зелёными тестами этапа.
- Неизвестные поля старых `.aqmproj` не удалять: сохранять в `model_extra`/`data["extra"]`.

### Общие контракты (действуют во всех этапах)

| Контракт | Значение |
|---|---|
| Типы узлов | `quest_root`, `stage`, `dialog`, `free_dialog`, `phrase_actor`, `phrase_npc`, `condlist`, `npc_card`, `squad_card`, `quest_card` |
| Пины | `in_prev`, `out_next`, `out_stages`, `out_dialogs`, `out_rules`, `in_quest`, `out_start`, `in_used_by`, `out_commander`, `out_death_info` |
| Данные узла | `{"id", "type", "pos": [x, y], "data": {...}}`; все поля модели — в `data`, неизвестные — в `data["model_extra"]`/`data["extra"]` |
| Ошибка графа | `@dataclass GraphIssue(code, severity, node_id, message, hint)`; severity `error`/`warning` |
| Порядок | списки условий/действий/диалогов/портов не сортировать; порядок строк UI = порядок модели |
| Режимы | `Story` → `SpawnSquad(mode="story")`, `ClearSmart` разрешён; `Warfare` → `WarfareCapture`/`SetTarget`, `ClearSmart` запрещён |
| Свободный диалог | `Dialog.task_id=None`, `role=""`, не входит в `Quest.dialog_ids` |
| RU/EN | EN никогда не затирает непустой пользовательский текст; авто-EN только для пустых |

### Быстрый тестовый прогон

Основная команда (из корня проекта, Windows):

```powershell
python -m unittest tests\test_desktop_*.py tests\test_warfare_regression.py -v
```

Если оболочка не раскрывает `*`, использовать явный список файлов этапа (он указан в каждом этапе) или:

```powershell
python -m unittest discover -s tests -p "test_desktop_*.py" -v
python -m unittest tests.test_warfare_regression -v
```

---

# Этап 5.3.1. Данные графа и lossless-компиляция

**Одно окно / один проход.** Вход: текущий `graph_model.py`/`state.py`. Выход: граф умеет хранить и компилировать **все** поля `aqm`, включая несколько условий/действий, `WarfareCapture`, `extra_condlists`, `transfer_conditions.fail`, свободные диалоги и `model_extra`. UI ещё может оставаться старым — этап проверяется чистыми тестами.

### 5.3.1.1. Файлы

| Действие | Файл | Что именно |
|---|---|---|
| Изменить | `desktop_app/graph_model.py` | константы, дефолты, lossless import, compile, auto-layout, GraphIssue |
| Изменить | `desktop_app/state.py` | `free_dialog_ids`, `auto_en`, `set_project(auto_layout=False)`, `auto_layout_all`, `add_free_dialog`, `delete_free_dialog`, `normalize_localization` |
| Расширить | `tests/test_desktop_node_graph.py` | roundtrip всех действий/условий/переходов |
| Создать | `tests/test_desktop_full_coverage.py` | roundtrip трёх эталонов |
| Создать | `tests/test_desktop_localization.py` | авто-EN и сохранение EN |

### 5.3.1.2. Структуры данных

В `graph_model.py` определить/дополнить:

```python
NODE_QUEST_ROOT = "quest_root"
NODE_STAGE = "stage"
NODE_DIALOG = "dialog"
NODE_FREE_DIALOG = "free_dialog"
NODE_PHRASE = "phrase"          # с data["speaker"] = "actor" | "npc"
NODE_COND_LIST = "condlist"
NODE_NPC_CARD = "npc_card"
NODE_SQUAD_CARD = "squad_card"
NODE_QUEST_CARD = "quest_card"

PIN_IN_PREV = "in_prev"
PIN_OUT_NEXT = "out_next"
PIN_OUT_STAGES = "out_stages"
PIN_OUT_DIALOGS = "out_dialogs"
PIN_OUT_RULES = "out_rules"
PIN_IN_QUEST = "in_quest"
PIN_OUT_START = "out_start"

ACTION_SPECS: dict[str, dict]   # type -> {fields, defaults, palette, label}
CONDITION_SPECS: dict[str, dict]
NODE_DEFAULTS: dict[str, dict]  # type -> полный data-скелет
```

`ACTION_SPECS` обязателен для всех 14 типов: `give_info`, `remove_info`, `spawn_squad`, `remove_squad`, `set_target`, `clear_smart`, `spawn_npc_item`, `give_item`, `remove_item`, `take_item`, `give_money`, `take_money`, `give_task`, `complete_task`.  
`CONDITION_SPECS` — для 5 типов: `has_info`, `dont_has_info`, `has_item`, `has_money`, `smart_owner`.

`data` узла `stage` обязательно содержит:

```python
{
  "title_ru": "", "title_en": "", "descr_ru": "", "descr_en": "",
  "msg_complete_ru": "", "msg_complete_en": "",
  "target_alias": "", "target_squad_id": "",
  "descr_variants": [], "target_variants": [],
  "on_start_actions": [],          # полные dict-ы, не только один
  "complete": [], "fail": [],      # списки условий
  "warfare_capture": None,         # или 4 поля
  "model_extra": {},
}
```

`data` узла `phrase` обязательно содержит `text_ru`, `text_en`, `preconditions` (list), `actions` (list), `model_extra`; `dialog` — `id`, `npc_alias`, `npc_id`, `npc_location`, `task_id`, `role`, `preconditions`, `model_extra`.

### 5.3.1.3. Функции и правила

1. `normalize_graph(raw)` — добавить новые типы, пины, один root, дедуп ID, сохранение порядка `nodes`/`links`; неизвестный тип не терять, а конвертировать в `note`/JSON.
2. `_stage_order(graph)` — цепочка от `out_stages` по `out_next`; цикл → `GRAPH-STAGE-CYCLE`; сирота → warning `GRAPH-STAGE-ORPHAN` и в конец; ветвление → `GRAPH-STAGE-BRANCH`.
3. `_layerize(ids, links, allowed_pins)` и `auto_layout_graph(graph, origin=(40,40), col=430, row=230)` — чистые, детерминированные; этапы вертикально, фразы слоями BFS, `dialog`/`free_dialog`/`condlist` — боковая колонка; цикл не вешает.
4. `graphs_from_project(project)` — lossless:
   - `quest_root.data` — все поля `Quest` + `model_extra`;
   - `stage.data` — все поля `Stage`, `descr_variants`, `target_variants`, `warfare_capture`, полные `on_start_actions`, `complete`/`fail`;
   - для каждого `Dialog` — `dialog`/`free_dialog`; для каждой `Phrase` — `phrase` с полными `preconditions`/`actions`;
   - `extra_condlists` — `condlist`; `npcs`/`squads` — `npc_card`/`squad_card`.
   - **Запрещено** брать `actions[0]`/`conditions[0]`.
5. `compile_condition(row)` / `compile_action(row, current_quest_id)` — точное соответствие классам; `SpawnSquad.mode` из `row["mode"]` (не по умолчанию); `GiveTask`/`CompleteTask.task_id` из `row` или `Dialog.task_id`/текущего квеста.
6. `_compile_stage(...)` — `title_ru/en`, `descr_ru/en`, `msg_complete_ru/en`, `descr_variants`, `target_alias`, `target_variants`, `target_squad_id`, `on_start_actions`, `warfare_capture`; `transfer_conditions[index]["complete"]`/`["fail"]` только при непустых списках.
7. `_compile_dialogs(...)` / `_compile_free_dialogs(...)`:
   - BFS от `dialog.out_start`; ID фраз = индекс; `id=0` обязан быть `actor` (`GRAPH-PARITY-000`); чёт/нечет (`GRAPH-PARITY-001`);
   - `next_phrases` — порядок связей + `dict.fromkeys`;
   - `text_en` отдельно; авто-EN только если пусто;
   - свободные диалоги не попадают в `Quest.dialog_ids`.
8. `_compile_condlists(...)` — `QuestCondlist` в порядке `out_rules`; только `HasInfo`/`DontHasInfo`/`HasItem`; иначе `GRAPH-CONDLIST-001`.
9. `apply_graph_to_project(project, quest_id, graph)` — удалять только диалоги этого квеста; `free_dialog` не трогать; сохранять `base_quest` extras; возвращать `Quest`; ошибки — `GraphIssue`, не исключение наружу.
10. `StudioState`:
    - `free_dialog_ids: set[str]`;
    - `auto_en: bool = True`;
    - `set_project(..., auto_layout: bool = False)` — при импорте `.py` раскладывать, при `.aqmproj` сохранять позиции;
    - `auto_layout_all()` — все графы + `graph_revision += 1`;
    - `add_free_dialog()` / `delete_free_dialog()` — `task_id=None`, `role=""`;
    - `normalize_localization()` — заполнить пустые EN из RU, непустые не трогать.

### 5.3.1.4. Поведение и ошибки

- `Stage.complete` пуст, а `out_next` есть → `GRAPH-TRANSITION-001` (error), без выдуманного условия.
- `WarfareCapture` + `SpawnSquad(mode="story")`/`ClearSmart` → `GRAPH-MODE-001`.
- `ClearSmart` после `SpawnSquad` → `GRAPH-CLEAR-001` (warning); `SpawnNpcItem` до `SpawnSquad` → `GRAPH-SPAWNITEM-001`.
- `CompleteTask` + `GiveMoney`/`GiveItem` при пустых `reward_*` → `GRAPH-REWARD-001`.
- `npc_id` без `npc_location` → `GRAPH-NPC-001`.
- Дубли `story_id` → `GRAPH-STORY-001`.
- Ошибки не роняют UI: граф остаётся редактируемым, issues копятся в `state.issues`.

### 5.3.1.5. Тесты этапа

**`tests/test_desktop_node_graph.py`:**

- `test_all_actions_roundtrip` — реплика со всеми 14 действиями в фиксированном порядке; сверить классы, поля, порядок.
- `test_all_conditions_roundtrip` — 5 условий в `Phrase.preconditions`, `Dialog.preconditions`, `Stage.transfer_conditions`.
- `test_transfer_conditions_complete_and_fail` — оба списка, `fail` не теряется.
- `test_warfare_capture_and_requires_warfare` — 4 поля capture + гейт; конфликт режимов → `GRAPH-MODE-001`.
- `test_extra_condlists_and_fail_on_giver_death` — нумерация `condlist_N` с флагом и без.
- `test_descr_and_target_variants` — порядок и RU/EN.
- `test_cleanup_and_gates` — `taken/complete/cleanup/available/done`, `requires_faction`, `return_to_giver_stage`.
- `test_stage_order_cycle_and_orphan`, `test_phrase_parity_and_id_zero`.

**`tests/test_desktop_full_coverage.py`:**

- `test_golden_warfare_roundtrip` — `create_golden_shield_project()` → `graphs_from_project` → `compile_quest_graph` → сравнение `model_dump`.
- `test_relay_story_roundtrip` — `death_infos`, `SpawnNpcItem`, `RemoveSquad`, `DescrVariant`, `TargetVariant`, `cleanup_infos`.
- `test_custom_npc_roundtrip` — `CustomNpc`, `ClearSmart`, `SpawnSquad(mode="story")`, `TargetVariant`.
- `test_free_dialog_is_not_in_quest` — `task_id=None` вне `dialog_ids`.
- `test_merge_chapters` — коллизия `ValueError`, успешный merge.

**`tests/test_desktop_localization.py`:**

- `test_auto_en_fills_empty_only` — EN заполняется только если пуст.
- `test_phrase_and_stage_en_preserved` — импорт эталона, правка RU, EN не меняется.

### 5.3.1.6. Команда и готовность

```powershell
python -m unittest tests\test_desktop_node_graph.py tests\test_desktop_full_coverage.py tests\test_desktop_localization.py tests\test_warfare_regression.py -v
```

Готово, если:

- все 14 действий и 5 условий проходят roundtrip;
- три эталона проходят `graphs_from_project → compile` без потери `model_dump`;
- свободные диалоги не попадают в `Quest.dialog_ids`;
- `test_warfare_regression` зелёный, `aqm/**` не изменён.

---

# Этап 5.3.2. Кодоген, палитра и `info_portions`

**Одно окно / один проход.** Вход: этап 5.3.1 (полные данные в графе/модели). Выход: `.py` генерируется детерминированно, содержит константы `SMART_/NPC_/SQUAD_/ITEM_/INFO_`, `PALETTE`, `INFO_PORTIONS`, `PROJECT_DATA`; палитра и список поршней доступны в UI. Холст пока можно не менять.

### 5.3.2.1. Файлы

| Действие | Файл | Что именно |
|---|---|---|
| Изменить | `desktop_app/codegen.py` | `PaletteIndex`, `render_literal`, `INFO_*`, детерминизм, roundtrip |
| Изменить | `desktop_app/state.py` | `set_palette_category`, `add_info_portion`, `remove_info_portion`, `auto_en` |
| Изменить | `desktop_app/panels/left_tools.py` | только вкладка «Палитра»: 4 категории + `info_portions` |
| Расширить | `tests/test_desktop_codegen.py` | константы, exec-roundtrip, extras, детерминизм |
| Расширить | `tests/test_desktop_palette_and_db.py` | 4 категории, add/remove info |
| Создать/дополнить | `tests/test_desktop_localization.py` | EN в кодогене |

### 5.3.2.2. Структуры данных

```python
PALETTE_CATEGORIES = ("smarts", "npcs", "squads", "items")
PALETTE_PREFIXES = {"smarts": "SMART", "npcs": "NPC", "squads": "SQUAD", "items": "ITEM"}
INFO_PREFIX = "INFO"

class PaletteIndex:
    by_key: dict[tuple[str, str], str]  # (category, id) -> CONST_NAME
    def constant_for(self, category: str, value: str) -> str | None: ...
```

`PaletteIndex` обязан:

- делать безопасный идентификатор: `[^A-Za-z0-9_] -> _`, верхний регистр, префикс при цифре;
- разрешать коллизии суффиксом `_2`, `_3` в порядке появления;
- отдельно индексировать `infos` (не категория палитры, но константы `INFO_*`).

### 5.3.2.3. Функции и правила

1. `render_literal(value, key_path=(), index=None)` — рекурсивный Python-литерал:
   - `dict`/`list` сохраняют порядок;
   - строки — `repr`, Unicode не экранировать;
   - `float` — `repr`; `NaN/inf` → `GRAPH-FLOAT-001`;
   - подстановка констант по ключу:
     - `item_alias`, `reward_item_alias`, `supplies[]` → `items`;
     - `smart_alias`, `spawn_smart`, `target_smart` → `smarts`;
     - `squad_alias`, `enemy_squad_alias`, `ally_squad_alias`, `target_squad_id`, `template_squad_id` → `squads`;
     - `npc_id`, `giver_npc_id`, `target_alias` → по вхождению: `npcs → smarts → squads → items`; если нигде нет — строковый литерал;
     - `info`, `taken_info`, `complete_info`, `available_info`, `done_info`, `cleanup_infos[]`, `death_infos[]` → `infos`.
2. `_palette_constants(palette, infos)` — `SMART_*`, `NPC_*`, `SQUAD_*`, `ITEM_*`, `INFO_*`; фиксированный порядок категорий.
3. `generate_python_script(project, palette=None)` — выход:
   - докстринг;
   - `from aqm import CustomNpc, CustomSquad, ModProject`;
   - константы;
   - `PALETTE`, `INFO_PORTIONS`;
   - `NPC_DEFINITIONS`, `SQUAD_DEFINITIONS`;
   - `PROJECT_DATA` (без `npcs`/`squads`, с `mod_slug`, `required_mods`, `model_extra`);
   - `create_project()` с `model_validate`;
   - `if __name__ == "__main__": create_project()`.
4. Детерминизм: два вызова на одном состоянии дают **идентичную строку**; никаких `set`, `hash`, `id`.
5. `StudioState`:
   - `set_palette_category(category, values)` — нормализует, перегенерирует код;
   - `add_info_portion/remove_info_portion` — обновляет список и все combo;
   - `auto_en` — применяется до `generate_python_script`.

### 5.3.2.4. UI `left_tools.py`: только палитра

- Вкладка `Палитра проекта`:
  - 4 `collapsing_header`: `Смарты (N)`, `Персонажи (N)`, `Отряды (N)`, `Предметы (N)`;
  - каждая запись: `label` + `[Custom]` + `X`;
  - `+ Кастомный NPC` / `+ Кастомный отряд` пока оставить существующими (полные формы — этап 5.3.4).
- Блок `Инфопоршни проекта`:
  - `input_text` + `+ Добавить`;
  - `child_window` со списком и `X`;
  - после add/remove вызвать `refresh_info_portions` и `center_canvas.refresh_node_choices`, если холст уже построен.
- Теги: `PALETTE_CONTAINER_TAG`, `INFO_LIST_TAG`, `INFO_INPUT_TAG`, `INFO_ADD_BUTTON`.

### 5.3.2.5. Тесты этапа

**`tests/test_desktop_codegen.py`:**

- `test_info_constants_emitted` — каждый `info_portions` даёт `INFO_*`.
- `test_palette_constants_substituted` — `item_alias`/`smart_alias`/`squad_alias` в `PROJECT_DATA` — константы, не сырые строки (для значений из палитры).
- `test_generated_script_exec_roundtrip` — `exec` сгенерированного файла, `create_project()`, `model_dump` равен исходному (с учётом auto-EN).
- `test_model_extra_preserved` — extras в `.py` и обратно.
- `test_deterministic_output` — две генерации = одна строка.
- `test_float_non_finite_rejected` — `GRAPH-FLOAT-001`.

**`tests/test_desktop_palette_and_db.py`:**

- `test_palette_categories_are_four` — ровно 4; `infos` не входит.
- `test_info_portions_list_add_remove` — add/remove и обновление списка.
- `test_palette_constant_collision` — два ID дают `_2`.

**DPG-интеграция (без `start_dearpygui`):**

```python
class PaletteDpgTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dpg.create_context()
        dpg.create_viewport(title="test", width=800, height=600)
        dpg.setup_dearpygui()          # без show_viewport/start
    @classmethod
    def tearDownClass(cls):
        dpg.destroy_context()

    def test_info_list_widgets(self):
        state = StudioState()
        tags = left_tools.build("main", state)
        self.assertTrue(dpg.does_item_exist(tags["palette_container"]))
        self.assertTrue(dpg.does_item_exist(INFO_LIST_TAG))
        state.add_info_portion("pda_found")
        left_tools.refresh_info_portions(state)
        self.assertIn("pda_found", state.info_portions)
```

### 5.3.2.6. Команда и готовность

```powershell
python -m unittest tests\test_desktop_codegen.py tests\test_desktop_palette_and_db.py tests\test_desktop_localization.py tests\test_warfare_regression.py -v
```

Готово, если `.py` исполняется, `model_dump` совпадает, константы `INFO_*` есть, палитра ровно 4 категории, `info_portions` добавляются/удаляются, `aqm/**` не изменён.

---

# Этап 5.3.3. Холст, карточки и навигация СКМ

**Одно окно / один проход.** Вход: этапы 5.3.1–5.3.2 (модель/кодоген готовы). Выход: полностью рабочий холст с карточками, списками условий/действий, нативным ImNodes, корректной СКМ-панорамой, зумом, сбросом вида и авто-раскладкой. Свободные диалоги/справочники/карта — этап 5.3.4.

### 5.3.3.1. Файлы

| Действие | Файл | Что именно |
|---|---|---|
| Изменить | `desktop_app/panels/center_canvas.py` | удалить самодельную камеру; новые карточки/списки; reset/auto-layout |
| Изменить | `desktop_app/panels/left_tools.py` | кнопки `+ Этап`, `+ Диалог`, `+ Реплика`, `+ Правило`, `Очистить холст` |
| Изменить | `desktop_app/app.py` | импорт `.py` → `auto_layout_all` + `reset_view`; обновление dynamic |
| Изменить | `desktop_app/state.py` | `focus_node`, `selection`, счётчики ревизии |
| Создать | `tests/test_desktop_canvas_navigation.py` | навигация/сброс/авто-раскладка |
| Создать | `tests/test_desktop_ui_smoke.py` | реальные DPG-тесты карточек и списков |

### 5.3.3.2. Что удалить в `center_canvas.py`

Удалить полностью: `ZOOM_MIN/MAX/STEP`, `_CANVAS_ZOOM`, `_ZOOM_PIVOT`, `_ZOOM_FONTS`, `_ZOOM_FONT_PATH`, `ZOOM_FONT_REGISTRY`, `CANVAS_WHEEL_REGISTRY`, `_LAST_WHEEL_FRAME`, `_LAST_PAN_POS`, `_LAST_PAN_FRAME`, `_px` (оставить только DPI-версию), `_font_path`, `_zoom_font`, `_update_pivot`, `_display_position`, `_base_position`, `set_canvas_zoom`, `_is_canvas_hovered`, `_on_mouse_wheel`, `_on_reset_zoom`, `_on_middle_down`, `_on_middle_release`, `_on_middle_drag`.

**Причина:** `center_canvas.py:560-575` двигает ноды через `dpg.set_item_pos`, а это grid-координата ImNodes; СКМ должна панорамировать view, а не ноды. `center_canvas.py:386-412` — самодельный зум; `:630-651` — полная перерисовка на каждый шаг. DPG 2.3.1 не даёт view API, поэтому камеру отдаём ImNodes, а сброс делаем пересозданием editor context.

### 5.3.3.3. Новые функции/структуры

```python
NODE_EDITOR_TAG = "studio_node_editor"
CANVAS_HOST_TAG = "studio_canvas_host"
CODE_INPUT_TAG = "studio_code_input"

def _create_editor(parent) -> int: ...
def reset_view(state) -> None: ...
def auto_layout_active(state) -> None: ...
def _recreate_editor(state) -> bool: ...
def _sync_positions(state) -> None: ...
def refresh_canvas(tags=None, state=None, force=False, sync=True) -> None: ...
def _build_node(state, quest_id, node) -> None: ...
def _build_root_fields(...): ...
def _build_stage_fields(...): ...
def _build_dialog_fields(...): ...
def _build_phrase_fields(...): ...
def _build_condlist_fields(...): ...
def _build_condition_list(...): ...
def _build_action_list(...): ...
def _variant_list(...): ...
def focus_node(state, node_id) -> None: ...
```

Правила:

- `refresh_canvas` использует `pos=node["pos"]` напрямую; `dpg.get_item_pos` — только в `_sync_positions` как grid→model.
- `reset_view`: `_sync_positions → state.auto_layout_all() → _recreate_editor() → refresh_canvas(force=True)`.
- `_recreate_editor`: удалить `NODE_EDITOR_TAG`, очистить реестры, создать новый editor на `CANVAS_HOST_TAG`; если alias занят — `dpg.set_frame_callback(frame+1, ...)`.
- Нет `dpg.add_mouse_*_handler` и нет `bind_item_handler_registry` для камеры.
- `Delete` — только `dpg.add_key_press_handler(key=mvKey_Delete)`.
- `_on_link`/`_on_delink` обновляют модель и вызывают `refresh_code`, но **не** пересоздают холст без необходимости.

### 5.3.3.4. Виджеты карточек

Все карточки — по шаблону из отчёта §2.8:

- заголовок: тип + номер/ID + короткое имя; бейджи `Story`/`Warfare`/`combined`/`авто`/`!`;
- одна строка сводки: `Условия (N) • Действия (M) • цель/режим`;
- секции `collapsing_header`; длинные списки — `child_window(height=160, width=-1)`;
- строка условия: combo типа + поля по `CONDITION_SPECS` + `↑/↓` + `X`;
- строка действия: combo типа + поля по `ACTION_SPECS` + `↑/↓` + `X`;
- футер списка: `+ Добавить условие` / `+ Добавить действие`;
- пины: `in_prev`/`out_next`; у `quest_root` — `out_stages/out_dialogs/out_rules`; у `dialog` — `in_quest/out_start`; у `condlist` — `in_quest`, без выхода.

Обязательные секции:

- `quest_root`: ID, тексты RU/EN, PDA, режим, квестодатель, диалоги, сообщения, награда, инфопоршни, очистка, доступ, возврат, провал, `on_init/on_complete/on_fail` actions, JSON.
- `stage`: тексты, маркер, варианты цели/описания, целевой отряд, `complete`/`fail`, `on_start_actions`, `warfare_capture`, JSON.
- `dialog`: ID, NPC, `task_id`, `role`, `preconditions`, JSON.
- `phrase_*`: текст RU/EN, `next_phrases` read-only, `preconditions`, `actions`, бейдж режима, JSON.
- `condlist`: `result`, `when` (только info/item), preview `condlist_N`.

### 5.3.3.5. Поведение навигации

- СКМ над холстом/нодой/полем — панорама ImNodes; нода не двигается.
- Колесо над свободным холстом — зум ImNodes; над `multiline` — прокрутка текста (ожидаемо).
- ЛКМ по заголовку — перемещение ноды; `pos` сохраняется.
- «Сбросить вид» — пересоздание editor context + раскладка.
- «Авто-раскладка» — только `auto_layout_graph`, без сброса зума.
- Ошибки: красная рамка/бейдж; клик из `R2` → `focus_node` (если `R2` уже готов; иначе задел).

### 5.3.3.6. Тесты этапа (DPG без `start_dearpygui`)

**`tests/test_desktop_canvas_navigation.py`:**

- `test_no_custom_canvas_handlers` — нет `_on_middle_drag`/`CANVAS_WHEEL_REGISTRY`/`set_canvas_zoom`.
- `test_no_set_item_pos_in_pan` — AST/grep: `dpg.set_item_pos` нет вне `_sync_positions`/создания.
- `test_sync_positions_roundtrip` — `dpg.get_item_pos` ↔ `node["pos"]`.
- `test_reset_view_recreates_editor` — editor существует, реестры пересозданы, число нод совпадает.
- `test_auto_layout_deterministic`, `test_auto_layout_cycle`, `test_import_applies_layout`.

**`tests/test_desktop_ui_smoke.py`:**

```python
class UiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dpg.create_context()
        dpg.create_viewport(title="ui-test", width=1200, height=800)
        dpg.setup_dearpygui()          # без show_viewport/start_dearpygui
    @classmethod
    def tearDownClass(cls):
        dpg.destroy_context()

    def test_build_creates_all_node_types(self):
        state = StudioState(project=_project_with_all_nodes())
        tags = center_canvas.build("main", state)
        for tag in ("node_editor", "canvas_host", "code_input"):
            self.assertTrue(dpg.does_item_exist(tags[tag]))
```

Тесты:

- `test_build_creates_all_node_types` — 9 типов (пока без free/map, они в 5.3.4).
- `test_add_buttons_create_nodes` — кнопки `+ Этап`, `+ Диалог`, `+ Реплика`, `+ Правило`.
- `test_condition_action_lists_add_rows` — после нажатия в `data` появились строки, порядок сохранён.
- `test_delete_selected_keeps_root` — `Delete` не удаляет `quest_root`.
- `test_reset_view_button_exists` / `test_auto_layout_button_exists`.

### 5.3.3.7. Команда и готовность

```powershell
python -m unittest tests\test_desktop_canvas_navigation.py tests\test_desktop_ui_smoke.py tests\test_desktop_node_graph.py tests\test_warfare_regression.py -v
```

Готово, если СКМ в любой точке панорамирует, нода не сдвигается; зум нативный; reset/auto-layout работают; карточки содержат все списки; `test_warfare_regression` зелёный.

---

# Этап 5.3.4. Свободные диалоги, справочники, карта сюжета и слияние

**Одно окно / один проход.** Вход: этапы 5.3.1–5.3.3. Выход: полноценные вкладки `Свободные диалоги`, `Справочники`, `Карта всего сюжета`, `Главы и слияние`, `Свойства проекта`; полные формы `CustomNpc`/`CustomSquad`; сохранение новых ключей; финальная интеграция.

### 5.3.4.1. Файлы

| Действие | Файл | Что именно |
|---|---|---|
| Изменить | `desktop_app/panels/top_bar.py` | T2: `Карта`, `Квест`, `Свободные диалоги`, `Справочники`, `Главы и слияние`, `Код`; `P1`; `D3` |
| Изменить | `desktop_app/panels/left_tools.py` | `+ Свободный диалог`, `+ NPC`, `+ Отряд`; полные формы D1/D2 |
| Изменить | `desktop_app/panels/center_canvas.py` | `free_dialog`-холст, `quest_card`-карта, `npc_card`/`squad_card` |
| Изменить | `desktop_app/panels/right_compile.py` | клик по issue → `focus_node`; блок «Риски наград» |
| Изменить | `desktop_app/app.py` | маршрутизация вкладок, `merge_chapters`, импорт/экспорт |
| Изменить | `desktop_app/state.py` | `chapter_sources`, `merge_chapters`, `free_dialog_ids`, `focus_node` |
| Изменить | `desktop_app/project_io.py` | сохранять/восстанавливать `free_dialog_ids`, `chapter_sources`, `auto_en`, `quest_graphs`; не терять неизвестные ключи |
| Расширить | `tests/test_desktop_ui_smoke.py` | free/map/npc/squad UI |
| Расширить | `tests/test_desktop_full_coverage.py` | merge, free dialog, полный CustomNpc/Squad |
| Создать/дополнить | `tests/test_desktop_localization.py` | EN в формах/карте |

### 5.3.4.2. `top_bar.py`: вкладки и `P1`/`D3`

- `MAP_TAB = "Карта всего сюжета"`, `FREE_TAB = "Свободные диалоги"`, `REF_TAB = "Справочники"`, `MERGE_TAB = "Главы и слияние"`, `CODE_TAB = "Код (.py)"`, `NEW_QUEST_TAB = "+ Новый квест"`.
- `refresh_tabs` пересоздаёт T2; активная вкладка — `state.active_tab`.
- `P1` (`Свойства проекта`): `name`, `mod_slug` (кнопка «Из имени»), `author`, `required_mods` (`+ Добавить`/`X`); при изменении — `state.set_project_settings`/`refresh_code`.
- `D3` (`Главы и слияние`): список `chapter_sources` (путь, `mod_slug`, число квестов), `+ Добавить главу`, `↑/↓`, `Удалить`; `Объединить и проверить` → `state.merge_chapters`; таблица `MergeValidator`; `Открыть объединённый проект`.

### 5.3.4.3. `left_tools.py`: полные формы

`D1` `CustomNpc` — все поля:

- `id`, `character_profile`, `npc_class`, `name_ru/en`;
- `template_npc_id` (`npcs`), `visual`, `icon`, `bio`;
- `faction`, `spec_rank`, `parent_section`, `terrain_sect`, `snd_config`, `crouch_type`;
- `rank`, `reputation`, `money_min`, `money_max`, `money_infinitive`;
- `supplies` (dynamic `items`);
- `story_id`, `immortal`, `immunities_sect`, `spawn_smart`;
- `start_dialog`, `actor_dialogs` (dynamic dialogs).

Правила: `faction` не hardcode `"stalker"`; `money_max >= money_min`; если нет `template_npc_id`/`visual` — красная рамка; `story_id` можно сгенерировать из `id`; `immortal` создаёт `immunities_sect` автоматически.

`D2` `CustomSquad` — все поля:

- `id`, `faction`, `template_squad_id`;
- `npc` (ordered, первая строка — `Командир`), `npc_random`, `npc_in_squad` (`min/max`);
- `target_smart`, `spawn_point`, `relationship`, `idle_time`;
- `story_id`, `death_infos` (dynamic `info_portions`).

Правила: `max <= len(npc)+len(npc_random)`; `target_smart` ≠ точке спавна (warning); `story_id` предупреждать, если пуст для квестового отряда.

### 5.3.4.4. `center_canvas.py`: free dialogs, справочники, карта

- `C3` free dialogs: `free_dialog`-карточка (бирюзовая) без `in_quest`; `+ Свободный диалог`; привязка `npc_id`+`npc_location`; фразы; проверка «не в `Quest.dialog_ids`».
- `Справочники`: `npc_card`/`squad_card`, links `in_used_by`, `out_dialogs`/`out_commander`/`out_death_info`; список «Используется в».
- `C4` карта: `quest_card` (read-only) с полями из отчёта §2.6; связи по `available_info`/`complete_info`; цвета `Story/Warfare/Freeplay`; фильтры; двойной клик → вкладка квеста.
- `R2`: `find_phrase_reward_conflicts` в блоке «Риски наград»; клик по issue → `state.focus_node(target_id)`; `MergeValidator` — отдельная вкладка.

### 5.3.4.5. `app.py`/`project_io.py`

- `StudioApp._build_ui`: T2 + центры для всех вкладок; правая панель без дублей полей.
- `_on_import_selected`: `set_project(..., auto_layout=True)` + `center_canvas.reset_view`.
- `_on_export_selected`: `.py` с `INFO_*`.
- `save_project/load_project`: новые ключи `free_dialog_ids`, `chapter_sources`, `auto_en`, `graph_format_version=2`; старые файлы — `setdefault`; неизвестные — сохранять.
- Если `project_io.py` не позволяет менять формат без риска — обернуть новые ключи в `extra` и сохранить обратную совместимость.

### 5.3.4.6. Тесты этапа

**DPG-интеграция (без `start_dearpygui`)** — тот же harness `create_context/create_viewport/setup_dearpygui/destroy_context`.

- `test_free_dialog_tab_and_card` — `free_dialog` существует, `in_quest` отсутствует, нет в `Quest.dialog_ids`.
- `test_npc_and_squad_cards` — все поля D1/D2 доступны, `faction` не `"stalker"` по умолчанию.
- `test_story_map_cards` — `quest_card` для каждого квеста, связи по `available_info`/`complete_info`.
- `test_merge_tab` — добавить 2 главы, `merge_chapters`, `MergeValidator` строка.
- `test_project_settings_required_mods` — add/remove `required_mods`.
- `test_issue_click_focuses_node` — `StudioIssue` → `focus_node`.
- `test_free_dialog_not_linked_to_quest` — повторно.

**`tests/test_desktop_full_coverage.py`:**

- `test_golden_warfare_roundtrip`, `test_relay_story_roundtrip`, `test_custom_npc_roundtrip` — уже есть; расширить проверкой UI-данных (`npc_card`/`squad_card`/`dialog`).
- `test_merge_chapters` — `MERGE-ID-001`, `MERGE-NS-001`.
- `test_free_dialog_roundtrip` — импорт/экспорт без потери.

**`tests/test_desktop_localization.py`:**

- `test_npc_name_en_preserved`, `test_map_titles_en_preserved`.

### 5.3.4.7. Команда и готовность

```powershell
python -m unittest tests\test_desktop_*.py tests\test_warfare_regression.py -v
```

Готово, если:

- все вкладки T2 работают; свободные диалоги не смешиваются с квестами;
- D1/D2 содержат все поля; `CustomNpc.faction` не hardcode;
- карта сюжета показывает квесты и связи; merge + `MergeValidator` работают;
- `.aqmproj` сохраняет новые ключи и старые файлы;
- `R2` ведёт к узлу; `find_phrase_reward_conflicts` виден;
- `test_warfare_regression` зелёный; `aqm/**` не изменён.

---

## Сводная последовательность (для диспетчера работ)

| Этап | Основной результат | Не трогает |
|---|---|---|
| 5.3.1 | полные данные графа + lossless compile/import | UI, codegen |
| 5.3.2 | детерминированный `.py`, палитра, `INFO_*` | холст, формы |
| 5.3.3 | карточки, списки, СКМ/зум/reset/auto-layout | free/map/merge |
| 5.3.4 | free dialogs, справочники, карта, merge, persistence | `aqm/**` |

**Общий критерий:** после каждого этапа `python -m unittest tests\test_desktop_*.py tests\test_warfare_regression.py -v` зелёный, а `python -m desktop_app` запускается без traceback.
