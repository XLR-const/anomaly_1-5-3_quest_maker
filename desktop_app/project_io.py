"""Формат проекта ``.aqmproj`` и импорт/экспорт Python-скриптов.

``.aqmproj`` — обычный JSON (UTF-8, без BOM) со следующими ключами:

* ``version`` — версия формата;
* ``python_script`` — полный исходник, созданный
  :func:`desktop_app.codegen.generate_python_script`;
* ``palette`` — палитра из четырёх категорий ``smarts``/``npcs``/
  ``squads``/``items`` (записи ``{"id", "label", "is_custom"}``);
* ``node_positions`` — координаты узлов графа;
* ``search_history`` — последние 25 поисковых запросов;
* ``settings`` — необязательные настройки мода (``name``/``mod_slug``/
  ``author``).

Проект при загрузке восстанавливается исполнением ``python_script`` и
вызовом ``create_project()``. Загружайте только доверенные файлы.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aqm import ModProject

from desktop_app.codegen import (
    default_palette,
    generate_python_script,
    normalize_palette,
)
from desktop_app.graph_model import normalize_quest_graphs

#: Текущая версия формата ``.aqmproj``.
AQMPROJ_VERSION = 2

#: Версия формата графов, сохраняемая в ``.aqmproj``.
GRAPH_FORMAT_VERSION = 2

#: Расширение файла проекта.
AQMPROJ_SUFFIX = ".aqmproj"


@dataclass(frozen=True)
class ProjectDocument:
    """Разобранный файл ``.aqmproj``.

    Attributes:
        project (ModProject): Восстановленная модель проекта.
        palette (dict[str, list[dict]]): Палитра из четырёх категорий.
        node_positions (dict[str, dict[str, float]]): Позиции узлов графа.
        python_script (str): Исходник, из которого собран проект.
        version (int): Версия формата файла.
        settings (dict[str, Any]): Настройки мода (name/mod_slug/author).
        search_history (list[dict[str, Any]]): История поиска.
        quest_graphs (dict[str, dict]): Визуальные графы квестов.
        info_portions (list[str]): Инфопоршни проекта.
        free_dialog_ids (list[str]): ID свободных диалогов.
        chapter_sources (list[dict]): Главы для слияния.
        auto_en (bool): Автозаполнение пустых EN из RU.
        extra (dict[str, Any]): Неизвестные ключи файла (сохраняются).
    """

    project: ModProject
    palette: dict[str, list[dict[str, Any]]]
    node_positions: dict[str, dict[str, float]] = field(default_factory=dict)
    python_script: str = ""
    version: int = AQMPROJ_VERSION
    settings: dict[str, Any] = field(default_factory=dict)
    search_history: list[dict[str, Any]] = field(default_factory=list)
    quest_graphs: dict[str, dict[str, Any]] = field(default_factory=dict)
    info_portions: list[str] = field(default_factory=list)
    free_dialog_ids: list[str] = field(default_factory=list)
    chapter_sources: list[dict[str, Any]] = field(default_factory=list)
    auto_en: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


def _ensure_suffix(path: str | Path, suffix: str) -> Path:
    """Добавляет расширение, если его нет.

    Args:
        path (str | Path): Исходный путь.
        suffix (str): Требуемое расширение с точкой.

    Returns:
        Path: Путь с гарантированным расширением.
    """
    result = Path(path)
    if result.suffix.lower() != suffix.lower():
        result = result.with_suffix(suffix)
    return result


def normalize_node_positions(
    node_positions: dict[str, Any] | None,
) -> dict[str, dict[str, float]]:
    """Приводит координаты узлов к ``{id: {"x": float, "y": float}}``.

    Args:
        node_positions (dict[str, Any] | None): Сырые координаты.

    Returns:
        dict[str, dict[str, float]]: Нормализованные позиции.
    """
    if not node_positions:
        return {}
    if not isinstance(node_positions, dict):
        raise TypeError("node_positions должен быть dict или None.")
    normalized: dict[str, dict[str, float]] = {}
    for node_id, position in node_positions.items():
        if isinstance(position, dict):
            x = position.get("x", 0.0)
            y = position.get("y", 0.0)
        elif isinstance(position, (list, tuple)) and len(position) >= 2:
            x, y = position[0], position[1]
        else:
            continue
        normalized[str(node_id)] = {"x": float(x), "y": float(y)}
    return normalized


def build_project_payload(
    project: ModProject,
    palette: dict[str, Any] | None = None,
    node_positions: dict[str, Any] | None = None,
    python_script: str | None = None,
    settings: dict[str, Any] | None = None,
    search_history: list[dict[str, Any]] | None = None,
    quest_graphs: dict[str, Any] | None = None,
    info_portions: list[str] | None = None,
    free_dialog_ids: list[str] | set[str] | None = None,
    chapter_sources: list[dict[str, Any]] | None = None,
    auto_en: bool = True,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Собирает JSON-совместимый словарь проекта.

    Args:
        project (ModProject): Модель проекта.
        palette (dict[str, Any] | None): Палитра; ``None`` — по проекту.
        node_positions (dict[str, Any] | None): Позиции узлов.
        python_script (str | None): Готовый исходник; ``None`` — пересоздать.
        settings (dict[str, Any] | None): Необязательные настройки мода.
        search_history (list[dict[str, Any]] | None): История поиска.
        quest_graphs (dict[str, Any] | None): Графы холста по квестам.
        info_portions (list[str] | None): Инфопоршни проекта.
        free_dialog_ids (list[str] | set[str] | None): Свободные диалоги.
        chapter_sources (list[dict] | None): Главы слияния.
        auto_en (bool): Автозаполнение пустых EN из RU.
        extra (dict[str, Any] | None): Неизвестные ключи для сохранения.

    Returns:
        dict[str, Any]: Данные для записи в ``.aqmproj``.
    """
    if palette is None:
        normalized_palette = default_palette(project)
    else:
        normalized_palette = normalize_palette(palette)
    payload: dict[str, Any] = {
        "version": AQMPROJ_VERSION,
        "python_script": (
            python_script
            if python_script is not None
            else generate_python_script(project, normalized_palette)
        ),
        "palette": normalized_palette,
        "node_positions": normalize_node_positions(node_positions),
        "search_history": [
            dict(entry)
            for entry in (search_history or [])
            if isinstance(entry, dict)
        ][:25],
        "settings": dict(settings or {}),
        "quest_graphs": normalize_quest_graphs(quest_graphs),
        "info_portions": [
            str(value).strip()
            for value in (info_portions or [])
            if str(value).strip()
        ],
        "free_dialog_ids": sorted(
            {
                str(value)
                for value in (free_dialog_ids or [])
                if str(value).strip()
            }
        ),
        "chapter_sources": [
            dict(item) for item in (chapter_sources or []) if isinstance(item, dict)
        ],
        "auto_en": bool(auto_en),
        "graph_format_version": GRAPH_FORMAT_VERSION,
    }
    if extra:
        for key, value in extra.items():
            payload.setdefault(key, value)
    return payload


