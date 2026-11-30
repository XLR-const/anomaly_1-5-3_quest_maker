"""Состояние редактора Anomaly Quest Studio.

``StudioState`` — единственный источник истины для панелей: проект, палитра,
позиции узлов, актуальный Python-код, замечания валидации и лог сборки.

Валидация и сборка **никогда** не запускаются автоматически: только методы
:meth:`StudioState.run_validation` и :meth:`StudioState.run_build`, которые
вызываются из кнопок правой панели.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aqm import (
    CustomNpc,
    CustomSquad,
    Dialog,
    ModBuilder,
    ModProject,
    Phrase,
    Quest,
    Stage,
)

from desktop_app.codegen import (
    PALETTE_CATEGORIES,
    default_palette,
    generate_python_script,
    normalize_palette,
)
from desktop_app.graph_model import (
    NODE_DEFAULTS,
    NODE_DIALOG,
    NODE_FREE_DIALOG,
    NODE_PHRASE,
    NODE_QUEST_ROOT,
    NODE_STAGE,
    NODE_TYPES,
    PIN_IN_PREV,
    PIN_OUT_DIALOGS,
    PIN_OUT_NEXT,
    PIN_OUT_STAGES,
    ROLE_TAKE,
    apply_graph_to_project,
    auto_layout_graph,
    collect_info_portions,
    dialog_node,
    empty_graph,
    graphs_from_project,
    next_link_id,
    next_node_id,
    normalize_quest_graphs,
    phrase_node,
    root_node,
    stage_node,
)
from desktop_app.project_io import normalize_node_positions

logger = logging.getLogger("desktop_app.state")

#: Подписи вкладок верхней панели (T2).
MAP_TAB = "Карта всего сюжета"
FREE_TAB = "Свободные диалоги"
REF_TAB = "Справочники"
MERGE_TAB = "Главы и слияние"
CODE_TAB = "Код (.py)"
NEW_QUEST_TAB = "+ Новый квест"
PROJECT_SETTINGS_TAB = "Свойства проекта"

#: Подсказки по префиксам кодов валидатора.
_HINT_BY_PREFIX: tuple[tuple[str, str], ...] = (
    (
        "CAT-",
        "Проверьте алиас/секцию в базе данных и выберите значение из палитры.",
    ),
    (
        "GRAPH-",
        "Проверьте нумерацию этапов, ссылки next_phrases и связи quest/dialog.",
    ),
    (
        "REF-",
        "Ссылка указывает на отсутствующий объект: создайте его или исправьте ID.",
    ),
    (
        "LTX-",
        "Проверьте поля, которые попадают в tm_<mod>.ltx (этапы, награды, condlist).",
    ),
    (
        "XML-",
        "Проверьте диалоги и фразы: стартовая фраза id=0 обязательна.",
    ),
    (
        "LUA-",
        "Проверьте действия: для Lua-эффекта нужны корректные алиасы.",
    ),
)


@dataclass
class StudioIssue:
    """Одно замечание валидации, пригодное для таблицы панели.

    Attributes:
        severity (str): ``error``, ``warning`` или ``info``.
        code (str): Код проверки (например, ``GRAPH-STAGE-002``).
        target_id (str): Объект, к которому относится замечание.
        message (str): Текст замечания.
        hint (str): Короткая подсказка, как исправить.
    """

    severity: str
    code: str
    target_id: str
    message: str
    hint: str = ""

    def as_dict(self) -> dict[str, str]:
        """Возвращает замечание как словарь.

        Returns:
            dict[str, str]: Поля замечания.
        """
        return {
            "severity": self.severity,
            "code": self.code,
            "target_id": self.target_id,
            "message": self.message,
            "hint": self.hint,
        }


class _BuildLogCollector(logging.Handler):
    """Копирует сообщения логгера ``aqm`` в лог сборки редактора."""

    def __init__(self, owner: "StudioState") -> None:
        """Создаёт обработчик, привязанный к состоянию редактора.

        Args:
            owner (StudioState): Владелец лога сборки.
        """
        super().__init__(level=logging.INFO)
        self.owner = owner

    def emit(self, record: logging.LogRecord) -> None:
        """Добавляет отформатированное сообщение в ``build_log``.

        Args:
            record (logging.LogRecord): Запись логгера.
        """
        try:
            self.owner._append_log(record.getMessage())
        except Exception:  # noqa: BLE001 - лог не должен ломать сборку
            pass


def _hint_for(code: str) -> str:
    """Подбирает подсказку по коду замечания.

    Args:
        code (str): Код проверки.

    Returns:
        str: Подсказка для пользователя.
    """
    upper = str(code).upper()
    for prefix, hint in _HINT_BY_PREFIX:
        if upper.startswith(prefix):
            return hint
    return "Откройте детали замечания и исправьте данные проекта."


class StudioState:
    """Состояние визуального редактора и операции над проектом.

    Attributes:
        project (ModProject): Текущая модель проекта.
        palette (dict[str, list[dict[str, Any]]]): Палитра из четырёх
            категорий с записями ``{"id", "label", "is_custom"}``.
        search_history (list[dict[str, Any]]): Последние 25 поисков.
        node_positions (dict[str, dict[str, float]]): Координаты узлов графа.
        live_python_code (str): Актуальный сгенерированный Python-скрипт.
        issues (list[StudioIssue]): Результат последней валидации.
        build_log (str): Лог последней сборки.
        active_tab (str): Активная вкладка верхней панели.
        settings (dict[str, Any]): Настройки мода (name/mod_slug/author).
        output_dir (str): Каталог сборки.
        project_path (Path | None): Путь открытого ``.aqmproj``.
    """

    def __init__(
        self,
        project: ModProject | None = None,
        palette: dict[str, Any] | None = None,
        node_positions: dict[str, Any] | None = None,
        output_dir: str | Path = "output",
        search_history: list[dict[str, Any]] | None = None,
        quest_graphs: dict[str, Any] | None = None,
        info_portions: list[str] | None = None,
        free_dialog_ids: set[str] | list[str] | None = None,
        auto_en: bool = True,
        chapter_sources: list[dict[str, Any]] | None = None,
    ) -> None:
        """Создаёт состояние с новым или переданным проектом.

        Args:
            project (ModProject | None): Исходный проект; ``None`` — пустой
                «Новый проект».
            palette (dict[str, Any] | None): Палитра; ``None`` — из проекта.
            node_positions (dict[str, Any] | None): Позиции узлов.
            output_dir (str | Path): Каталог сборки мода.
            search_history (list[dict[str, Any]] | None): История поиска.
            quest_graphs (dict[str, Any] | None): Графы холста по квестам.
            info_portions (list[str] | None): Инфопоршни проекта.
            free_dialog_ids (set[str] | list[str] | None): ID свободных
                диалогов, не входящих в ``Quest.dialog_ids``.
            auto_en (bool): Автозаполнение пустых EN из RU.
            chapter_sources (list[dict[str, Any]] | None): Главы для слияния.
        """
        self.project: ModProject = project or ModProject(name="Новый проект")
        self.auto_en: bool = bool(auto_en)
        self.free_dialog_ids: set[str] = {
            str(item)
            for item in (free_dialog_ids or [])
            if str(item).strip()
        }
        if not self.free_dialog_ids:
            self.free_dialog_ids = {
                str(key)
                for key, dialog in self.project.dialogs.items()
                if dialog.task_id is None
            }
        self.palette: dict[str, list[dict[str, Any]]] = (
            normalize_palette(palette)
            if palette is not None
            else default_palette(self.project)
        )
        self.search_history: list[dict[str, Any]] = [
            dict(entry)
            for entry in (search_history or [])
            if isinstance(entry, dict)
        ][:25]
        self.node_positions: dict[str, dict[str, float]] = (
            normalize_node_positions(node_positions)
        )
        self.quest_graphs: dict[str, dict[str, Any]] = (
            normalize_quest_graphs(quest_graphs)
            if quest_graphs is not None
            else graphs_from_project(self.project)
        )
        for quest_id in self.project.quests:
            self.quest_graphs.setdefault(quest_id, empty_graph())
        self.info_portions: list[str] = (
            self._normalize_infos(info_portions)
            if info_portions is not None
            else collect_info_portions(self.project)
        )
        self.chapter_sources: list[dict[str, Any]] = [
            dict(item) for item in (chapter_sources or []) if isinstance(item, dict)
        ]
        self.project_extra: dict[str, Any] = {}
        self._chapter_projects: list[ModProject] = []
        self.merge_issues: list[StudioIssue] = []
        self.merged_project: ModProject | None = None
        self.graph_revision: int = 0
        self.canvas_revision: int = 0
        self.view_revision: int = 0
        self.selection: set[str] = set()
        self.selected_node_id: str | None = None
        self.focus_node_id: str | None = None
        self.live_python_code: str = ""
        self.issues: list[StudioIssue] = []
        self.build_log: str = ""
        self.active_tab: str = "Карта всего сюжета"
        self.active_quest: str | None = (
            next(iter(self.project.quests), None)
        )
        self.settings: dict[str, Any] = {
            "name": self.project.name,
            "mod_slug": str(
                getattr(self.project, "mod_slug", "") or ""
            ),
            "author": str(getattr(self.project, "author", "") or ""),
            "required_mods": list(
                getattr(self.project, "required_mods", []) or []
            ),
        }
        self.output_dir: Path = Path(output_dir)
        self.project_path: Path | None = None
        self.tab_tags: dict[str, int] = {}
        self._listeners: list[Callable[[], None]] = []
        self._build_running = False
        self.refresh_code()

    # ------------------------------------------------------------------
    # Подписка панелей
    # ------------------------------------------------------------------

    def subscribe(self, callback: Callable[[], None]) -> None:
        """Подписывает панель на изменения состояния.

        Args:
            callback (Callable[[], None]): Функция обновления панели.
        """
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[], None]) -> None:
        """Отписывает ранее добавленный callback.

        Args:
            callback (Callable[[], None]): Функция обновления панели.
        """
        if callback in self._listeners:
            self._listeners.remove(callback)

    def notify(self) -> None:
        """Уведомляет всех подписчиков о новом состоянии."""
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001 - панель не должна ронять UI
                logger.exception("Ошибка обновления панели редактора.")

    # ------------------------------------------------------------------
    # Код, палитра, модель
    # ------------------------------------------------------------------

    def refresh_code(self) -> str:
        """Полностью перегенерирует ``live_python_code`` и уведомляет UI.

        Returns:
            str: Актуальный Python-скрипт проекта.
        """
        if self.auto_en:
            self.normalize_localization()
        self.live_python_code = generate_python_script(
            self.project,
            self.palette,
            self.info_portions,
        )
        self.notify()
        return self.live_python_code

    @staticmethod
    def _normalize_infos(values: list[str] | None) -> list[str]:
        """Нормализует список инфопоршней.

        Args:
            values (list[str] | None): Сырые имена.

        Returns:
            list[str]: Уникальные непустые имена.
        """
        result: list[str] = []
        for value in values or []:
            name = str(value or "").strip()
            if name and name not in result:
                result.append(name)
        return result

    def add_info_portion(self, name: str) -> bool:
        """Добавляет инфопоршень в общий список проекта.

        Args:
            name (str): Имя поршня.

        Returns:
            bool: ``True``, если имя добавлено.
        """
        value = str(name or "").strip()
        if not value or value in self.info_portions:
            return False
        self.info_portions.append(value)
        self.refresh_code()
        return True

    def remove_info_portion(self, name: str) -> bool:
        """Удаляет инфопоршень из списка проекта.

        Args:
            name (str): Имя поршня.

        Returns:
            bool: ``True``, если имя удалено.
        """
        value = str(name or "").strip()
        if value not in self.info_portions:
            return False
        self.info_portions = [
            item for item in self.info_portions if item != value
        ]
        self.refresh_code()
        return True

    def set_palette(self, palette: dict[str, Any] | None) -> None:
        """Заменяет палитру и перегенерирует скрипт.

        Args:
            palette (dict[str, Any] | None): Новая палитра.
        """
        self.palette = normalize_palette(palette)
        self.refresh_code()

    def set_palette_category(
        self, category: str, values: list[Any]
    ) -> None:
        """Обновляет одну категорию палитры и перегенерирует скрипт.

        Args:
            category (str): Имя категории.
            values (list[Any]): Новые значения категории.
        """
        palette = normalize_palette(self.palette)
        palette[category] = normalize_palette({category: values})[category]
        self.palette = palette
        self.refresh_code()

    def _palette_add(
        self,
        category: str,
        item_id: str,
        label: str = "",
        is_custom: bool = False,
    ) -> bool:
        """Добавляет запись в палитру без перегенерации кода.

        Args:
            category (str): ``smarts``, ``npcs``, ``squads`` или ``items``.
            item_id (str): ID/секция/алиас записи.
            label (str): Человекочитаемое название.
            is_custom (bool): Признак кастомного объекта проекта.

        Returns:
            bool: ``True``, если запись добавлена.
        """
        if category not in PALETTE_CATEGORIES:
            return False
        identifier = str(item_id or "").strip()
        if not identifier:
            return False
        entries = self.palette.setdefault(category, [])
        if any(entry.get("id") == identifier for entry in entries):
            return False
        entries.append(
            {
                "id": identifier,
                "label": str(label or identifier).strip() or identifier,
                "is_custom": bool(is_custom),
            }
        )
        return True

    def add_to_palette(
        self,
        category: str,
        item_id: str,
        label: str = "",
        is_custom: bool = False,
    ) -> bool:
        """Добавляет уникальный элемент в палитру и обновляет код.

        Args:
            category (str): ``smarts``, ``npcs``, ``squads`` или ``items``.
            item_id (str): ID/секция/алиас записи.
            label (str): Человекочитаемое название.
            is_custom (bool): Признак кастомного объекта проекта.

        Returns:
            bool: ``True``, если запись добавлена; ``False`` при дубликате
            или неизвестной категории.
        """
        if not self._palette_add(category, item_id, label, is_custom):
            return False
        self.refresh_code()
        return True

    def remove_from_palette(self, category: str, item_id: str) -> bool:
        """Удаляет элемент из палитры и обновляет код.

        Args:
            category (str): Категория палитры.
            item_id (str): ID удаляемой записи.

        Returns:
            bool: ``True``, если запись удалена.
        """
        if category not in PALETTE_CATEGORIES:
            return False
        entries = self.palette.get(category) or []
        remaining = [
            entry
            for entry in entries
            if entry.get("id") != str(item_id)
        ]
        if len(remaining) == len(entries):
            return False
        self.palette[category] = remaining
        self.refresh_code()
        return True

    def record_search(
        self,
        query: str,
        category: str,
        item_id: str | None = None,
        item_label: str | None = None,
    ) -> None:
        """Записывает поиск в историю (последние 25 записей).

        Args:
            query (str): Поисковая строка.
            category (str): Выбранная категория.
            item_id (str | None): ID объекта, если запись привязана к БД.
            item_label (str | None): Название объекта.
        """
        self.search_history.insert(
            0,
            {
                "query": str(query or ""),
                "category": str(category or "Все"),
                "item_id": str(item_id) if item_id else None,
                "item_label": str(item_label) if item_label else None,
            },
        )
        del self.search_history[25:]
        self.notify()

    def create_custom_npc(self, npc: CustomNpc) -> None:
        """Добавляет ``CustomNpc`` в проект и палитру ``npcs``.

        Args:
            npc (CustomNpc): Валидная модель NPC.

        Raises:
            ValueError: Если NPC с таким ID уже существует.
        """
        if npc.id in self.project.npcs:
            raise ValueError(f"NPC '{npc.id}' уже существует.")
        self.project.npcs[npc.id] = npc
        self._palette_add(
            "npcs",
            npc.id,
            npc.name_ru or npc.name_en or npc.id,
            is_custom=True,
        )
        self.refresh_code()

    def create_custom_squad(self, squad: CustomSquad) -> None:
        """Добавляет ``CustomSquad`` в проект и палитру ``squads``.

        Args:
            squad (CustomSquad): Валидная модель отряда.

        Raises:
            ValueError: Если отряд с таким ID уже существует.
        """
        if squad.id in self.project.squads:
            raise ValueError(f"Отряд '{squad.id}' уже существует.")
        self.project.squads[squad.id] = squad
        self._palette_add(
            "squads",
            squad.id,
            squad.id,
            is_custom=True,
        )
        self.refresh_code()

    def set_project(
        self,
        project: ModProject,
        palette: dict[str, Any] | None = None,
        node_positions: dict[str, Any] | None = None,
        settings: dict[str, Any] | None = None,
        project_path: str | Path | None = None,
        search_history: list[dict[str, Any]] | None = None,
        quest_graphs: dict[str, Any] | None = None,
        info_portions: list[str] | None = None,
        free_dialog_ids: set[str] | list[str] | None = None,
        auto_en: bool | None = None,
        auto_layout: bool = False,
        chapter_sources: list[dict[str, Any]] | None = None,
        project_extra: dict[str, Any] | None = None,
    ) -> None:
        """Загружает новый проект в редактор.

        Args:
            project (ModProject): Новый проект.
            palette (dict[str, Any] | None): Палитра; ``None`` — из проекта.
            node_positions (dict[str, Any] | None): Позиции узлов.
            settings (dict[str, Any] | None): Настройки мода.
            project_path (str | Path | None): Путь к ``.aqmproj``.
            search_history (list[dict[str, Any]] | None): История поиска.
            quest_graphs (dict[str, Any] | None): Графы холста по квестам.
            info_portions (list[str] | None): Инфопоршни проекта.
            free_dialog_ids (set[str] | list[str] | None): ID свободных
                диалогов.
            auto_en (bool | None): Автозаполнение пустых EN из RU.
            auto_layout (bool): Разложить импортированные ``.py``-графы.
            chapter_sources (list[dict[str, Any]] | None): Главы слияния.
            project_extra (dict[str, Any] | None): Неизвестные ключи файла.
        """
        self.project = project
        self.project_extra = dict(project_extra or {})
        self.chapter_sources = [
            dict(item) for item in (chapter_sources or []) if isinstance(item, dict)
        ]
        self._chapter_projects = []
        self.merge_issues = []
        self.merged_project = None
        self.auto_en = bool(self.auto_en if auto_en is None else auto_en)
        if free_dialog_ids is None:
            self.free_dialog_ids = {
                str(key)
                for key, dialog in project.dialogs.items()
                if dialog.task_id is None
            }
        else:
            self.free_dialog_ids = {
                str(item)
                for item in free_dialog_ids
                if str(item).strip()
            }
        self.palette = (
            normalize_palette(palette)
            if palette is not None
            else default_palette(project)
        )
        self.search_history = [
            dict(entry)
            for entry in (search_history or [])
            if isinstance(entry, dict)
        ][:25]
        self.node_positions = normalize_node_positions(node_positions)
        self.quest_graphs = (
            normalize_quest_graphs(quest_graphs)
            if quest_graphs is not None
            else graphs_from_project(project)
        )
        for quest_id in project.quests:
            self.quest_graphs.setdefault(quest_id, empty_graph())
        self.info_portions = (
            self._normalize_infos(info_portions)
            if info_portions is not None
            else collect_info_portions(project)
        )
        self.graph_revision += 1
        self.settings = {
            "name": project.name,
            "mod_slug": str(getattr(project, "mod_slug", "") or ""),
            "author": str(getattr(project, "author", "") or ""),
            "required_mods": list(
                getattr(project, "required_mods", []) or []
            ),
        }
        if settings:
            self.settings.update(settings)
            self.settings["name"] = project.name
            self.project.required_mods = [
                str(item)
                for item in (self.settings.get("required_mods") or [])
                if str(item).strip()
            ]
        self.active_quest = next(iter(project.quests), None)
        self.active_tab = "Карта всего сюжета"
        self.project_path = (
            Path(project_path) if project_path is not None else None
        )
        self.issues = []
        self.build_log = ""
        if auto_layout:
            self.auto_layout_all()
        self.refresh_code()

    def new_project(self) -> ModProject:
        """Создаёт пустой проект и сбрасывает состояние редактора.

        Returns:
            ModProject: Новый проект.
        """
        project = ModProject(name="Новый проект")
        self.set_project(project, project_path=None)
        return project

    def set_setting(self, key: str, value: Any) -> None:
        """Меняет настройку мода.

        Для ключа ``name`` имя проекта обновляется и код перегенерируется.

        Args:
            key (str): ``name``, ``mod_slug``, ``author`` или
                ``required_mods``.
            value (Any): Новое значение.
        """
        self.set_project_settings(key, value)

    def set_project_settings(self, key: str, value: Any) -> None:
        """Применяет настройку проекта и перегенерирует Python-код.

        ``mod_slug``/``author`` сохраняются как дополнительные поля модели
        (``model_extra``); ``required_mods`` — штатный список модели.

        Args:
            key (str): Имя настройки.
            value (Any): Новое значение.
        """
        if key == "required_mods":
            required = [
                str(item).strip()
                for item in (value or [])
                if str(item).strip()
            ]
            self.settings[key] = required
            self.project.required_mods = required
            self.refresh_code()
            return
        self.settings[key] = value
        if key == "name":
            name = str(value).strip()
            if name:
                self.project.name = name
        elif key in ("mod_slug", "author"):
            setattr(self.project, key, str(value or "").strip())
        self.refresh_code()

    def add_required_mod(self, mod: str) -> bool:
        """Добавляет обязательный мод в настройки проекта.

        Args:
            mod (str): Имя мода.

        Returns:
            bool: ``True``, если запись добавлена.
        """
        name = str(mod or "").strip()
        current = list(self.settings.get("required_mods") or [])
        if not name or name in current:
            return False
        current.append(name)
        self.set_project_settings("required_mods", current)
        return True

    def remove_required_mod(self, mod: str) -> bool:
        """Удаляет обязательный мод из настроек проекта.

        Args:
            mod (str): Имя мода.

        Returns:
            bool: ``True``, если запись удалена.
        """
        current = list(self.settings.get("required_mods") or [])
        remaining = [item for item in current if item != str(mod)]
        if len(remaining) == len(current):
            return False
        self.set_project_settings("required_mods", remaining)
        return True

    def next_quest_id(self) -> str:
        """Возвращает первый свободный автоматический ID квеста.

        Returns:
            str: ``quest_1``, ``quest_2`` и т.д. — первый не занятый ID.
        """
        index = 1
        while f"quest_{index}" in self.project.quests:
            index += 1
        return f"quest_{index}"

    def add_quest(
        self,
        quest_id: str | None = None,
        title_ru: str | None = None,
    ) -> str:
        """Добавляет в проект новый квест с одним этапом.

        Args:
            quest_id (str | None): Желаемый ID; ``None`` — автоматический
                ``quest_N``.
            title_ru (str | None): Русское название; ``None`` или пустая
                строка — «Новый квест <id>».

        Returns:
            str: ID созданного квеста.

        Raises:
            ValueError: Если ID уже занят или пуст.
        """
        candidate = str(quest_id or "").strip() or self.next_quest_id()
        if candidate in self.project.quests:
            raise ValueError(f"Квест '{candidate}' уже существует.")
        title = str(title_ru or "").strip()
        quest = Quest(
            id=candidate,
            title_ru=title or f"Новый квест {candidate}",
            title_en=f"New quest {candidate}",
            stages={
                0: Stage(
                    id=0,
                    title_ru="Этап 1",
                    title_en="Stage 1",
                    descr_ru="Описание этапа.",
                    descr_en="Stage description.",
                )
            },
        )
        self.project.quests[candidate] = quest
        self.quest_graphs[candidate] = empty_graph()
        self.graph_revision += 1
        self.active_quest = candidate
        self.active_tab = candidate
        self.refresh_code()
        return candidate

    def rename_quest(
        self,
        old_id: str,
        new_id: str | None = None,
        title_ru: str | None = None,
    ) -> str:
        """Переименовывает квест: ID, русское название и все ссылки.

        Диалоги с ``task_id == old_id`` переводятся на новый ID, позиция
        узла сохраняется, вкладки и Python-код обновляются сразу.

        Args:
            old_id (str): Текущий ID квеста.
            new_id (str | None): Новый ID; ``None`` — оставить прежний.
            title_ru (str | None): Новое русское название; ``None`` —
                оставить прежнее.

        Returns:
            str: Итоговый ID квеста.

        Raises:
            ValueError: Если квест не найден, новый ID пуст или занят.
        """
        if old_id not in self.project.quests:
            raise ValueError(f"Квест '{old_id}' не найден.")
        quest = self.project.quests[old_id]
        target = str(new_id or old_id).strip()
        if not target:
            raise ValueError("ID квеста не может быть пустым.")
        if target != old_id and target in self.project.quests:
            raise ValueError(f"Квест '{target}' уже существует.")
        if title_ru is not None:
            quest.title_ru = str(title_ru).strip()
        if target != old_id:
            quest.id = target
            rebuilt: dict[str, Quest] = {}
            for key, value in self.project.quests.items():
                rebuilt[target if key == old_id else key] = value
            object.__setattr__(self.project, "quests", rebuilt)
            for dialog in self.project.dialogs.values():
                if dialog.task_id == old_id:
                    dialog.task_id = target
            positions: dict[str, dict[str, float]] = {}
            for key, position in self.node_positions.items():
                renamed = target if key == old_id else key
                positions[renamed] = position
            self.node_positions = positions
            if old_id in self.quest_graphs:
                self.quest_graphs[target] = self.quest_graphs.pop(old_id)
        if self.active_quest == old_id:
            self.active_quest = target
            self.active_tab = target
        self.refresh_code()
        return target

    def delete_quest(self, quest_id: str) -> list[str]:
        """Удаляет квест и связанные с ним диалоги.

        Args:
            quest_id (str): ID удаляемого квеста.

        Returns:
            list[str]: Ключи удалённых диалогов, у которых
            ``task_id == quest_id``.

        Raises:
            ValueError: Если квест не найден.
        """
        if quest_id not in self.project.quests:
            raise ValueError(f"Квест '{quest_id}' не найден.")
        del self.project.quests[quest_id]
        removed_dialogs = [
            key
            for key, dialog in self.project.dialogs.items()
            if dialog.task_id == quest_id
        ]
        for key in removed_dialogs:
            del self.project.dialogs[key]
        self.node_positions.pop(quest_id, None)
        self.node_positions.pop(f"quest:{quest_id}", None)
        self.quest_graphs.pop(quest_id, None)
        self.graph_revision += 1
        if self.active_quest == quest_id:
            self.active_quest = next(iter(self.project.quests), None)
            self.active_tab = self.active_quest or "Карта всего сюжета"
        self.refresh_code()
        return removed_dialogs

    # ------------------------------------------------------------------
    # Визуальный граф квеста
    # ------------------------------------------------------------------

    def quest_graph(self, quest_id: str | None = None) -> dict[str, Any]:
        """Возвращает граф квеста, создавая стартовый блок при отсутствии.

        Args:
            quest_id (str | None): ID квеста; ``None`` — активный квест.

        Returns:
            dict[str, Any]: Словарь ``{"nodes": [...], "links": [...]}``.

        Raises:
            ValueError: Если активный квест не выбран.
        """
        target = str(quest_id or self.active_quest or "")
        if not target:
            raise ValueError("Активный квест не выбран.")
        graph = self.quest_graphs.get(target)
        if not isinstance(graph, dict):
            graph = empty_graph()
            self.quest_graphs[target] = graph
        graph.setdefault("nodes", [])
        graph.setdefault("links", [])
        if not any(
            node.get("type") == NODE_QUEST_ROOT for node in graph["nodes"]
        ):
            graph["nodes"].insert(0, root_node())
        return graph

    def _graph_node(
        self, quest_id: str, node_id: str
    ) -> dict[str, Any] | None:
        """Находит узел графа по ID.

        Args:
            quest_id (str): ID квеста.
            node_id (str): ID узла.

        Returns:
            dict[str, Any] | None: Узел или ``None``.
        """
        for node in self.quest_graph(quest_id).get("nodes", []):
            if node.get("id") == str(node_id):
                return node
        return None

    def recompile_quest_graph(self, quest_id: str | None = None) -> bool:
        """Пересобирает квест и его диалоги из графа холста.

        Args:
            quest_id (str | None): ID квеста; ``None`` — активный.

        Returns:
            bool: ``True``, если модель проекта обновлена.
        """
        target = str(quest_id or self.active_quest or "")
        if not target or target not in self.project.quests:
            return False
        try:
            apply_graph_to_project(
                self.project, target, self.quest_graph(target)
            )
        except Exception:  # noqa: BLE001 - граф не должен ломать UI
            logger.exception("Не удалось скомпилировать граф квеста.")
            return False
        self._collect_graph_issues(target)
        self.refresh_code()
        return True

    def _collect_graph_issues(self, quest_id: str) -> None:
        """Переносит ``GraphIssue`` графа в общий список замечаний.

        Args:
            quest_id (str): ID квеста.
        """
        graph = self.quest_graphs.get(quest_id) or {}
        known = {(item.code, item.target_id) for item in self.issues}
        for issue in graph.get("issues") or []:
            key = (str(issue.code), str(issue.node_id))
            if key in known:
                continue
            known.add(key)
            self.issues.append(
                StudioIssue(
                    severity=str(issue.severity),
                    code=str(issue.code),
                    target_id=str(issue.node_id),
                    message=str(issue.message),
                    hint=str(issue.hint) or _hint_for(str(issue.code)),
                )
            )

    def apply_graph_change(self, quest_id: str | None = None) -> bool:
        """Применяет изменение поля узла и обновляет Python-код.

        Args:
            quest_id (str | None): ID квеста; ``None`` — активный.

        Returns:
            bool: ``True`` при успешной пересборке.
        """
        return self.recompile_quest_graph(quest_id)

    def add_graph_node(
        self,
        node_type: str,
        quest_id: str | None = None,
        **data: Any,
    ) -> str:
        """Добавляет узел на холст активного квеста.

        Args:
            node_type (str): ``stage``, ``phrase`` или ``quest_root``.
            quest_id (str | None): ID квеста; ``None`` — активный.
            **data: Начальные значения полей узла.

        Returns:
            str: ID созданного (или существующего root) узла.

        Raises:
            ValueError: Если квест не выбран.
        """
        target = str(quest_id or self.active_quest or "")
        if not target:
            raise ValueError("Активный квест не выбран.")
        graph = self.quest_graph(target)
        if node_type == NODE_QUEST_ROOT:
            return graph["nodes"][0]["id"]
        if node_type not in NODE_TYPES:
            raise ValueError(f"Неизвестный тип узла: {node_type}")
        node_id = next_node_id(graph, node_type)
        offset = len(graph["nodes"])
        if node_type == NODE_STAGE:
            node = stage_node(node_id, [420.0, 40.0 + 160.0 * offset])
        elif node_type in (NODE_DIALOG, NODE_FREE_DIALOG):
            node = dialog_node(
                node_id,
                [820.0, 40.0 + 160.0 * offset],
                free=node_type == NODE_FREE_DIALOG,
            )
        elif node_type == NODE_PHRASE:
            speaker = str(data.pop("speaker", "npc") or "npc")
            data.pop("dialog_role", None)
            npc = str(data.pop("npc", "") or "")
            if not npc and speaker == "npc":
                root = next(
                    (
                        item
                        for item in graph["nodes"]
                        if item.get("type") == NODE_QUEST_ROOT
                    ),
                    None,
                )
                npc = str(
                    ((root or {}).get("data") or {}).get("giver_npc")
                    or ((root or {}).get("data") or {}).get("giver_npc_id")
                    or ""
                )
            node = phrase_node(
                node_id,
                [820.0, 40.0 + 160.0 * offset],
                speaker,
                ROLE_TAKE,
                "",
                npc,
            )
        else:
            defaults = NODE_DEFAULTS.get(node_type, {})
            node = {
                "id": node_id,
                "type": node_type,
                "pos": [820.0, 40.0 + 160.0 * offset],
                "data": dict(defaults),
            }
        node["data"].update({key: value for key, value in data.items()})
        if node_type == NODE_FREE_DIALOG:
            node["data"]["task_id"] = None
            node["data"]["role"] = ""
            self.free_dialog_ids.add(str(node["data"].get("id") or node_id))
        graph["nodes"].append(node)
        self.graph_revision += 1
        self.recompile_quest_graph(target)
        return node_id

    def update_graph_node(
        self,
        node_id: str,
        quest_id: str | None = None,
        **fields: Any,
    ) -> bool:
        """Обновляет поля узла и сразу пересобирает проект.

        Args:
            node_id (str): ID узла.
            quest_id (str | None): ID квеста; ``None`` — активный.
            **fields: Поля ``data`` узла.

        Returns:
            bool: ``True``, если узел найден.
        """
        target = str(quest_id or self.active_quest or "")
        node = self._graph_node(target, node_id)
        if node is None:
            return False
        data = node.setdefault("data", {})
        data.update(fields)
        self.apply_graph_change(target)
        return True

    def delete_graph_node(
        self, node_id: str, quest_id: str | None = None
    ) -> bool:
        """Удаляет узел и все его связи (стартовый блок защищён).

        Args:
            node_id (str): ID узла.
            quest_id (str | None): ID квеста; ``None`` — активный.

        Returns:
            bool: ``True``, если узел удалён.
        """
        target = str(quest_id or self.active_quest or "")
        node = self._graph_node(target, node_id)
        if node is None or node.get("type") == NODE_QUEST_ROOT:
            return False
        graph = self.quest_graph(target)
        graph["nodes"] = [
            item for item in graph["nodes"] if item.get("id") != str(node_id)
        ]
        graph["links"] = [
            link
            for link in graph.get("links", [])
            if link.get("from") != str(node_id)
            and link.get("to") != str(node_id)
        ]
        self.graph_revision += 1
        self.recompile_quest_graph(target)
        return True

    def add_graph_link(
        self,
        from_node: str,
        from_pin: str,
        to_node: str,
        to_pin: str,
        quest_id: str | None = None,
    ) -> str | None:
        """Создаёт связь пинов и пересобирает проект.

        Args:
            from_node (str): ID узла-источника.
            from_pin (str): Имя выходного пина.
            to_node (str): ID узла-приёмника.
            to_pin (str): Имя входного пина.
            quest_id (str | None): ID квеста; ``None`` — активный.

        Returns:
            str | None: ID связи или ``None`` при ошибке.
        """
        target = str(quest_id or self.active_quest or "")
        graph = self.quest_graph(target)
        if from_node == to_node:
            return None
        node_ids = {node.get("id") for node in graph["nodes"]}
        if from_node not in node_ids or to_node not in node_ids:
            return None
        for link in graph.get("links", []):
            if (
                link.get("from") == from_node
                and link.get("to") == to_node
                and link.get("from_pin") == from_pin
                and link.get("to_pin") == to_pin
            ):
                return str(link.get("id"))
        link_id = next_link_id(graph)
        graph.setdefault("links", []).append(
            {
                "id": link_id,
                "from": from_node,
                "from_pin": from_pin,
                "to": to_node,
                "to_pin": to_pin,
            }
        )
        self.graph_revision += 1
        self.recompile_quest_graph(target)
        return link_id

    def delete_graph_link(
        self, link_id: str, quest_id: str | None = None
    ) -> bool:
        """Удаляет связь и пересобирает проект.

        Args:
            link_id (str): ID связи.
            quest_id (str | None): ID квеста; ``None`` — активный.

        Returns:
            bool: ``True``, если связь удалена.
        """
        target = str(quest_id or self.active_quest or "")
        graph = self.quest_graph(target)
        remaining = [
            link
            for link in graph.get("links", [])
            if link.get("id") != str(link_id)
        ]
        if len(remaining) == len(graph.get("links", [])):
            return False
        graph["links"] = remaining
        self.graph_revision += 1
        self.recompile_quest_graph(target)
        return True

    def clear_quest_graph(self, quest_id: str | None = None) -> str | None:
        """Очищает холст квеста, оставляя только «Настройки квеста».

        Args:
            quest_id (str | None): ID квеста; ``None`` — активный.

        Returns:
            str | None: ID квеста или ``None``.
        """
        target = str(quest_id or self.active_quest or "")
        if not target or target not in self.project.quests:
            return None
        self.quest_graphs[target] = empty_graph()
        self.graph_revision += 1
        self.recompile_quest_graph(target)
        return target

    def set_graph_node_position(
        self,
        node_id: str,
        x: float,
        y: float,
        quest_id: str | None = None,
    ) -> None:
        """Сохраняет координаты узла ``[x, y]``.

        Args:
            node_id (str): ID узла.
            x (float): Координата X.
            y (float): Координата Y.
            quest_id (str | None): ID квеста; ``None`` — активный.
        """
        target = str(quest_id or self.active_quest or "")
        node = self._graph_node(target, node_id)
        if node is not None:
            node["pos"] = [float(x), float(y)]

    def auto_layout_all(self) -> None:
        """Детерминированно раскладывает все графы проекта."""
        for quest_id, graph in list(self.quest_graphs.items()):
            if not isinstance(graph, dict):
                continue
            auto_layout_graph(graph)
            self.quest_graphs[quest_id] = graph
        self.graph_revision += 1
        self.canvas_revision += 1
        self.notify()

    def select_node(self, node_id: str | None) -> None:
        """Запоминает выбранный узел холста.

        Args:
            node_id (str | None): ID узла или ``None`` для снятия выбора.
        """
        self.selection = {str(node_id)} if node_id else set()
        self.selected_node_id = str(node_id) if node_id else None

    def focus_node(self, node_id: str | None) -> None:
        """Помечает узел для фокуса из панели замечаний.

        Args:
            node_id (str | None): ID узла или ``None``.
        """
        self.select_node(node_id)
        self.focus_node_id = self.selected_node_id
        self.canvas_revision += 1
        self.notify()

    def clear_selection(self) -> None:
        """Снимает выбор узлов холста."""
        self.select_node(None)

    def add_free_dialog(
        self,
        quest_id: str | None = None,
        dialog_id: str | None = None,
        text_ru: str = "",
        npc_alias: str = "",
    ) -> str:
        """Добавляет свободный диалог вне ``Quest.dialog_ids``.

        Args:
            quest_id (str | None): Граф, в который добавляется узел.
            dialog_id (str | None): Желаемый ID диалога.
            text_ru (str): Текст стартовой реплики актора.
            npc_alias (str): Алиас NPC-собеседника.

        Returns:
            str: ID созданного свободного диалога.
        """
        target = str(quest_id or self.active_quest or "")
        if not target:
            raise ValueError("Активный квест не выбран.")
        graph = self.quest_graph(target)
        node_id = next_node_id(graph, NODE_FREE_DIALOG)
        identifier = str(dialog_id or node_id)
        node = dialog_node(
            node_id, [820.0, 40.0 + 160.0 * len(graph["nodes"])], free=True
        )
        node["data"].update(
            {
                "id": identifier,
                "npc_alias": str(npc_alias),
                "task_id": None,
                "role": "",
            }
        )
        graph["nodes"].append(node)
        phrase_id = next_node_id(graph, NODE_PHRASE)
        phrase = phrase_node(
            phrase_id,
            [1250.0, 40.0 + 160.0 * len(graph["nodes"])],
            "actor",
            ROLE_TAKE,
            str(text_ru),
            str(npc_alias),
        )
        graph["nodes"].append(phrase)
        self.add_graph_link(node_id, "out_start", phrase_id, PIN_IN_PREV, target)
        self.free_dialog_ids.add(identifier)
        try:
            self.project.dialogs[identifier] = Dialog(
                id=identifier,
                npc_alias=str(npc_alias),
                task_id=None,
                role="",
                phrases={
                    0: Phrase(
                        id=0,
                        text_ru=str(text_ru),
                        text_en=str(text_ru),
                    )
                },
            )
        except Exception:  # noqa: BLE001 - узел остаётся редактируемым
            logger.exception("Не удалось создать свободный диалог.")
        self.graph_revision += 1
        self.refresh_code()
        return identifier

    def delete_free_dialog(self, dialog_id: str) -> bool:
        """Удаляет свободный диалог и его узлы.

        Args:
            dialog_id (str): ID диалога или ID узла.

        Returns:
            bool: ``True``, если диалог удалён.
        """
        target = str(self.active_quest or "")
        removed = False
        for quest_id, graph in list(self.quest_graphs.items()):
            nodes = list(graph.get("nodes") or [])
            node = next(
                (
                    item
                    for item in nodes
                    if item.get("id") == str(dialog_id)
                    or (
                        item.get("type") == NODE_FREE_DIALOG
                        and str((item.get("data") or {}).get("id"))
                        == str(dialog_id)
                    )
                ),
                None,
            )
            if node is None:
                continue
            identifier = str((node.get("data") or {}).get("id") or dialog_id)
            graph["nodes"] = [
                item for item in nodes if item.get("id") != node.get("id")
            ]
            graph["links"] = [
                link
                for link in graph.get("links", [])
                if link.get("from") != node.get("id")
                and link.get("to") != node.get("id")
            ]
            self.free_dialog_ids.discard(identifier)
            self.free_dialog_ids.discard(str(dialog_id))
            dialog = self.project.dialogs.get(identifier)
            if dialog is not None and dialog.task_id is None:
                del self.project.dialogs[identifier]
            removed = True
        if not removed and str(dialog_id) in self.project.dialogs:
            dialog = self.project.dialogs[str(dialog_id)]
            if dialog.task_id is None:
                del self.project.dialogs[str(dialog_id)]
                self.free_dialog_ids.discard(str(dialog_id))
                removed = True
        if removed:
            self.graph_revision += 1
            self.refresh_code()
        return removed

    # ------------------------------------------------------------------
    # Главы и слияние
    # ------------------------------------------------------------------

    def add_chapter_source(
        self,
        project: ModProject | None = None,
        path: str | Path | None = None,
        mod_slug: str = "",
    ) -> dict[str, Any]:
        """Добавляет главу в список для последующего слияния.

        Args:
            project (ModProject | None): Загруженная модель главы; ``None`` —
                загрузить из ``path``.
            path (str | Path | None): Путь к ``.aqmproj``/``.py``.
            mod_slug (str): Слаг мода; по умолчанию из проекта.

        Returns:
            dict[str, Any]: Добавленная запись ``path/mod_slug/quests``.
        """
        if project is None:
            if path is None:
                raise ValueError("Не указан проект или путь главы.")
            source_path = Path(path)
            if source_path.suffix.lower() == ".aqmproj":
                from desktop_app.project_io import load_project

                project = load_project(source_path).project
            else:
                from desktop_app.project_io import import_python_script

                project = import_python_script(source_path)
        slug = str(
            mod_slug
            or getattr(project, "mod_slug", "")
            or project.name
            or ""
        ).strip()
        entry = {
            "path": str(path or ""),
            "mod_slug": slug,
            "quests": len(project.quests),
            "name": project.name,
        }
        self.chapter_sources.append(entry)
        self._chapter_projects.append(project)
        return entry

    def remove_chapter_source(self, index: int) -> bool:
        """Удаляет главу по индексу.

        Args:
            index (int): Позиция в списке.

        Returns:
            bool: ``True``, если запись удалена.
        """
        if not 0 <= int(index) < len(self.chapter_sources):
            return False
        self.chapter_sources.pop(int(index))
        if int(index) < len(self._chapter_projects):
            self._chapter_projects.pop(int(index))
        return True

    def move_chapter_source(self, index: int, delta: int) -> bool:
        """Меняет порядок глав (``-1`` вверх, ``+1`` вниз).

        Args:
            index (int): Текущая позиция.
            delta (int): Смещение.

        Returns:
            bool: ``True``, если порядок изменён.
        """
        target = int(index) + int(delta)
        if not (
            0 <= int(index) < len(self.chapter_sources)
            and 0 <= target < len(self.chapter_sources)
        ):
            return False
        self.chapter_sources[int(index)], self.chapter_sources[target] = (
            self.chapter_sources[target],
            self.chapter_sources[int(index)],
        )
        if len(self._chapter_projects) == len(self.chapter_sources):
            self._chapter_projects[int(index)], self._chapter_projects[target] = (
                self._chapter_projects[target],
                self._chapter_projects[int(index)],
            )
        return True

    def _chapter_models(self) -> list[ModProject]:
        """Возвращает загруженные модели глав в текущем порядке.

        Returns:
            list[ModProject]: Проекты глав.
        """
        models: list[ModProject] = []
        for index, entry in enumerate(self.chapter_sources):
            if index < len(self._chapter_projects):
                models.append(self._chapter_projects[index])
                continue
            path = str(entry.get("path") or "")
            if not path:
                raise ValueError(
                    f"Глава '{entry.get('name') or index}' не загружена."
                )
            self.add_chapter_source(path=path)
            models.append(self._chapter_projects[-1])
        return models

    def merge_chapters(self, target_slug: str | None = None) -> ModProject:
        """Объединяет главы и запускает ``MergeValidator``.

        Args:
            target_slug (str | None): Слаг объединённого мода.

        Returns:
            ModProject: Объединённый проект.

        Raises:
            ValueError: Если глав меньше одной или ключи конфликтуют.
        """
        models = self._chapter_models()
        if not models:
            raise ValueError("Добавьте хотя бы одну главу для слияния.")
        slug = str(
            target_slug
            or self.settings.get("mod_slug")
            or "merged_project"
        ).strip()
        title = f"{self.project.name} + главы"
        merged = ModProject.merge(
            *models, mod_slug=slug or None, mod_title=title
        )
        self.merge_issues = []
        try:
            from aqm.validation import MergeValidator, ValidationReport

            report = ValidationReport()
            MergeValidator(report).validate_chapters(models, target_slug=slug)
            for issue in report.sorted():
                severity = getattr(issue.severity, "value", issue.severity)
                code = str(getattr(issue, "code", ""))
                self.merge_issues.append(
                    StudioIssue(
                        severity=str(severity).lower(),
                        code=code,
                        target_id=str(getattr(issue, "target_id", "")),
                        message=str(getattr(issue, "message", "")),
                        hint=_hint_for(code),
                    )
                )
        except Exception as exc:  # noqa: BLE001 - отчёт не должен ломать UI
            logger.exception("MergeValidator завершился ошибкой.")
            self.merge_issues.append(
                StudioIssue(
                    severity="error",
                    code="MERGE-VALIDATION-FAILED",
                    target_id=slug,
                    message=str(exc),
                    hint="Проверьте главы и повторите слияние.",
                )
            )
        self.merged_project = merged
        return merged

    def open_merged_project(self) -> ModProject | None:
        """Загружает объединённый проект в редактор.

        Returns:
            ModProject | None: Открытый проект или ``None``.
        """
        if self.merged_project is None:
            return None
        project = self.merged_project
        self.set_project(
            project,
            palette=None,
            node_positions=None,
            settings={
                "mod_slug": str(getattr(project, "mod_slug", "") or ""),
                "author": self.settings.get("author", ""),
                "required_mods": list(project.required_mods),
            },
            auto_layout=True,
        )
        return project

    def normalize_localization(self) -> int:
        """Заполняет пустые EN из RU, не трогая непустой перевод.

        Returns:
            int: Количество заполненных полей.
        """
        filled = 0

        def fill(owner: Any, ru_key: str, en_key: str) -> None:
            nonlocal filled
            ru = getattr(owner, ru_key, None)
            en = getattr(owner, en_key, None)
            if ru and not en:
                setattr(owner, en_key, str(ru))
                filled += 1

        for quest in self.project.quests.values():
            fill(quest, "title_ru", "title_en")
            fill(quest, "descr_ru", "descr_en")
            for stage in quest.stages.values():
                fill(stage, "title_ru", "title_en")
                fill(stage, "descr_ru", "descr_en")
                for variant in stage.descr_variants:
                    fill(variant, "text_ru", "text_en")
        for dialog in self.project.dialogs.values():
            for phrase in dialog.phrases.values():
                fill(phrase, "text_ru", "text_en")
        for npc in self.project.npcs.values():
            fill(npc, "name_ru", "name_en")
        return filled

    # ------------------------------------------------------------------
    # Валидация и сборка — только по кнопкам
    # ------------------------------------------------------------------

    def run_validation(self) -> list[StudioIssue]:
        """Запускает единый пайплайн валидации ядра.

        Returns:
            list[StudioIssue]: Отсортированные замечания. При внутренней
            ошибке возвращается одно замечание ``VALIDATION-FAILED``.
        """
        self.issues = []
        try:
            from aqm.validation import validate_project

            report = self._validate_with_db(validate_project)
            for issue in report.sorted():
                severity = getattr(issue.severity, "value", issue.severity)
                code = str(getattr(issue, "code", ""))
                self.issues.append(
                    StudioIssue(
                        severity=str(severity).lower(),
                        code=code,
                        target_id=str(getattr(issue, "target_id", "")),
                        message=str(getattr(issue, "message", "")),
                        hint=_hint_for(code),
                    )
                )
        except Exception as exc:  # noqa: BLE001 - показываем ошибку в UI
            logger.exception("Валидация проекта завершилась ошибкой.")
            self.issues.append(
                StudioIssue(
                    severity="error",
                    code="VALIDATION-FAILED",
                    target_id=self.project.name,
                    message=str(exc),
                    hint="Проверьте целостность проекта и повторите проверку.",
                )
            )
        self.notify()
        return self.issues

    def _validate_with_db(self, validate_project: Callable[..., Any]) -> Any:
        """Вызывает валидатор с БД, если вшитая база доступна.

        Args:
            validate_project (Callable[..., Any]): Функция валидации ядра.

        Returns:
            Any: Отчёт валидации.
        """
        from aqm import get_default_db_path

        db_path = get_default_db_path()
        if not db_path.is_file():
            return validate_project(self.project, db=None)
        from aqm.db.repository import GameDatabase

        with GameDatabase(db_path) as database:
            return validate_project(self.project, db=database)

    def run_build(self, current_quest: bool = False) -> bool:
        """Собирает мод через :class:`aqm.ModBuilder`.

        Args:
            current_quest (bool): ``True`` — собрать только активный квест
                (диалоги фильтруются по ``task_id``); ``False`` — весь сюжет.

        Returns:
            bool: ``True`` при успешной сборке.
        """
        if self._build_running:
            self._append_log("Сборка уже выполняется.")
            self.notify()
            return False
        self._build_running = True
        self.build_log = ""
        try:
            target = (
                self._current_quest_project()
                if current_quest
                else self.project
            )
            if target is None:
                return False
            self._append_log(
                "Сборка запущена: "
                + (
                    f"текущий квест '{self.active_quest}'."
                    if current_quest
                    else f"весь сюжет '{self.project.name}'."
                )
            )
            builder = ModBuilder(
                output_dir=self.output_dir,
                vanilla_root=None,
            )
            handler = _BuildLogCollector(self)
            aqm_logger = logging.getLogger("aqm")
            aqm_logger.addHandler(handler)
            try:
                success = builder.build_project(target)
            finally:
                aqm_logger.removeHandler(handler)
                builder.close()
            self._append_log(
                "Сборка завершена успешно."
                if success
                else "Сборка завершилась с ошибкой — см. лог выше."
            )
            return bool(success)
        except Exception as exc:  # noqa: BLE001 - ошибка показывается в UI
            logger.exception("Сборка проекта завершилась ошибкой.")
            self._append_log(f"Критическая ошибка сборки: {exc}")
            return False
        finally:
            self._build_running = False
            self.notify()

    def _current_quest_project(self) -> ModProject | None:
        """Возвращает копию проекта только с активным квестом.

        Returns:
            ModProject | None: Срез проекта или ``None``, если активный квест
            не выбран.
        """
        quest_id = self.active_quest
        if not quest_id or quest_id not in self.project.quests:
            self._append_log(
                "Не выбран активный квест для сборки текущего квеста."
            )
            return None
        quests = {quest_id: self.project.quests[quest_id]}
        dialogs = {
            key: dialog
            for key, dialog in self.project.dialogs.items()
            if dialog.task_id in (None, quest_id)
        }
        sliced = self.project.model_copy(deep=True)
        object.__setattr__(sliced, "quests", quests)
        object.__setattr__(sliced, "dialogs", dialogs)
        return sliced

    def _append_log(self, message: str) -> None:
        """Добавляет строку в лог сборки.

        Args:
            message (str): Текст сообщения.
        """
        self.build_log = (
            f"{self.build_log}\n{message}" if self.build_log else message
        )

    # ------------------------------------------------------------------
    # Прочее
    # ------------------------------------------------------------------

    def set_node_position(
        self, node_id: str, x: float, y: float
    ) -> None:
        """Запоминает позицию узла графа.

        Args:
            node_id (str): Идентификатор узла.
            x (float): Координата X.
            y (float): Координата Y.
        """
        self.node_positions[str(node_id)] = {"x": float(x), "y": float(y)}

    def quest_ids(self) -> list[str]:
        """Возвращает ID квестов в порядке объявления.

        Returns:
            list[str]: Список ID.
        """
        return list(self.project.quests)

    def tab_labels(self) -> list[str]:
        """Возвращает подписи верхних вкладок.

        Returns:
            list[str]: «Карта всего сюжета», квесты и служебные вкладки.
        """
        return [
            MAP_TAB,
            *self.quest_ids(),
            FREE_TAB,
            REF_TAB,
            MERGE_TAB,
            CODE_TAB,
            NEW_QUEST_TAB,
        ]
