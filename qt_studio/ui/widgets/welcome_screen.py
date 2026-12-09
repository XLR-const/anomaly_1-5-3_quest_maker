"""Стартовый экран Qt Studio в стиле PyCharm / Photoshop.

``WelcomeScreen`` предлагает создать проект, открыть ``.json``, импортировать
``.py`` из SDK ``aqm`` и показывает до 8 недавних проектов из ``QSettings``
и папки ``qt_studio/projects``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from qt_studio.ui.styles import WELCOME_STYLESHEET

RECENT_ORG = "AnomalyQuestStudio"
RECENT_APP = "RecentProjects"
RECENT_KEY = "recent_projects"
RECENT_LIMIT = 8


def _normalise_recent(raw: object) -> list[str]:
    """Приводит значение QSettings к списку путей без дублей."""
    if raw is None:
        return []
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = str(item or "").strip()
        if not text:
            continue
        key = os.path.normcase(text)
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def load_recent_projects() -> list[Path]:
    """Возвращает до 8 существующих ``.json`` из истории или папки projects."""
    settings = QSettings(RECENT_ORG, RECENT_APP)
    stored = _normalise_recent(settings.value(RECENT_KEY, []))
    result: list[Path] = []
    seen: set[str] = set()
    for text in stored:
        path = Path(text)
        if path.suffix.lower() != ".json" or not path.is_file():
            continue
        key = os.path.normcase(str(path.resolve()))
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
        if len(result) >= RECENT_LIMIT:
            return result

    if result:
        return result

    projects_dir = Path(__file__).resolve().parents[2] / "projects"
    if not projects_dir.is_dir():
        return []
    candidates = sorted(
        projects_dir.glob("*.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    for path in candidates:
        key = os.path.normcase(str(path.resolve()))
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
        if len(result) >= RECENT_LIMIT:
            break
    return result


def record_recent_project(path: str | Path) -> None:
    """Добавляет путь в начало истории недавних проектов."""
    target = Path(path)
    if target.suffix.lower() != ".json":
        return
    settings = QSettings(RECENT_ORG, RECENT_APP)
    values = _normalise_recent(settings.value(RECENT_KEY, []))
    key = os.path.normcase(str(target.resolve()))
    values = [
        item
        for item in values
        if os.path.normcase(str(Path(item).resolve())) != key
    ]
    values.insert(0, str(target))
    settings.setValue(RECENT_KEY, values[:RECENT_LIMIT])
    settings.sync()


def clear_recent_projects() -> None:
    """Полностью очищает историю недавних проектов."""
    settings = QSettings(RECENT_ORG, RECENT_APP)
    settings.setValue(RECENT_KEY, [])
    settings.sync()


def _project_title(path: Path) -> str:
    """Читает название проекта из JSON, иначе использует имя файла."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            title = str(data.get("workspace_name") or "").strip()
            if title:
                return title
    except (OSError, ValueError, TypeError):
        pass
    return path.stem


def _short_path(path: Path, limit: int = 62) -> str:
    text = str(path)
    if len(text) <= limit:
        return text
    return "…" + text[-(limit - 1) :]


