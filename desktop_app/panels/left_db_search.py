"""Левая нижняя зона: поиск по БД Anomaly и история запросов.

Публичный API:
    build(parent, state) -> dict[str, int]
    search_database(query, category, limit=30) -> list[dict]
    refresh_history(container, state, tags=None) -> None

Поиск работает по встроенной ``anomaly_db.sqlite`` через
:class:`aqm.db.repository.GameDatabase`; результаты можно добавлять в
Палитру проекта. Фракции собираются из полей ``faction`` таблиц NPC/отрядов.
"""

from __future__ import annotations

import re
from typing import Any

import dearpygui.dearpygui as dpg

from desktop_app.state import StudioState

#: Варианты комбобокса категорий.
CATEGORY_OPTIONS: tuple[str, ...] = (
    "Все",
    "Смарты",
    "NPC",
    "Отряды",
    "Предметы",
    "Фракции",
)

#: Соответствие категории UI типу сущности репозитория.
CATEGORY_ENTITY: dict[str, str | None] = {
    "Все": None,
    "Смарты": "smart",
    "NPC": "npc",
    "Отряды": "squad",
    "Предметы": "item",
    "Фракции": "faction",
}

#: Соответствие категории UI ключу Палитры.
CATEGORY_PALETTE: dict[str, str] = {
    "Смарты": "smarts",
    "NPC": "npcs",
    "Отряды": "squads",
    "Предметы": "items",
}

#: Русские названия локаций -> технические префиксы/имена БД.
LOCATION_SYNONYMS: dict[str, tuple[str, ...]] = {
    "кордон": ("escape", "esc_", "esc"),
    "свалка": ("garbage", "gar_", "gar"),
    "агропром": ("agroprom", "agr_", "agr"),
    "бар": ("bar_", "bar"),
    "янтарь": ("yantar", "yan_", "yan"),
    "тёмная долина": ("darkvalley", "val_", "val"),
    "темная долина": ("darkvalley", "val_", "val"),
    "армейские склады": ("military", "mil_", "mil"),
    "мёртвый город": ("deadcity", "cit_", "cit"),
    "мертвый город": ("deadcity", "cit_", "cit"),
    "радар": ("radar", "rad_", "rad"),
    "припять": ("pripyat", "pri_", "pri"),
    "затон": ("zaton", "zat_", "zat"),
    "юпитер": ("jupiter", "jup_", "jup"),
}

#: Таблицы БД для типов сущностей.
_TABLE_BY_ENTITY: dict[str, str] = {
    "npc": "npcs",
    "smart": "smarts",
    "item": "items",
    "squad": "squads",
}

#: Поля, по которым идёт регистронезависимый Python-поиск.
_SEARCH_FIELDS: tuple[str, ...] = (
    "id",
    "section",
    "name",
    "name_ru",
    "name_en",
    "location",
    "location_prefix",
    "faction",
    "alias",
    "aliases",
    "visual",
    "category",
    "npc_list",
    "role",
    "tier",
    "source_file",
)

#: Русские поисковые термины -> латинские токены из таблицы aliases.
QUERY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "оружие": ("weapon",),
    "автомат": ("avtomat",),
    "ак": ("ak",),
    "бинт": ("bint",),
    "кпк": ("kpk",),
    "пда": ("pda", "kpk"),
    "наёмники": ("naemnik", "naemniki"),
    "наемники": ("naemnik", "naemniki"),
    "наёмник": ("naemnik",),
    "наемник": ("naemnik",),
    "деревня новичков": (
        "derevnyanovichkov",
        "derevnya_novichkov",
    ),
    "новички": ("novichkov",),
    "аптечка": ("aptechka", "medkit"),
    "броня": ("armor", "bron"),
    "артефакт": ("artefact", "af_"),
}

#: Транслитерация русских запросов в латиницу для поиска по aliases.
_TRANSLIT = str.maketrans(
    {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e",
        "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k",
        "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
        "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
        "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "",
        "э": "e", "ю": "yu", "я": "ya", "і": "i", "ї": "yi", "є": "ye",
        "ґ": "g",
    }
)