def save_project(
    path: str | Path,
    project: ModProject,
    palette: dict[str, Any] | None = None,
    node_positions: dict[str, Any] | None = None,
    settings: dict[str, Any] | None = None,
    search_history: list[dict[str, Any]] | None = None,
    quest_graphs: dict[str, Any] | None = None,
    info_portions: list[str] | None = None,
    free_dialog_ids: list[str] | set[str] | None = None,
    chapter_sources: list[dict[str, Any]] | None = None,
    auto_en: bool = True,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Сохраняет проект в файл ``.aqmproj``.

    Args:
        path (str | Path): Целевой файл; расширение добавляется при
            необходимости.
        project (ModProject): Сохраняемый проект.
        palette (dict[str, Any] | None): Палитра редактора.
        node_positions (dict[str, Any] | None): Позиции узлов.
        settings (dict[str, Any] | None): Настройки мода.
        search_history (list[dict[str, Any]] | None): История поиска.
        quest_graphs (dict[str, Any] | None): Графы холста по квестам.
        info_portions (list[str] | None): Инфопоршни проекта.
        free_dialog_ids (list[str] | set[str] | None): Свободные диалоги.
        chapter_sources (list[dict] | None): Главы слияния.
        auto_en (bool): Автозаполнение пустых EN из RU.
        extra (dict[str, Any] | None): Неизвестные ключи для сохранения.

    Returns:
        Path: Фактический путь записанного файла.

    Raises:
        OSError: Если файл не удаётся записать.
    """
    target = _ensure_suffix(path, AQMPROJ_SUFFIX)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = build_project_payload(
        project,
        palette=palette,
        node_positions=node_positions,
        settings=settings,
        search_history=search_history,
        quest_graphs=quest_graphs,
        info_portions=info_portions,
        free_dialog_ids=free_dialog_ids,
        chapter_sources=chapter_sources,
        auto_en=auto_en,
        extra=extra,
    )
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def project_from_script_source(
    source: str,
    filename: str = "<aqmproj>",
) -> ModProject:
    """Исполняет исходник и возвращает результат ``create_project()``.

    Args:
        source (str): Полный текст Python-скрипта проекта.
        filename (str): Имя для сообщений компилятора.

    Returns:
        ModProject: Восстановленная модель проекта.

    Raises:
        ValueError: Если в скрипте нет ``create_project`` или он вернул не
            :class:`aqm.ModProject`.
        SyntaxError: Если скрипт не компилируется.
    """
    code = compile(source, filename, "exec")
    namespace: dict[str, Any] = {"__name__": "_aqmproj_generated"}
    exec(code, namespace)  # noqa: S102 - исполнение доверенного скрипта проекта
    factory = namespace.get("create_project")
    if not callable(factory):
        raise ValueError(
            "Скрипт проекта не содержит функцию create_project()."
        )
    project = factory()
    if not isinstance(project, ModProject):
        raise ValueError(
            "create_project() должен возвращать ModProject, получено "
            f"{type(project).__name__}."
        )
    return project


def import_python_script(path: str | Path) -> ModProject:
    """Импортирует проект из обычного ``.py``-скрипта.

    Args:
        path (str | Path): Путь к скрипту с ``create_project()``.

    Returns:
        ModProject: Модель проекта из скрипта.

    Raises:
        OSError: Если файл не читается.
        ValueError: Если фабрика отсутствует или вернула неверный тип.
    """
    source_path = Path(path)
    return project_from_script_source(
        source_path.read_text(encoding="utf-8-sig"),
        filename=str(source_path),
    )


def export_python_script(
    project: ModProject,
    path: str | Path,
    palette: dict[str, Any] | None = None,
) -> Path:
    """Экспортирует проект в исполняемый Python-скрипт.

    Args:
        project (ModProject): Модель проекта.
        path (str | Path): Целевой ``.py``-файл.
        palette (dict[str, Any] | None): Палитра редактора.

    Returns:
        Path: Путь записанного файла.

    Raises:
        OSError: Если файл не удаётся записать.
    """
    target = Path(path)
    if target.suffix.lower() != ".py":
        target = target.with_suffix(".py")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        generate_python_script(project, palette),
        encoding="utf-8",
    )
    return target


def load_project(path: str | Path) -> ProjectDocument:
    """Загружает ``.aqmproj`` и восстанавливает проект из ``python_script``.

    Args:
        path (str | Path): Путь к файлу проекта.

    Returns:
        ProjectDocument: Проект, палитра, позиции узлов и настройки.

    Raises:
        OSError: Если файл не читается.
        ValueError: Если JSON или скрипт проекта некорректны.
        json.JSONDecodeError: Если файл не является JSON.
    """
    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("Корень .aqmproj должен быть JSON-объектом.")
    version = int(payload.get("version", 0) or 0)
    if version > AQMPROJ_VERSION:
        raise ValueError(
            f"Версия .aqmproj {version} новее поддерживаемой "
            f"{AQMPROJ_VERSION}."
        )
    script = payload.get("python_script")
    if not isinstance(script, str) or not script.strip():
        raise ValueError("В .aqmproj отсутствует непустой python_script.")
    project = project_from_script_source(script, filename=str(source))
    settings = payload.get("settings")
    history = payload.get("search_history")
    known_keys = {
        "version",
        "python_script",
        "palette",
        "node_positions",
        "search_history",
        "settings",
        "quest_graphs",
        "info_portions",
        "free_dialog_ids",
        "chapter_sources",
        "auto_en",
        "graph_format_version",
    }
    extra = {
        key: value for key, value in payload.items() if key not in known_keys
    }
    return ProjectDocument(
        project=project,
        palette=normalize_palette(payload.get("palette")),
        node_positions=normalize_node_positions(
            payload.get("node_positions")
        ),
        python_script=script,
        version=version or AQMPROJ_VERSION,
        settings=dict(settings) if isinstance(settings, dict) else {},
        search_history=(
            [dict(entry) for entry in history if isinstance(entry, dict)][:25]
            if isinstance(history, list)
            else []
        ),
        quest_graphs=normalize_quest_graphs(payload.get("quest_graphs")),
        info_portions=[
            str(value).strip()
            for value in (payload.get("info_portions") or [])
            if str(value).strip()
        ],
        free_dialog_ids=[
            str(value).strip()
            for value in (payload.get("free_dialog_ids") or [])
            if str(value).strip()
        ],
        chapter_sources=[
            dict(item)
            for item in (payload.get("chapter_sources") or [])
            if isinstance(item, dict)
        ],
        auto_en=bool(payload.get("auto_en", True)),
        extra=extra,
    )