class RecentProjectButton(QPushButton):
    """Кликабельная карточка одного недавнего проекта."""

    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.setObjectName("recentRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(54)
        self.setText(
            f"{_project_title(path)}\n{_short_path(path)}"
        )
        self.setToolTip(str(path))


class WelcomeScreen(QWidget):
    """Стартовая страница: создание, открытие и импорт проекта."""

    create_project_requested = Signal()
    open_project_requested = Signal()
    import_project_requested = Signal()
    recent_project_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("welcomeScreen")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(WELCOME_STYLESHEET)
        self.recent_paths: list[Path] = []
        self.recent_rows: list[RecentProjectButton] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 24, 30, 24)
        root.setSpacing(18)

        title = QLabel("Anomaly Quest Studio", self)
        title.setObjectName("welcomeTitle")
        subtitle = QLabel(
            "Визуальный редактор сюжетных и warfare-модов для "
            "S.T.A.L.K.E.R. Anomaly 1.5.3",
            self,
        )
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        body = QHBoxLayout()
        body.setSpacing(18)
        root.addLayout(body, 1)

        left = QWidget(self)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)
        left_title = QLabel("Начать работу", left)
        left_title.setObjectName("welcomeSectionTitle")
        left_layout.addWidget(left_title)

        self.create_button = QPushButton(
            "＋  Создать новый проект\n"
            "Чистая рабочая зона с готовым стартовым квестом",
            left,
        )
        self.open_button = QPushButton(
            "📂  Открыть проект (.json)\n"
            "Продолжить сохранённый проект студии",
            left,
        )
        self.import_button = QPushButton(
            "🐍  Импортировать из .py\n"
            "Разобрать готовый Python-скрипт в визуальные формы",
            left,
        )
        for button in (
            self.create_button,
            self.open_button,
            self.import_button,
        ):
            button.setObjectName("welcomeCard")
            button.setCursor(Qt.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            button.setMinimumHeight(82)
            button.setStyleSheet("text-align: left; padding: 14px 18px;")
            left_layout.addWidget(button)
        left_layout.addStretch(1)
        body.addWidget(left, 3)

        self.create_button.clicked.connect(
            lambda _checked=False: self.create_project_requested.emit()
        )
        self.open_button.clicked.connect(
            lambda _checked=False: self.open_project_requested.emit()
        )
        self.import_button.clicked.connect(
            lambda _checked=False: self.import_project_requested.emit()
        )

        right = QFrame(self)
        right.setObjectName("welcomeRecentPanel")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 14, 16, 14)
        right_layout.setSpacing(10)

        recent_header = QHBoxLayout()
        recent_title = QLabel("Недавние проекты", right)
        recent_title.setObjectName("welcomeSectionTitle")
        self.clear_recent_button = QPushButton("Очистить список", right)
        self.clear_recent_button.setObjectName("welcomeClearButton")
        self.clear_recent_button.setCursor(Qt.PointingHandCursor)
        self.clear_recent_button.clicked.connect(self.clear_recent)
        recent_header.addWidget(recent_title)
        recent_header.addStretch(1)
        recent_header.addWidget(self.clear_recent_button)
        right_layout.addLayout(recent_header)

        self.recent_scroll = QScrollArea(right)
        self.recent_scroll.setObjectName("welcomeRecentScroll")
        self.recent_scroll.setWidgetResizable(True)
        self.recent_scroll.setFrameShape(QFrame.NoFrame)
        self.recent_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        self.recent_container = QWidget(self.recent_scroll)
        self.recent_container.setObjectName("welcomeRecentContainer")
        self.recent_layout = QVBoxLayout(self.recent_container)
        self.recent_layout.setContentsMargins(0, 0, 0, 0)
        self.recent_layout.setSpacing(8)
        self.recent_layout.setAlignment(Qt.AlignTop)
        self.recent_scroll.setWidget(self.recent_container)
        right_layout.addWidget(self.recent_scroll, 1)
        body.addWidget(right, 2)

        self.refresh_recent_projects()

    def refresh_recent_projects(self) -> None:
        """Перестраивает список недавних проектов из QSettings."""
        while self.recent_layout.count():
            item = self.recent_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self.recent_rows.clear()
        self.recent_paths = load_recent_projects()

        if not self.recent_paths:
            empty = QLabel(
                "Пока нет недавних проектов.\n"
                "Создайте новый проект или откройте .json-файл.",
                self.recent_container,
            )
            empty.setObjectName("welcomeEmpty")
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignCenter)
            self.recent_layout.addWidget(empty)
            return

        for path in self.recent_paths:
            row = RecentProjectButton(path, self.recent_container)
            row.clicked.connect(
                lambda _checked=False, value=str(path): (
                    self.recent_project_requested.emit(value)
                )
            )
            self.recent_rows.append(row)
            self.recent_layout.addWidget(row)

    def clear_recent(self) -> None:
        """Очищает историю и обновляет правую колонку."""
        clear_recent_projects()
        self.refresh_recent_projects()


__all__ = [
    "RecentProjectButton",
    "WelcomeScreen",
    "clear_recent_projects",
    "load_recent_projects",
    "record_recent_project",
]