_TOKEN_RE = re.compile(r"[0-9a-zа-яё]+")

#: Типы сущностей для обзора без запроса.
_BROWSE_TYPES: tuple[str, ...] = ("npc", "smart", "item", "squad")

_ERROR_COLOR = (240, 110, 110)
_OK_COLOR = (150, 220, 150)

#: Актуальное состояние и теги панели для железной привязки DPG-колбэков.
_ACTIVE_STATE: StudioState | None = None
_ACTIVE_TAGS: dict[str, Any] | None = None

#: Последние отрисованные строки результатов (для перерисовки кнопок).
_LAST_ROWS: list[dict[str, Any]] = []


def _make_success_theme() -> int:
    """Создаёт тему зелёной кнопки «Добавлено [OK]».

    Returns:
        int: Тег темы Dear PyGui.
    """
    with dpg.theme() as theme:
        with dpg.theme_component(dpg.mvButton):
            dpg.add_theme_color(dpg.mvThemeCol_Text, _OK_COLOR)
            dpg.add_theme_color(dpg.mvThemeCol_Button, (42, 78, 48))
            dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (52, 96, 58))
    return theme


def _resolve_state(
    tags: dict[str, Any], state: StudioState | None
) -> StudioState | None:
    """Возвращает актуальное состояние редактора для колбэка.

    Args:
        tags (dict[str, Any]): Теги панели (могут хранить ``_state``).
        state (StudioState | None): Переданное состояние.

    Returns:
        StudioState | None: Актуальный экземпляр состояния или ``None``.
    """
    if state is not None:
        return state
    candidate = _ACTIVE_STATE or tags.get("_state")
    return candidate if isinstance(candidate, StudioState) else None


def _palette_has(state: StudioState, category: str, item_id: str) -> bool:
    """Проверяет наличие объекта в Палитре.

    Args:
        state (StudioState): Состояние редактора.
        category (str): Ключ Палитры.
        item_id (str): ID объекта.

    Returns:
        bool: ``True``, если элемент уже добавлен.
    """
    if state is None:
        return False
    return any(
        str(entry.get("id") or "") == str(item_id)
        for entry in state.palette.get(category, [])
    )


def _open_database() -> Any:
    """Открывает встроенную базу аномалий.

    Returns:
        GameDatabase: Открытый контекстный менеджер базы.
    """
    from aqm import get_default_db_path
    from aqm.db.repository import GameDatabase

    return GameDatabase(get_default_db_path())


def _browse_assets(
    database: Any, entity_type: str | None, limit: int
) -> list[dict[str, Any]]:
    """Возвращает первые записи категории без поискового запроса.

    Args:
        database (GameDatabase): Открытая база.
        entity_type (str | None): ``npc``/``smart``/``item``/``squad`` или
            ``None`` — все типы.
        limit (int): Максимальное число записей.

    Returns:
        list[dict[str, Any]]: Строки таблиц с добавленным ``entity_type``.
    """
    tables = {
        "npc": "npcs",
        "smart": "smarts",
        "item": "items",
        "squad": "squads",
    }
    types = [entity_type] if entity_type else list(_BROWSE_TYPES)
    per_type = max(1, limit // len(types) + 1)
    rows: list[dict[str, Any]] = []
    for asset_type in types:
        table = tables.get(str(asset_type))
        if table is None:
            continue
        try:
            found = database._query(
                f"SELECT * FROM {table} ORDER BY id LIMIT ?", (per_type,)
            )
        except Exception:  # noqa: BLE001 - битая таблица не должна ронять UI
            continue
        for row in found:
            data = dict(row)
            data["entity_type"] = asset_type
            rows.append(data)
    return rows[:limit]


def _fetch_alias_map(
    database: Any,
) -> dict[tuple[str, str], list[str]]:
    """Читает все алиасы БД ``alias -> entity_type/entity_id``.

    Args:
        database (GameDatabase): Открытая база.

    Returns:
        dict[tuple[str, str], list[str]]: Алиасы по ключу
        ``(entity_type, entity_id)``.
    """
    mapping: dict[tuple[str, str], list[str]] = {}
    try:
        rows = database._query(
            "SELECT entity_type, entity_id, alias FROM aliases"
        )
    except Exception:  # noqa: BLE001 - таблица алиасов необязательна
        return mapping
    for row in rows:
        data = dict(row)
        key = (
            str(data.get("entity_type") or ""),
            str(data.get("entity_id") or ""),
        )
        alias = str(data.get("alias") or "").strip()
        if key[0] and key[1] and alias:
            mapping.setdefault(key, []).append(alias)
    return mapping


def _fetch_candidates(
    database: Any, entity_type: str | None
) -> list[dict[str, Any]]:
    """Читает кандидатов и все их алиасы из БД без SQL ``LIKE``.

    Args:
        database (GameDatabase): Открытая база.
        entity_type (str | None): Тип сущности или ``None`` — все типы.

    Returns:
        list[dict[str, Any]]: Строки таблиц с ``entity_type``, ``alias`` и
        ``aliases``.
    """
    types = [entity_type] if entity_type else list(_BROWSE_TYPES)
    alias_map = _fetch_alias_map(database)
    rows: list[dict[str, Any]] = []
    for asset_type in types:
        table = _TABLE_BY_ENTITY.get(str(asset_type))
        if table is None:
            continue
        try:
            found = database._query(f"SELECT * FROM {table} ORDER BY id")
        except Exception:  # noqa: BLE001 - битая таблица не должна ронять UI
            continue
        for row in found:
            data = dict(row)
            data["entity_type"] = asset_type
            aliases = alias_map.get(
                (str(asset_type), str(data.get("id") or "")), []
            )
            data["aliases"] = " ".join(aliases)
            data["alias"] = aliases[0] if aliases else None
            rows.append(data)
    return rows


def _location_tokens(query: str) -> tuple[str, ...]:
    """Возвращает технические токены локаций для русского запроса.

    Args:
        query (str): Запрос пользователя в нижнем регистре.

    Returns:
        tuple[str, ...]: Префиксы/имена локаций (``esc``, ``escape``, ...).
    """
    tokens: list[str] = []
    for title, variants in LOCATION_SYNONYMS.items():
        if title in query:
            for variant in variants:
                if variant not in tokens:
                    tokens.append(variant)
    return tuple(tokens)


def _compact(text: str) -> str:
    """Удаляет пробелы, дефисы, точки и подчёркивания для сравнения.

    Args:
        text (str): Исходная строка.

    Returns:
        str: Строка в нижнем регистре без разделителей.
    """
    return re.sub(r"[\s\-_.]+", "", str(text).casefold())


def _transliterate(text: str) -> str:
    """Транслитерирует русский запрос в латиницу для таблицы ``aliases``.

    Args:
        text (str): Русский или смешанный текст.

    Returns:
        str: Латиница в нижнем регистре.
    """
    return str(text).casefold().translate(_TRANSLIT)


def _query_variants(query: str) -> list[str]:
    """Возвращает варианты запроса: оригинал, транслит и синонимы.

    Args:
        query (str): Запрос пользователя.

    Returns:
        list[str]: Уникальные варианты для сравнения.
    """
    raw = query.casefold().strip()
    variants: list[str] = [raw, _transliterate(raw)]
    for title, extras in QUERY_SYNONYMS.items():
        if title in raw:
            variants.extend(extras)
    unique: list[str] = []
    for variant in variants:
        cleaned = variant.strip()
        if cleaned and cleaned not in unique:
            unique.append(cleaned)
    return unique


def _tokens(text: str) -> set[str]:
    """Разбивает текст на слова/токены для точных коротких совпадений.

    Args:
        text (str): Исходный текст.

    Returns:
        set[str]: Токены в нижнем регистре.
    """
    return set(_TOKEN_RE.findall(str(text).casefold()))


def _match_score(row: dict[str, Any], query: str) -> int:
    """Считает релевантность строки БД поисковому запросу.

    Ищет по всем полям, всем алиасам из ``aliases`` и русским синонимам;
    короткие запросы (``ак``) требуют точного токена, а не подстроки.

    Args:
        row (dict[str, Any]): Строка таблицы БД с алиасами.
        query (str): Поисковый запрос.

    Returns:
        int: Оценка совпадения; ``0`` — запись не подходит.
    """
    raw = query.casefold().strip()
    if not raw:
        return 1
    identifier = str(row.get("id") or "").casefold()
    alias_text = (
        f"{row.get('aliases') or ''} {row.get('alias') or ''}"
    ).casefold()
    field_text = " ".join(
        str(row.get(field) or "") for field in _SEARCH_FIELDS
    ).casefold()
    id_tokens = _tokens(identifier)
    alias_tokens = _tokens(alias_text)
    field_tokens = _tokens(field_text)
    compact_id = _compact(identifier)
    compact_alias = _compact(alias_text)
    compact_fields = _compact(field_text)
    best = 0
    for variant in _query_variants(raw):
        compact = _compact(variant)
        if not compact:
            continue
        if compact == compact_id:
            best = max(best, 120)
        if compact in id_tokens:
            best = max(best, 90)
        if compact in alias_tokens or variant in alias_tokens:
            best = max(best, 80)
        if len(compact) <= 2:
            if compact in field_tokens:
                best = max(best, 45)
            continue
        if variant in alias_text or compact in compact_alias:
            best = max(best, 60)
        if variant in field_text or compact in compact_fields:
            best = max(best, 35)
        variant_tokens = _tokens(variant)
        if len(variant_tokens) > 1 and variant_tokens <= (
            field_tokens | alias_tokens
        ):
            best = max(best, 45)
    location = str(row.get("location_prefix") or "").casefold()
    if any(token in location for token in _location_tokens(raw)):
        best = max(best, 20)
    return best


def _matches_query(row: dict[str, Any], query: str) -> bool:
    """Проверяет строку БД по всем полям, алиасам и синонимам.

    Args:
        row (dict[str, Any]): Строка таблицы БД.
        query (str): Поисковая подстрока.

    Returns:
        bool: ``True``, если запись релевантна запросу.
    """
    return _match_score(row, query) > 0


def _search_factions(
    database: Any, query: str, limit: int
) -> list[dict[str, Any]]:
    """Ищет фракции по ``npcs.faction`` и ``squads.faction``.

    Args:
        database (GameDatabase): Открытая база.
        query (str): Поисковая подстрока (может быть пустой).
        limit (int): Максимальное число записей.

    Returns:
        list[dict[str, Any]]: Строки ``{"id", "label", "description", ...}``.
    """
    sql = """
        SELECT faction AS id, 'npc' AS source, COUNT(*) AS total
        FROM npcs
        WHERE faction IS NOT NULL AND TRIM(faction) <> ''
        GROUP BY faction
        UNION ALL
        SELECT faction AS id, 'squad' AS source, COUNT(*) AS total
        FROM squads
        WHERE faction IS NOT NULL AND TRIM(faction) <> ''
        GROUP BY faction
        ORDER BY id
    """
    try:
        rows = database._query(sql)
    except Exception:  # noqa: BLE001
        return []
    needle = str(query or "").casefold().strip()
    merged: dict[str, dict[str, int]] = {}
    for row in rows:
        data = dict(row)
        faction = str(data.get("id") or "").strip()
        if not faction:
            continue
        if needle and needle not in faction.casefold():
            continue
        entry = merged.setdefault(faction, {"npc": 0, "squad": 0})
        entry[str(data.get("source"))] = int(data.get("total") or 0)
    results: list[dict[str, Any]] = []
    for faction, counts in merged.items():
        results.append(
            {
                "category": "factions",
                "entity_type": "faction",
                "id": faction,
                "label": faction,
                "description": (
                    f"Фракция · NPC: {counts.get('npc', 0)} · "
                    f"отряды: {counts.get('squad', 0)}"
                ),
            }
        )
    return results[:limit]


def _asset_result(row: dict[str, Any], entity_type: str) -> dict[str, Any]:
    """Преобразует строку БД в запись для таблицы результатов.

    Args:
        row (dict[str, Any]): Строка таблицы БД.
        entity_type (str): ``npc``/``smart``/``item``/``squad``.

    Returns:
        dict[str, Any]: Запись с ``category``, ``id``, ``label`` и
        ``description``.
    """
    item_id = str(row.get("id") or row.get("alias") or "").strip()
    name = str(row.get("name_ru") or "").strip()
    alias = str(row.get("alias") or "").strip()
    label = name or alias or item_id
    parts: list[str] = []
    if entity_type == "npc":
        parts = [
            name,
            str(row.get("faction") or ""),
            str(row.get("location_prefix") or ""),
            str(row.get("visual") or ""),
        ]
        palette_category = "npcs"
    elif entity_type == "smart":
        parts = [name, str(row.get("location_prefix") or "")]
        palette_category = "smarts"
    elif entity_type == "item":
        parts = [
            name,
            str(row.get("category") or ""),
            f"цена: {row.get('cost')}" if row.get("cost") else "",
        ]
        palette_category = "items"
    else:
        parts = [
            f"фракция: {row.get('faction') or '—'}",
            f"состав: {row.get('npc_list') or '—'}",
        ]
        palette_category = "squads"
    description = " · ".join(part for part in parts if part) or "—"
    return {
        "category": palette_category,
        "entity_type": entity_type,
        "id": item_id,
        "label": label,
        "description": description,
        "alias": alias or None,
        "location": str(row.get("location_prefix") or "") or None,
    }


def search_database(
    query: str,
    category: str = "Все",
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Ищет записи во встроенной базе Anomaly по категории.

    Args:
        query (str): Подстрока; пустая строка — первые записи категории.
        category (str): Вариант из :data:`CATEGORY_OPTIONS`.
        limit (int): Максимальное число результатов.

    Returns:
        list[dict[str, Any]]: Результаты с полями ``category``, ``id``,
        ``label`` и ``description``.
    """
    normalized_category = (
        category if category in CATEGORY_OPTIONS else "Все"
    )
    entity_type = CATEGORY_ENTITY[normalized_category]
    text = str(query or "").strip()
    try:
        with _open_database() as database:
            if entity_type == "faction":
                return _search_factions(database, text, limit)
            if text:
                candidates = _fetch_candidates(database, entity_type)
                scored = [
                    (_match_score(row, text), row)
                    for row in candidates
                ]
                scored = [
                    (score, row) for score, row in scored if score > 0
                ]
                scored.sort(
                    key=lambda item: (
                        -item[0],
                        str(item[1].get("id") or ""),
                    )
                )
                rows = [row for _, row in scored]
            else:
                rows = _browse_assets(database, entity_type, limit)
            results = [
                _asset_result(dict(row), str(row.get("entity_type") or ""))
                for row in rows
                if row
            ]
            return results[:limit]
    except Exception:  # noqa: BLE001 - поиск не должен ронять интерфейс
        return []


def build(
    parent: int | str,
    state: StudioState,
) -> dict[str, int]:
    """Строит вкладки поиска по БД и истории.

    Args:
        parent (int | str): Контейнер левой нижней зоны.
        state (StudioState): Состояние редактора.

    Returns:
        dict[str, int]: Теги виджетов панели.
    """
    tags: dict[str, int] = {}
    global _ACTIVE_STATE, _ACTIVE_TAGS
    _ACTIVE_STATE = state
    _ACTIVE_TAGS = tags
    tags["_state"] = state
    tags["success_theme"] = _make_success_theme()
    with dpg.tab_bar(parent=parent) as tab_bar:
        tags["tab_bar"] = tab_bar
        with dpg.tab(label="Поиск по БД"):
            with dpg.group(horizontal=True):
                tags["category_combo"] = dpg.add_combo(
                    list(CATEGORY_OPTIONS),
                    default_value="Все",
                    width=130,
                    callback=lambda *_: _on_search(state, tags),
                )
                tags["search_input"] = dpg.add_input_text(
                    hint="Имя, секция или ID...",
                    width=-1,
                    on_enter=True,
                    callback=lambda *_: _on_search(state, tags),
                )
            dpg.add_button(
                label="Найти",
                width=-1,
                callback=lambda: _on_search(state, tags),
            )
            tags["status_text"] = dpg.add_text(
                "Введите запрос (например: кордон, волк, пда) и нажмите Найти",
                color=(150, 150, 150),
                wrap=320,
            )
            with dpg.child_window(
                tag="db_results_scroll",
                width=-1,
                height=-1,
                border=False,
            ):
                with dpg.table(
                    header_row=True,
                    policy=dpg.mvTable_SizingStretchProp,
                    row_background=True,
                    borders_innerH=True,
                    borders_innerV=True,
                    scrollY=True,
                    width=-1,
                    height=-1,
                ) as results_table:
                    tags["results_table"] = results_table
                    dpg.add_table_column(
                        label="ID / Секция",
                        width_stretch=True,
                        init_width_or_weight=1.5,
                    )
                    dpg.add_table_column(
                        label="Описание / Локация / Visual",
                        width_stretch=True,
                        init_width_or_weight=2.2,
                    )
                    dpg.add_table_column(
                        label="Действие",
                        width_fixed=True,
                        init_width_or_weight=150,
                    )
                _render_results(tags, state, [])
        with dpg.tab(label="История поиска"):
            tags["history_container"] = dpg.add_child_window(
                height=-1, width=-1
            )
            refresh_history(tags["history_container"], state, tags)
    return tags


def _set_status(tags: dict[str, int], text: str, ok: bool = True) -> None:
    """Показывает статус операции поиска/палитры.

    Args:
        tags (dict[str, int]): Теги панели.
        text (str): Текст статуса.
        ok (bool): Успешная операция (зелёный) или ошибка (красный).
    """
    tag = tags.get("status_text")
    if tag and dpg.does_item_exist(tag):
        dpg.set_value(tag, text)
        dpg.configure_item(tag, color=_OK_COLOR if ok else _ERROR_COLOR)


def _run_search(
    state: StudioState | None = None,
    tags: dict[str, Any] | None = None,
) -> None:
    """Выполняет поиск по текущим значениям фильтров.

    Args:
        state (StudioState | None): Состояние редактора.
        tags (dict[str, Any] | None): Теги панели.
    """
    tags = tags or _ACTIVE_TAGS
    state = _resolve_state(tags or {}, state)
    if state is None or tags is None:
        return
    query = str(dpg.get_value(tags["search_input"]) or "").strip()
    category = str(dpg.get_value(tags["category_combo"]) or "Все")
    rows = search_database(query, category, limit=30)
    _render_results(tags, state, rows)
    if query:
        state.record_search(query, category)
    if rows:
        _set_status(tags, f"Найдено записей: {len(rows)}.")
    else:
        _set_status(
            tags,
            "Ничего не найдено. Измените запрос или категорию.",
            ok=False,
        )


def _on_search(
    state: StudioState | None = None,
    tags: dict[str, Any] | None = None,
) -> None:
    """Обработчик кнопки «Найти»/Enter (обёртка над ``_run_search``).

    Args:
        state (StudioState | None): Состояние редактора.
        tags (dict[str, Any] | None): Теги панели.
    """
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS
    _run_search(state, tags)


def _render_results(
    tags: dict[str, int],
    state: StudioState,
    rows: list[dict[str, Any]],
) -> None:
    """Перерисовывает таблицу результатов.

    Args:
        tags (dict[str, int]): Теги панели.
        state (StudioState): Состояние редактора.
        rows (list[dict[str, Any]]): Найденные записи.
    """
    state = _resolve_state(tags, state)
    global _LAST_ROWS
    _LAST_ROWS = [dict(row) for row in rows]
    table = tags.get("results_table")
    if not table or not dpg.does_item_exist(table):
        return
    dpg.delete_item(table, children_only=True)
    dpg.add_table_column(
        label="ID / Секция",
        parent=table,
        width_stretch=True,
        init_width_or_weight=1.5,
    )
    dpg.add_table_column(
        label="Описание / Локация / Visual",
        parent=table,
        width_stretch=True,
        init_width_or_weight=2.2,
    )
    dpg.add_table_column(
        label="Действие",
        parent=table,
        width_fixed=True,
        init_width_or_weight=150,
    )
    if not rows:
        with dpg.table_row(parent=table):
            dpg.add_text("—")
            dpg.add_text("Введите запрос и нажмите «Найти».")
            dpg.add_text("—")
        return
    for row in rows:
        with dpg.table_row(parent=table):
            dpg.add_text(str(row.get("id") or "—"))
            dpg.add_text(str(row.get("description") or "—"), wrap=190)
            category = str(row.get("category") or "")
            item_id = str(row.get("id") or "")
            label = str(row.get("label") or item_id)
            if category == "factions":
                dpg.add_button(
                    label="Копировать",
                    callback=lambda _s, _a, value=row.get("id"): (
                        dpg.set_clipboard_text(str(value))
                    ),
                )
            elif category in CATEGORY_PALETTE.values():
                present = _palette_has(state, category, item_id)
                button = dpg.add_button(
                    label="В палитре [OK]" if present else "+ Палитра",
                    user_data=(category, item_id, label),
                    callback=_on_palette_button,
                )
                if present:
                    dpg.bind_item_theme(button, tags["success_theme"])
            else:
                dpg.add_text("—")


def _on_palette_button(
    sender: int | str, app_data: Any, user_data: Any
) -> None:
    """Реальный DPG-колбэк кнопки «+ Палитра».

    Dear PyGui вызывает ``callback(sender, app_data, user_data)``; данные
    берутся только из ``user_data``, а состояние — из модульной привязки.

    Args:
        sender (int | str): Тег кнопки.
        app_data (Any): Данные Dear PyGui (не используются).
        user_data (Any): Кортеж ``(category, item_id, label)``.
    """
    if not isinstance(user_data, (tuple, list)) or len(user_data) < 3:
        return
    category, item_id, label = user_data[:3]
    _handle_add_to_palette(
        sender,
        _ACTIVE_STATE,
        _ACTIVE_TAGS,
        str(category),
        str(item_id),
        str(label),
    )


def _update_code_tab(state: StudioState) -> None:
    """Перегенерирует код и обновляет поле «Код (.py)».

    Args:
        state (StudioState): Состояние редактора.
    """
    code = state.refresh_code()
    code_tag = "studio_code_input"
    try:
        from desktop_app.panels.center_canvas import CODE_INPUT_TAG

        code_tag = CODE_INPUT_TAG
    except Exception:  # noqa: BLE001 - панель кода может быть не подключена
        pass
    if dpg.does_item_exist(code_tag):
        dpg.set_value(code_tag, code)


def _handle_add_to_palette(
    sender: int | str,
    state: StudioState | None = None,
    tags: dict[str, Any] | None = None,
    category: str = "",
    item_id: str = "",
    label: str = "",
) -> None:
    """Добавляет объект в Палитру и даёт визуальный отклик на кнопке.

    Args:
        sender (int | str): Тег нажатой кнопки.
        state (StudioState | None): Состояние редактора.
        tags (dict[str, Any] | None): Теги панели поиска.
        category (str): Ключ Палитры.
        item_id (str): ID объекта.
        label (str): Название объекта.
    """
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS or {}
    if state is None:
        return
    added = state.add_to_palette(category, item_id, label)
    from desktop_app.panels import left_tools

    left_tools.refresh_palette_ui(state, tags)
    _update_code_tab(state)
    theme_tag = tags.get("success_theme")
    if dpg.does_item_exist(sender):
        dpg.configure_item(
            sender, label="Добавлено [OK]" if added else "В палитре [OK]"
        )
        if theme_tag:
            dpg.bind_item_theme(sender, theme_tag)
    if added:
        _set_status(tags, f"Добавлено в Палитру: {item_id}")
    else:
        _set_status(tags, "Элемент уже есть в Палитре.", ok=False)
    search_input = tags.get("search_input")
    category_combo = tags.get("category_combo")
    if (
        search_input
        and category_combo
        and dpg.does_item_exist(search_input)
        and dpg.does_item_exist(category_combo)
    ):
        state.record_search(
            str(dpg.get_value(search_input) or "").strip(),
            str(dpg.get_value(category_combo) or "Все"),
            item_id,
            label,
        )


def _add_result_to_palette(
    state: StudioState,
    tags: dict[str, int],
    row: dict[str, Any],
) -> None:
    """Добавляет строку результата в Палитру (совместимый API).

    Args:
        state (StudioState): Состояние редактора.
        tags (dict[str, int]): Теги панели.
        row (dict[str, Any]): Запись результата поиска.
    """
    if state is None:
        return
    category = str(row.get("category") or "")
    item_id = str(row.get("id") or "")
    added = state.add_to_palette(
        category, item_id, str(row.get("label") or item_id)
    )
    from desktop_app.panels import left_tools

    left_tools.refresh_palette_ui(state, tags)
    _update_code_tab(state)
    if added:
        _set_status(tags, f"Добавлено в Палитру: {item_id}")
    else:
        _set_status(tags, "Элемент уже есть в Палитре.", ok=False)
    state.record_search(
        str(dpg.get_value(tags["search_input"]) or "").strip(),
        str(dpg.get_value(tags["category_combo"]) or "Все"),
        item_id,
        str(row.get("label") or item_id),
    )


def refresh_after_palette_change(
    state: StudioState | None = None,
) -> None:
    """Синхронизирует кнопки поиска/истории после изменения Палитры.

    Args:
        state (StudioState | None): Состояние редактора; ``None`` — активное.
    """
    state = state or _ACTIVE_STATE
    tags = _ACTIVE_TAGS
    if state is None or tags is None:
        return
    results_tag = tags.get("results_table")
    if results_tag and dpg.does_item_exist(results_tag):
        _render_results(tags, state, _LAST_ROWS)
    container = tags.get("history_container")
    if container and dpg.does_item_exist(container):
        refresh_history(container, state, tags)


def refresh_history(
    container: int | str,
    state: StudioState | None = None,
    tags: dict[str, Any] | None = None,
) -> None:
    """Перерисовывает историю поиска с кнопками «+ Палитра».

    Args:
        container (int | str): Контейнер истории.
        state (StudioState): Состояние редактора.
        tags (dict[str, int] | None): Теги поисковой панели.
    """
    state = state or _ACTIVE_STATE
    tags = tags or _ACTIVE_TAGS
    if state is None:
        return
    if not dpg.does_item_exist(container):
        return
    dpg.delete_item(container, children_only=True)
    history = getattr(state, "search_history", [])
    if not history:
        dpg.add_text(
            "История поиска пуста.",
            parent=container,
            color=(140, 140, 140),
        )
        return
    for index, entry in enumerate(history):
        if not isinstance(entry, dict):
            continue
        query = str(entry.get("query") or "")
        category = str(entry.get("category") or "Все")
        item_id = entry.get("item_id")
        item_label = entry.get("item_label")
        with dpg.group(parent=container):
            dpg.add_text(f"{query or '(обзор)'} · {category}", wrap=310)
            if item_id:
                dpg.add_text(
                    f"→ {item_label or item_id}",
                    color=(150, 190, 240),
                    wrap=310,
                )
            if item_id and CATEGORY_PALETTE.get(category) and tags:
                palette_category = CATEGORY_PALETTE[category]
                present = _palette_has(
                    state, palette_category, str(item_id)
                )
                button = dpg.add_button(
                    label="В палитре [OK]" if present else "+ Палитра",
                    small=True,
                    user_data=(
                        palette_category,
                        str(item_id),
                        str(item_label or item_id),
                    ),
                    callback=_on_palette_button,
                )
                if present:
                    dpg.bind_item_theme(button, tags["success_theme"])
            if index < len(history) - 1:
                dpg.add_separator()
