"""Вкладка «Карта сюжета» на классических виджетах Qt.

``StoryMapWidget`` детерминированно раскладывает граф квестов: DFS рвёт
циклы, топологическая сортировка и longest-path layering ведут магистраль
``main_next``, а ``MapCanvas`` рисует карточки 250×135 и ортогональные
стрелки. ``DeleteQuestDialog`` показывает предпросмотр каскадного удаления.
"""

from __future__ import annotations

import heapq
from html import escape

from PySide6.QtCore import QEvent, QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygon
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from qt_studio.core.models import WorkspaceProject
from qt_studio.core.quest_deletion import analyze_cascade_delete

# ---------------------------------------------------------------------------
# Палитра карты. Меняется только здесь, в коде — без настроек в интерфейсе.
# ---------------------------------------------------------------------------
ROOT_NODE_HEX = "#f59e0b"
LEVEL_ONE_NODE_HEX = "#38bdf8"
WARFARE_BADGE_HEX = "#ef4444"
STORY_BADGE_HEX = "#0ea5e9"
SATURATION_DECAY_PER_DEPTH = 0.22
VALUE_DECAY_PER_DEPTH = 0.08
MIN_SATURATION_FACTOR = 0.20

#: Фиксированный размер карточки квеста.
CARD_W = 250
CARD_H = 135
CARD_WIDTH = CARD_W
CARD_HEIGHT = CARD_H

#: Неподвижная вертикальная ось симметрии холста.
CENTER_X = 800
LAYOUT_MARGIN = 24
HORIZONTAL_SPACING = 44
VERTICAL_SPACING = 36
COLUMN_GAP = HORIZONTAL_SPACING
SUBQUEST_ROW_GAP = 20
CONNECTOR_WIDTH = 48
ARROW_LENGTH = 10
ARROW_HALF_WIDTH = 6
#: Отдельная вертикальная полоса (“лейн”) для каждой Z-образной стрелки.
SUB_LANE_MARGIN = 14
SUB_LANE_STEP = 18
SUB_START_STEP = 12
#: Развод схождения магистрали: разные точки входа и высоты коридора.
MAIN_LANE_SPREAD = 60
MAIN_LANE_Y_STEP = 6
_CENTER_OFFSET = (CARD_W - 1) // 2


def _left_for_center(center_x: int) -> int:
    """Левый край карточки, у которой ``QRect.center().x()`` = center_x."""
    return int(center_x) - _CENTER_OFFSET

_MODE_LABELS = {"story": "STORY", "warfare": "WARFARE"}
_CARD_BASE_VALUE = 42
_CANVAS_HEX = "#11161d"
_TEXT_HEX = "#e8eef7"
_MUTED_HEX = "#a9b8c9"
_SIZE_TEXT = f"{CARD_WIDTH}x{CARD_HEIGHT}"


def _accent_for_depth(depth: int) -> QColor:
    """Акцент колена: 0 — янтарь, 1 — бирюза, дальше затухание."""
    depth = max(0, int(depth))
    if depth == 0:
        return QColor(ROOT_NODE_HEX)
    if depth == 1:
        return QColor(LEVEL_ONE_NODE_HEX)
    base = QColor(LEVEL_ONE_NODE_HEX)
    hue, saturation, value, alpha = base.getHsv()
    step = depth - 1
    factor = max(
        MIN_SATURATION_FACTOR,
        1.0 - SATURATION_DECAY_PER_DEPTH * step,
    )
    decayed_saturation = max(0, min(255, int(round(saturation * factor))))
    decayed_value = max(
        0,
        min(255, int(round(value * (1.0 - VALUE_DECAY_PER_DEPTH * step)))),
    )
    return QColor.fromHsv(hue, decayed_saturation, decayed_value, alpha)


def _card_fill_for_depth(depth: int) -> QColor:
    """Тёмная заливка карточки с насыщенностью акцента этого колена."""
    accent = _accent_for_depth(depth)
    hue, saturation, _value, alpha = accent.getHsv()
    value = max(24, _CARD_BASE_VALUE - 5 * max(0, int(depth)))
    return QColor.fromHsv(hue, saturation, value, alpha)


def _shorten(text: str, limit: int) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)].rstrip() + "…"


def _two_lines(text: str, width: int = 44) -> str:
    """Укладывает описание максимум в две строки."""
    words = " ".join(str(text or "").split()).split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        if not word:
            continue
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > width:
            lines.append(current)
            current = word
            if len(lines) == 2:
                break
        else:
            current = candidate
    if current and len(lines) < 2:
        lines.append(current)
    if not lines:
        return ""
    if len(lines) == 1:
        return lines[0]
    tail = lines[1]
    consumed = len(lines[0]) + 1 + len(tail)
    if consumed < len(" ".join(words)):
        tail = tail[: max(0, width - 1)].rstrip() + "…"
    return f"{lines[0]}\n{tail}"


class QuestCard(QFrame):
    """Карточка квеста фиксированного размера 250×135."""

    activated = Signal(int)

    def __init__(
        self,
        quest_index: int,
        quest,
        depth: int,
        relation: str = "root",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.quest_index = int(quest_index)
        self.quest = quest
        self.depth = max(0, int(depth))
        self.relation = relation
        self.link_direction = relation
        self.side = relation if relation in {"left", "right"} else "center"
        self.subtree_direction = "both"
        self.accent_color = _accent_for_depth(self.depth)
        self.fill_color = _card_fill_for_depth(self.depth)
        self._press_pos: QPoint | None = None
        self._press_moved = False
        self.delete_state = ""
        self.delete_badge: QLabel | None = None

        self.setObjectName("storyMapCard")
        self.setFrameShape(QFrame.NoFrame)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedSize(CARD_W, CARD_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(
            f"{quest.title_ru or quest.id}\n"
            f"ID: {quest.id}\n"
            f"Квестодатель: {quest.giver_npc or '—'}\n"
            f"Этапов: {len(quest.stages)}\n"
            f"Колено: {self.depth}\n"
            "Одинарный клик — открыть квест\n"
            "СКМ — перетаскивание карты"
        )
        self.setStyleSheet(
            "QFrame#storyMapCard {"
            f"background-color: {self.fill_color.name()};"
            f"border: 2px solid {self.accent_color.name()};"
            "border-radius: 7px;"
            "}"
        )

        mode = "warfare" if getattr(quest, "requires_warfare", False) else "story"
        role_text = (
            "Основной" if self.depth == 0 else f"Звено • Колено {self.depth}"
        )
        self.badges: list[QLabel] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(2)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(5)
        mode_badge = self._badge(
            _MODE_LABELS[mode],
            WARFARE_BADGE_HEX if mode == "warfare" else STORY_BADGE_HEX,
            "#ffffff",
            bold=True,
        )
        mode_badge.setFixedWidth(58)
        role_badge = self._badge(
            role_text,
            self.accent_color.name(),
            "#10151c",
            bold=True,
        )
        header.addWidget(mode_badge)
        header.addWidget(role_badge, 1)
        layout.addLayout(header)

        self.title_label = self._label(
            escape(_shorten(quest.title_ru or quest.id, 58)),
            _TEXT_HEX,
            10,
            bold=True,
        )
        self.title_label.setWordWrap(True)
        self.title_label.setMaximumHeight(30)
        layout.addWidget(self.title_label)

        self.meta_label = self._label(
            escape(
                _shorten(
                    f"NPC: {quest.giver_npc or '—'} · Этапов: {len(quest.stages)}",
                    46,
                )
            ),
            _MUTED_HEX,
            8,
        )
        layout.addWidget(self.meta_label)

        description_font = QFont(self.font())
        description_font.setPointSize(8)
        description_metrics = QFontMetrics(description_font)
        description = _two_lines(
            quest.descr_ru or "Описание в КПК не задано.", width=44
        )
        description_lines = [
            description_metrics.elidedText(
                line, Qt.ElideRight, CARD_WIDTH - 24
            )
            for line in description.splitlines()[:2]
        ]
        self.description_label = self._label(
            escape("\n".join(description_lines)), _MUTED_HEX, 8
        )
        self.description_label.setFont(description_font)
        self.description_label.setWordWrap(False)
        self.description_label.setFixedHeight(
            max(20, description_metrics.lineSpacing() * 2)
        )
        self.description_label.setMaximumHeight(32)
        self.description_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(self.description_label, 1)

    def _label(
        self,
        text: str,
        color: str,
        point_size: int,
        bold: bool = False,
    ) -> QLabel:
        label = QLabel(text, self)
        label.setTextFormat(Qt.PlainText)
        label.setStyleSheet(
            f"color: {color}; background: transparent; border: none;"
            f"font-size: {point_size}pt;"
            f"font-weight: {'700' if bold else '400'};"
        )
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        return label

    def _badge(
        self,
        text: str,
        background: str,
        foreground: str,
        bold: bool = False,
    ) -> QLabel:
        label = QLabel(text, self)
        label.setAlignment(Qt.AlignCenter)
        label.setFixedHeight(16)
        label.setStyleSheet(
            f"color: {foreground}; background-color: {background};"
            "border: none; border-radius: 3px; padding: 0 4px;"
            f"font-size: 7pt; font-weight: {'700' if bold else '400'};"
        )
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.badges.append(label)
        return label

    def set_delete_highlight(self, state: str) -> None:
        """Подсвечивает карточку в режиме предпросмотра удаления."""
        state = state if state in {"delete", "parent"} else ""
        self.delete_state = state
        if self.delete_badge is not None:
            self.delete_badge.setParent(None)
            self.delete_badge.deleteLater()
            self.delete_badge = None
        if not state:
            self.setStyleSheet(
                "QFrame#storyMapCard {"
                f"background-color: {self.fill_color.name()};"
                f"border: 2px solid {self.accent_color.name()};"
                "border-radius: 7px;"
                "}"
            )
            return
        if state == "delete":
            border = "#ef4444"
            text = "🗑 БУДЕТ УДАЛЕНО"
            background = "#ef4444"
            foreground = "#ffffff"
        else:
            border = "#f59e0b"
            text = "✂ Отвяжется от удаляемого"
            background = "#f59e0b"
            foreground = "#1f2937"
        self.setStyleSheet(
            "QFrame#storyMapCard {"
            f"background-color: {self.fill_color.name()};"
            f"border: 3px solid {border};"
            "border-radius: 7px;"
            "}"
        )
        badge = QLabel(text, self)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"color: {foreground}; background-color: {background};"
            "border: none; border-radius: 3px; padding: 0 3px;"
            "font-size: 7pt; font-weight: 700;"
        )
        badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        badge.setGeometry(8, CARD_H - 20, CARD_W - 16, 15)
        badge.raise_()
        badge.show()
        self.delete_badge = badge

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Запоминает точку нажатия, чтобы отличить клик от перетаскивания."""
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
            self._press_moved = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Помечает сдвиг мыши больше 4 px как перетаскивание."""
        if self._press_pos is not None and event.buttons() & Qt.LeftButton:
            delta = event.position().toPoint() - self._press_pos
            if delta.manhattanLength() > 4:
                self._press_moved = True
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Одинарный клик левой кнопкой открывает квест."""
        if event.button() == Qt.LeftButton:
            start = self._press_pos
            moved = self._press_moved
            if start is not None:
                delta = event.position().toPoint() - start
                if delta.manhattanLength() > 4:
                    moved = True
            self._press_pos = None
            self._press_moved = False
            if not moved:
                self.activated.emit(self.quest_index)
                event.accept()
                return
        super().mouseReleaseEvent(event)


class MapCanvas(QWidget):
    """Единый холст: карточки по точным координатам и стрелки в ``paintEvent``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.edges: list[tuple[QuestCard, QuestCard, str, QColor]] = []
        self.setObjectName("storyMapCanvas")
        self.setStyleSheet(
            f"QWidget#storyMapCanvas {{ background: {_CANVAS_HEX}; }}"
        )

    def add_card(self, card: QuestCard) -> None:
        """Показывает карточку на уже видимом холсте и поднимает её над стрелками."""
        card.setParent(self)
        card.show()
        card.raise_()

    def clear_cards(self) -> None:
        """Чисто убирает старые карточки перед пересборкой холста."""
        for card in self.findChildren(QuestCard):
            card.hide()
            card.setParent(None)
            card.deleteLater()

    def add_edge(
        self,
        parent: QuestCard,
        child: QuestCard,
        kind: str,
        color: QColor,
    ) -> None:
        """Регистрирует связь для отрисовки ортогональной стрелки."""
        self.edges.append((parent, child, kind, QColor(color)))

    def clear_edges(self) -> None:
        self.edges = []

    def _draw_arrow(self, painter: QPainter, tip: QPoint, direction: str) -> None:
        if direction == "down":
            points = [
                tip,
                QPoint(tip.x() - ARROW_HALF_WIDTH, tip.y() - ARROW_LENGTH),
                QPoint(tip.x() + ARROW_HALF_WIDTH, tip.y() - ARROW_LENGTH),
            ]
        elif direction == "left":
            points = [
                tip,
                QPoint(tip.x() + ARROW_LENGTH, tip.y() - ARROW_HALF_WIDTH),
                QPoint(tip.x() + ARROW_LENGTH, tip.y() + ARROW_HALF_WIDTH),
            ]
        else:  # right
            points = [
                tip,
                QPoint(tip.x() - ARROW_LENGTH, tip.y() - ARROW_HALF_WIDTH),
                QPoint(tip.x() - ARROW_LENGTH, tip.y() + ARROW_HALF_WIDTH),
            ]
        painter.drawPolygon(QPolygon(points))

    def _main_edge_lanes(self) -> dict[tuple[int, int], tuple[int, int]]:
        """Индекс и число магистральных стрелок, сходящихся в один квест."""
        groups: dict[int, list[tuple[QuestCard, QuestCard]]] = {}
        for parent, child, kind, _color in self.edges:
            if kind != "main":
                continue
            groups.setdefault(child.quest_index, []).append((parent, child))
        lanes: dict[tuple[int, int], tuple[int, int]] = {}
        for items in groups.values():
            items.sort(
                key=lambda pair: pair[0].geometry().center().x()
            )
            total = len(items)
            for position, (parent, child) in enumerate(items):
                lanes[(parent.quest_index, child.quest_index)] = (
                    position,
                    total,
                )
        return lanes

    def _main_edge_segments(
        self,
        parent: QuestCard,
        child: QuestCard,
        lane_index: int = 0,
        lane_count: int = 1,
    ) -> tuple[list[tuple[QPoint, QPoint]], QPoint]:
        """Три ортогональных отрезка и точка острия магистральной стрелки."""
        parent_rect = parent.geometry()
        child_rect = child.geometry()
        start = QPoint(parent_rect.center().x(), parent_rect.bottom())
        end_x = child_rect.center().x()
        mid_y = (start.y() + child_rect.top()) // 2
        if lane_count > 1:
            offset = lane_index - (lane_count - 1) / 2
            spread = min(MAIN_LANE_SPREAD, CARD_W // (lane_count + 1))
            end_x += round(offset * spread)
            mid_y += round(offset * MAIN_LANE_Y_STEP)
            mid_y = max(start.y() + 2, min(child_rect.top() - 2, mid_y))
        end = QPoint(end_x, child_rect.top())
        segments = [
            (start, QPoint(start.x(), mid_y)),
            (QPoint(start.x(), mid_y), QPoint(end.x(), mid_y)),
            (QPoint(end.x(), mid_y), end),
        ]
        return segments, end

    def _draw_main_edge(
        self,
        painter: QPainter,
        parent: QuestCard,
        child: QuestCard,
        lane_index: int = 0,
        lane_count: int = 1,
    ) -> None:
        segments, end = self._main_edge_segments(
            parent, child, lane_index, lane_count
        )
        for start, finish in segments:
            painter.drawLine(start, finish)
        self._draw_arrow(painter, end, "down")

    def main_edge_paths(
        self,
    ) -> list[tuple[str, str, list[tuple[QPoint, QPoint]]]]:
        """Возвращает геометрию магистральных стрелок для проверок."""
        lanes = self._main_edge_lanes()
        paths: list[tuple[str, str, list[tuple[QPoint, QPoint]]]] = []
        for parent, child, kind, _color in self.edges:
            if kind != "main":
                continue
            lane_index, lane_count = lanes.get(
                (parent.quest_index, child.quest_index), (0, 1)
            )
            segments, _end = self._main_edge_segments(
                parent, child, lane_index, lane_count
            )
            paths.append((parent.quest.id, child.quest.id, segments))
        return paths

    def _sub_edge_lanes(self) -> dict[tuple[int, int], tuple[int, int]]:
        """Индекс и число стрелок для каждого родителя и стороны крыла."""
        groups: dict[tuple[int, str], list[tuple[QuestCard, QuestCard]]] = {}
        for parent, child, kind, _color in self.edges:
            if kind != "sub":
                continue
            side = (
                "left"
                if child.geometry().center().x() < parent.geometry().center().x()
                else "right"
            )
            groups.setdefault((parent.quest_index, side), []).append(
                (parent, child)
            )
        lanes: dict[tuple[int, int], tuple[int, int]] = {}
        for items in groups.values():
            items.sort(key=lambda pair: pair[1].geometry().center().y())
            total = len(items)
            for position, (parent, child) in enumerate(items):
                lanes[(parent.quest_index, child.quest_index)] = (
                    position,
                    total,
                )
        return lanes

    def _draw_sub_edge(
        self,
        painter: QPainter,
        parent: QuestCard,
        child: QuestCard,
        lane_index: int = 0,
        lane_count: int = 1,
    ) -> None:
        parent_rect = parent.geometry()
        child_rect = child.geometry()
        if child_rect.center().x() < parent_rect.center().x():
            start_x = parent_rect.left()
            end_x = child_rect.right()
            gap = max(1, start_x - end_x)
            direction = "left"
        else:
            start_x = parent_rect.right()
            end_x = child_rect.left()
            gap = max(1, end_x - start_x)
            direction = "right"

        # Каждая стрелка получает свою вертикальную полосу в коридоре,
        # поэтому три дочерних звена больше не сливаются в один отрезок.
        margin = min(SUB_LANE_MARGIN, max(2, gap // 4))
        if lane_count > 1:
            usable = max(0, gap - 2 * margin)
            lane_offset = margin + round(
                lane_index * usable / (lane_count - 1)
            )
        else:
            lane_offset = gap // 2
        if direction == "left":
            lane_x = end_x + lane_offset
        else:
            lane_x = end_x - lane_offset

        # Точки выхода из родителя тоже разводим по высоте: траектории
        # не делят общий горизонтальный или вертикальный участок.
        if lane_count > 1:
            span = min(
                CARD_H - 24,
                (lane_count - 1) * SUB_START_STEP,
            )
            offset = round(
                (lane_index - (lane_count - 1) / 2)
                * (span / (lane_count - 1))
            )
        else:
            offset = 0
        start_y = parent_rect.center().y() + offset
        start_y = max(
            parent_rect.top() + 6,
            min(parent_rect.bottom() - 6, start_y),
        )
        end_y = child_rect.center().y()

        painter.drawLine(start_x, start_y, lane_x, start_y)
        painter.drawLine(lane_x, start_y, lane_x, end_y)
        painter.drawLine(lane_x, end_y, end_x, end_y)
        self._draw_arrow(painter, QPoint(end_x, end_y), direction)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(_CANVAS_HEX))
        painter.setRenderHint(QPainter.Antialiasing, True)
        lanes = self._sub_edge_lanes()
        main_lanes = self._main_edge_lanes()
        for parent, child, kind, color in self.edges:
            pen = QPen(color, 2)
            pen.setCapStyle(Qt.FlatCap)
            pen.setJoinStyle(Qt.MiterJoin)
            painter.setPen(pen)
            painter.setBrush(color)
            if kind == "main":
                lane_index, lane_count = main_lanes.get(
                    (parent.quest_index, child.quest_index), (0, 1)
                )
                self._draw_main_edge(
                    painter,
                    parent,
                    child,
                    lane_index,
                    lane_count,
                )
            else:
                lane_index, lane_count = lanes.get(
                    (parent.quest_index, child.quest_index), (0, 1)
                )
                self._draw_sub_edge(
                    painter,
                    parent,
                    child,
                    lane_index,
                    lane_count,
                )
        painter.end()
        super().paintEvent(event)


class StoryMapWidget(QWidget):
    """Карта сюжета: магистраль по слоям и поддеревья звеньев."""

    quest_open_requested = Signal(int)

    def __init__(
        self,
        workspace: WorkspaceProject | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.card_items: list[QuestCard] = []
        self.edge_items: list[tuple[QuestCard, QuestCard, str, QColor]] = []
        self.backbone_cards: list[QuestCard] = []
        self.card_by_quest: dict[int, QuestCard] = {}
        self.card_depths: list[int] = []
        self._card_indexes: list[int] = []
        self._links_cache: list[tuple[int, int, str]] = []
        self.center_x = CENTER_X
        self._panning = False
        self._pan_start_global = QPoint()
        self._pan_start_h = 0
        self._pan_start_v = 0
        self._delete_quest_ids: set[str] = set()
        self._delete_parent_ids: set[str] = set()
        self._delete_preview = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)

        header = QHBoxLayout()
        hint = QLabel(
            "Одинарный клик по карточке открывает квест · "
            "СКМ — перетаскивание карты",
            self,
        )
        hint.setObjectName("mutedLabel")
        self.refresh_button = QPushButton("Обновить схему", self)
        self.refresh_button.setObjectName("secondaryButton")
        self.fit_button = QPushButton("В начало", self)
        self.fit_button.setObjectName("secondaryButton")
        header.addWidget(hint)
        header.addStretch(1)
        header.addWidget(self.refresh_button)
        header.addWidget(self.fit_button)
        layout.addLayout(header)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("storyMapScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setStyleSheet(
            "QScrollArea#storyMapScroll { background: #11161d; border: none; }"
        )
        self.canvas = MapCanvas()
        self.scroll_area.setWidget(self.canvas)
        self._install_pan_filters()
        layout.addWidget(self.scroll_area, 1)

        self.refresh_button.clicked.connect(self.refresh)
        self.fit_button.clicked.connect(self.fit_view)

        self.refresh()

    # ------------------------------------------------------------------
    # Публичный API
    # ------------------------------------------------------------------

    def set_workspace(self, workspace: WorkspaceProject) -> None:
        """Подключает новую рабочую зону и перестраивает карту."""
        self.workspace = workspace
        self.refresh()

    def set_project(self, workspace: WorkspaceProject) -> None:
        """Псевдоним :meth:`set_workspace` для внешних интеграций."""
        self.set_workspace(workspace)

    @property
    def card_count(self) -> int:
        """Количество карточек квестов на карте."""
        return len(self.card_items)

    @property
    def cards(self) -> list[QuestCard]:
        """Псевдоним списка карточек для внешних проверок."""
        return self.card_items

    @property
    def arrows(self) -> list[tuple[QuestCard, QuestCard, str, QColor]]:
        """Псевдоним списка связей (стрелок) карты."""
        return self.edge_items

    def open_quest(self, index: int) -> None:
        """Запрашивает открытие квеста по индексу рабочей зоны."""
        if self._delete_preview:
            return
        if self.workspace is not None and 0 <= index < len(self.workspace.quests):
            self.quest_open_requested.emit(index)

    def set_delete_highlight_ids(
        self,
        quest_ids: set[str],
        parent_ids: set[str] | None = None,
    ) -> None:
        """Включает режим предпросмотра удаления и подсвечивает карточки."""
        self._delete_quest_ids = {str(item) for item in quest_ids or set()}
        self._delete_parent_ids = {
            str(item) for item in (parent_ids or set())
        }
        self._delete_preview = True
        self._apply_delete_highlights()

    def clear_delete_highlight(self) -> None:
        """Выключает режим предпросмотра удаления."""
        self._delete_quest_ids = set()
        self._delete_parent_ids = set()
        self._delete_preview = False
        self._apply_delete_highlights()

    def _apply_delete_highlights(self) -> None:
        for card in self.card_items:
            quest_id = str(getattr(card.quest, "id", "") or "")
            if quest_id in self._delete_quest_ids:
                card.set_delete_highlight("delete")
            elif quest_id in self._delete_parent_ids:
                card.set_delete_highlight("parent")
            else:
                card.set_delete_highlight("")

    def scroll_to_quest(self, quest_id: str) -> None:
        """Прокручивает схему к карточке указанного квеста."""
        for card in self.card_items:
            if str(getattr(card.quest, "id", "") or "") == str(quest_id):
                self.scroll_area.ensureWidgetVisible(card, 60, 60)
                return

    def fit_view(self) -> None:
        """Возвращает прокрутку карты в начало."""
        self.scroll_area.horizontalScrollBar().setValue(0)
        self.scroll_area.verticalScrollBar().setValue(0)

    def _install_pan_filters(self) -> None:
        """Перехватывает СКМ на холсте, вьюпорте и карточках."""
        for widget in (self.scroll_area.viewport(), self.canvas):
            widget.installEventFilter(self)

    @staticmethod
    def _mouse_global(event) -> QPoint:
        """Глобальная позиция мыши для плавного панорамирования."""
        position = getattr(event, "globalPosition", None)
        if position is not None:
            return position().toPoint()
        return event.globalPos()

    def _begin_pan(self, watched: QWidget, event) -> None:
        self._panning = True
        self._pan_start_global = self._mouse_global(event)
        self._pan_start_h = self.scroll_area.horizontalScrollBar().value()
        self._pan_start_v = self.scroll_area.verticalScrollBar().value()
        self.scroll_area.viewport().setCursor(Qt.ClosedHandCursor)
        self.canvas.setCursor(Qt.ClosedHandCursor)
        watched.setCursor(Qt.ClosedHandCursor)

    def _end_pan(self, watched: QWidget) -> None:
        self._panning = False
        self.scroll_area.viewport().setCursor(Qt.ArrowCursor)
        self.canvas.setCursor(Qt.ArrowCursor)
        if isinstance(watched, QuestCard):
            watched.setCursor(Qt.PointingHandCursor)
        else:
            watched.setCursor(Qt.ArrowCursor)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt API)
        """Панорамирует карту при зажатой средней кнопке мыши."""
        event_type = event.type()
        if (
            event_type == QEvent.MouseButtonPress
            and event.button() == Qt.MiddleButton
        ):
            self._begin_pan(watched, event)
            event.accept()
            return True
        if event_type == QEvent.MouseMove and self._panning:
            delta = self._mouse_global(event) - self._pan_start_global
            self.scroll_area.horizontalScrollBar().setValue(
                self._pan_start_h - delta.x()
            )
            self.scroll_area.verticalScrollBar().setValue(
                self._pan_start_v - delta.y()
            )
            event.accept()
            return True
        if (
            event_type == QEvent.MouseButtonRelease
            and event.button() == Qt.MiddleButton
            and self._panning
        ):
            self._end_pan(watched)
            event.accept()
            return True
        return super().eventFilter(watched, event)

    # ------------------------------------------------------------------
    # Граф связей и алгоритмы
    # ------------------------------------------------------------------

    def _quest_actions(self, quest) -> list[dict]:
        """Собирает все действия квеста, включая этапы и диалоги."""
        actions: list[dict] = []

        def collect(items) -> None:
            for item in items or []:
                if isinstance(item, dict):
                    actions.append(item)

        def collect_dialog(dialog) -> None:
            if dialog is None:
                return
            seen: set[int] = set()

            def walk(node) -> None:
                if node is None or id(node) in seen:
                    return
                seen.add(id(node))
                collect(getattr(node, "actions", None))
                for child in getattr(node, "children", None) or []:
                    walk(child)

            for root in getattr(dialog, "phrases", None) or []:
                walk(root)

        collect(getattr(quest, "on_init_actions", None))
        collect(getattr(quest, "on_complete_actions", None))
        collect(getattr(quest, "on_fail_actions", None))
        collect_dialog(getattr(quest, "take_dialog", None))
        for stage in getattr(quest, "stages", None) or []:
            collect(getattr(stage, "start_actions", None))
            for dialog in getattr(stage, "dialogs", None) or []:
                collect_dialog(dialog)
        return actions

    def _links(self) -> list[tuple[int, int, str]]:
        """Возвращает рёбра ``(родитель, потомок, роль)`` без дублей."""
        if self.workspace is None:
            return []
        quests = self.workspace.quests
        index_by_id = {
            str(getattr(quest, "id", "") or ""): index
            for index, quest in enumerate(quests)
        }
        result: list[tuple[int, int, str]] = []
        seen: set[tuple[int, int]] = set()

        def add(previous: int, following: int, role: str) -> None:
            if previous == following or (previous, following) in seen:
                return
            seen.add((previous, following))
            result.append((previous, following, role))

        # Только явные переходы start_next_quest. give_task — это выдача
        # текущего задания, а не ребро графа сюжета.
        for index, quest in enumerate(quests):
            for action in self._quest_actions(quest):
                if str(action.get("type") or "") != "start_next_quest":
                    continue
                target = str(
                    action.get("target_quest_id")
                    or action.get("task_id")
                    or action.get("quest_id")
                    or ""
                ).strip()
                following = index_by_id.get(target)
                if following is None:
                    continue
                role = str(action.get("link_role") or "main_next").strip()
                if role not in {"main_next", "subquest"}:
                    role = "main_next"
                add(index, following, role)

        # Классическая цепочка по инфопоршням complete_info → available_info.
        for following, quest in enumerate(quests):
            available = str(getattr(quest, "available_info", "") or "").strip()
            if not available:
                continue
            for previous, candidate in enumerate(quests):
                if previous == following:
                    continue
                if candidate.effective_complete_info() == available:
                    add(previous, following, "main_next")

        # Явные связки GiveInfo(Q1) → HasInfo(Q2) между разными квестами.
        produced: dict[int, set[str]] = {}
        consumed: dict[int, set[str]] = {}

        def collect_conditions(dialog, target: set[str]) -> None:
            if dialog is None:
                return
            for item in getattr(dialog, "preconditions", None) or []:
                if str(item.get("type") or "") in {
                    "has_info",
                    "dont_has_info",
                }:
                    info = str(item.get("info") or "").strip()
                    if info:
                        target.add(info)
            for root in getattr(dialog, "phrases", None) or []:
                for node in root.walk():
                    for item in getattr(node, "conditions", None) or []:
                        if str(item.get("type") or "") in {
                            "has_info",
                            "dont_has_info",
                        }:
                            info = str(item.get("info") or "").strip()
                            if info:
                                target.add(info)

        for index, quest in enumerate(quests):
            produced[index] = {
                str(action.get("info") or "").strip()
                for action in self._quest_actions(quest)
                if str(action.get("type") or "") == "give_info"
                and str(action.get("info") or "").strip()
            }
            infos: set[str] = set()
            collect_conditions(getattr(quest, "take_dialog", None), infos)
            for stage in getattr(quest, "stages", None) or []:
                for dialog in getattr(stage, "dialogs", None) or []:
                    collect_conditions(dialog, infos)
            consumed[index] = infos

        for following in range(len(quests)):
            for previous in range(len(quests)):
                if previous == following:
                    continue
                if produced.get(previous, set()) & consumed.get(
                    following, set()
                ):
                    add(previous, following, "main_next")
        return result

    def _break_cycles(
        self, links: list[tuple[int, int, str]], count: int
    ) -> list[tuple[int, int, str]]:
        """Трёхцветный DFS: отбрасывает рёбра, ведущие в GRAY-вершину."""
        adjacency: dict[int, list[tuple[int, str]]] = {
            index: [] for index in range(count)
        }
        for previous, following, role in links:
            adjacency.setdefault(previous, []).append((following, role))

        color = [0] * count  # 0 = WHITE, 1 = GRAY, 2 = BLACK
        kept: list[tuple[int, int, str]] = []
        for start in range(count):
            if color[start] != 0:
                continue
            color[start] = 1
            stack: list[tuple[int, int]] = [(start, 0)]
            while stack:
                node, position = stack[-1]
                edges = adjacency.get(node, [])
                if position >= len(edges):
                    color[node] = 2
                    stack.pop()
                    continue
                following, role = edges[position]
                stack[-1] = (node, position + 1)
                if color[following] == 1:  # GRAY -> GRAY: обратное ребро
                    continue
                if 0 <= following < count:
                    kept.append((node, following, role))
                if color[following] == 0:
                    color[following] = 1
                    stack.append((following, 0))
        return kept

    def _main_layers(
        self, links: list[tuple[int, int, str]], count: int
    ) -> list[list[int]]:
        """Kahn + longest path: слои магистрали от корней вниз."""
        main_edges = [
            (previous, following)
            for previous, following, role in links
            if role == "main_next"
        ]
        touched = {index for edge in main_edges for index in edge}
        incoming_all = {following for _previous, following, _role in links}
        graph_roots = [
            index
            for index in range(count)
            if index not in incoming_all
            and any(previous == index for previous, _following, _role in links)
        ]
        main_nodes = touched | set(graph_roots)
        if not main_nodes:
            return []

        adjacency: dict[int, list[int]] = {index: [] for index in main_nodes}
        indegree = {index: 0 for index in main_nodes}
        for previous, following in main_edges:
            if previous not in main_nodes or following not in main_nodes:
                continue
            adjacency[previous].append(following)
            indegree[following] += 1

        layer = {index: 0 for index in main_nodes}
        queue = [index for index in main_nodes if indegree[index] == 0]
        heapq.heapify(queue)
        order: list[int] = []
        while queue:
            node = heapq.heappop(queue)
            order.append(node)
            for following in sorted(adjacency[node]):
                layer[following] = max(layer[following], layer[node] + 1)
                indegree[following] -= 1
                if indegree[following] == 0:
                    heapq.heappush(queue, following)

        # На случай изолированного магистрального компонента после разрыва.
        for index in main_nodes:
            if index not in order:
                layer.setdefault(index, 0)

        rows: dict[int, list[int]] = {}
        for index in main_nodes:
            rows.setdefault(layer.get(index, 0), []).append(index)
        return [sorted(rows[key]) for key in sorted(rows)]

    def _subquest_adjacency(
        self, links: list[tuple[int, int, str]]
    ) -> dict[int, list[int]]:
        adjacency: dict[int, list[int]] = {}
        for previous, following, role in links:
            if role != "subquest":
                continue
            adjacency.setdefault(previous, []).append(following)
        for children in adjacency.values():
            children.sort()
        return adjacency

    # ------------------------------------------------------------------
    # Отрисовка
    # ------------------------------------------------------------------

    def _make_card(
        self, index: int, depth: int, relation: str
    ) -> QuestCard:
        quest = self.workspace.quests[index]
        card = QuestCard(index, quest, depth, relation, self.canvas)
        card.activated.connect(self.open_quest)
        card.installEventFilter(self)
        self.card_items.append(card)
        self.card_by_quest[index] = card
        self._card_indexes.append(index)
        self.card_depths.append(max(0, int(depth)))
        return card

    def _add_label(self, text: str, x: int, y: int, width: int, height: int,
                   *, bold: bool = False) -> QLabel:
        label = QLabel(text, self.canvas)
        label.setStyleSheet(
            f"color: {_MUTED_HEX}; background: transparent; border: none;"
            f"font-size: {'10' if bold else '9'}pt;"
            f"font-weight: {'700' if bold else '400'};"
        )
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        label.setGeometry(x, y, width, height)
        return label

    def _empty_state(self, text: str) -> None:
        self._add_label(text, 0, 0, 800, 400)
        label = self.canvas.findChildren(QLabel)[-1]
        label.setAlignment(Qt.AlignCenter)
        font = QFont(label.font())
        font.setPointSize(11)
        label.setFont(font)

    def _section_title(self, text: str, y: int) -> None:
        self._add_label(text, LAYOUT_MARGIN, y, 640, 24, bold=True)

    def refresh(self) -> None:
        """Полностью пересобирает карту из текущей рабочей зоны."""
        old_canvas = self.scroll_area.takeWidget()
        if old_canvas is not None:
            self.canvas.clear_cards()
            old_canvas.setParent(None)
            old_canvas.deleteLater()

        self.card_items = []
        self.edge_items = []
        self.backbone_cards = []
        self.card_by_quest = {}
        self.card_depths = []
        self._card_indexes = []

        self.canvas = MapCanvas()
        self.center_x = CENTER_X
        self.scroll_area.setWidget(self.canvas)
        self._install_pan_filters()

        if self.workspace is None or not self.workspace.quests:
            self.canvas.setMinimumSize(800, 400)
            self.canvas.resize(800, 400)
            self._empty_state("В проекте пока нет квестов.")
            self._finalize_cards()
            return

        count = len(self.workspace.quests)
        raw_links = self._links()
        links = self._break_cycles(raw_links, count)
        self._links_cache = links
        layers = self._main_layers(links, count)
        sub_adjacency = self._subquest_adjacency(links)
        main_edges = [
            (previous, following)
            for previous, following, role in links
            if role == "main_next"
        ]
        main_nodes = {index for layer in layers for index in layer}
        main_children = {index for _previous, index in main_edges}
        main_nodes |= main_children

        # Лес звеньев: каждый подквест принадлежит ровно одному родителю.
        claimed: set[int] = set(main_nodes)
        sub_children: dict[int, list[int]] = {}

        def build_forest(node: int) -> None:
            kids = [
                child
                for child in sub_adjacency.get(node, [])
                if child not in claimed
            ]
            for child in kids:
                claimed.add(child)
            sub_children[node] = kids
            for child in kids:
                build_forest(child)

        for layer_nodes in layers:
            for node in layer_nodes:
                build_forest(node)

        # Post-order: габариты поддеревьев звеньев снизу вверх.
        heights: dict[int, int] = {}

        def subtree_height(node: int) -> int:
            if node in heights:
                return heights[node]
            kids = sub_children.get(node, [])
            if not kids:
                heights[node] = CARD_H
                return heights[node]
            total = sum(subtree_height(child) for child in kids)
            total += SUBQUEST_ROW_GAP * max(0, len(kids) - 1)
            heights[node] = max(CARD_H, total)
            return heights[node]

        for node in sub_children:
            subtree_height(node)

        columns: dict[int, int] = {}

        def chain_columns(node: int) -> int:
            if node in columns:
                return columns[node]
            kids = sub_children.get(node, [])
            if not kids:
                columns[node] = 1
            else:
                columns[node] = 1 + max(chain_columns(child) for child in kids)
            return columns[node]

        def wing_columns(children: list[int]) -> int:
            if not children:
                return 0
            return max(chain_columns(child) for child in children)

        def greedy_partition(children: list[int]) -> tuple[list[int], list[int]]:
            weighted = sorted(
                children, key=lambda child: (-heights.get(child, CARD_H), child)
            )
            left: list[int] = []
            right: list[int] = []
            left_height = 0
            right_height = 0
            for child in weighted:
                height = heights.get(child, CARD_H)
                if left_height <= right_height:
                    left.append(child)
                    left_height += height + SUBQUEST_ROW_GAP
                else:
                    right.append(child)
                    right_height += height + SUBQUEST_ROW_GAP
            left.sort()
            right.sort()
            return left, right

        # Направление крыльев: у левого магистрального квеста — только влево,
        # у правого — только вправо, чтобы ветки не пересекали центр.
        plan: dict[int, tuple[str, list[int], list[int]]] = {}
        for layer_nodes in layers:
            size = len(layer_nodes)
            for position, node in enumerate(layer_nodes):
                children = list(sub_children.get(node, []))
                if size == 1:
                    left, right = greedy_partition(children)
                elif position < size / 2:
                    left, right = children, []
                elif position >= (size + 1) // 2:
                    left, right = [], children
                else:
                    left, right = greedy_partition(children)
                if not left and right:
                    direction = "right"
                elif left and not right:
                    direction = "left"
                elif left and right:
                    direction = "both"
                else:
                    direction = "both"
                plan[node] = (direction, left, right)

        main_wing_children = max(
            (
                max(len(left), len(right))
                for _direction, left, right in plan.values()
            ),
            default=0,
        )
        nested_wing_children = max(
            (
                len(kids)
                for node, kids in sub_children.items()
                if node not in main_nodes
            ),
            default=0,
        )
        max_wing_children = max(main_wing_children, nested_wing_children)
        column_gap = max(
            COLUMN_GAP,
            2 * SUB_LANE_MARGIN
            + max(0, max_wing_children - 1) * SUB_LANE_STEP,
        )

        positions: dict[int, tuple[int, int]] = {}
        depth_by_id: dict[int, int] = {node: 0 for node in main_nodes}
        side_by_id: dict[int, str] = {node: "center" for node in main_nodes}
        relation_by_id: dict[int, str] = {}
        subtree_direction: dict[int, str] = {}

        def place_subtree(node: int, side: str, depth: int, x: int, y: int) -> None:
            positions[node] = (x, y)
            depth_by_id[node] = depth
            side_by_id[node] = side
            relation_by_id[node] = side
            kids = sub_children.get(node, [])
            if not kids:
                return
            if side == "left":
                child_x = x - column_gap - CARD_W
            else:
                child_x = x + CARD_W + column_gap
            child_y = y
            for child in kids:
                place_subtree(child, side, depth + 1, child_x, child_y)
                child_y += heights[child] + SUBQUEST_ROW_GAP

        def place_wing(
            parent_x: int, parent_y: int, children: list[int], side: str
        ) -> None:
            if not children:
                return
            if side == "left":
                child_x = parent_x - column_gap - CARD_W
            else:
                child_x = parent_x + CARD_W + column_gap
            child_y = parent_y
            for child in children:
                place_subtree(child, side, 1, child_x, child_y)
                child_y += heights[child] + SUBQUEST_ROW_GAP

        def stack_height(children: list[int]) -> int:
            if not children:
                return 0
            total = sum(heights[child] for child in children)
            total += SUBQUEST_ROW_GAP * (len(children) - 1)
            return total

        layer_top = LAYOUT_MARGIN
        for layer_nodes in layers:
            size = len(layer_nodes)
            if size == 1:
                xs = [CENTER_X]
            else:
                middle = size // 2
                spacing = CARD_W + column_gap
                if size % 2 == 1:
                    _direction, left, right = plan[layer_nodes[middle]]
                    inward = max(wing_columns(left), wing_columns(right))
                    if inward:
                        spacing = (
                            CARD_W
                            + 2 * column_gap
                            + inward * (CARD_W + column_gap)
                        )
                if size % 2 == 1:
                    offsets = [(position - middle) * spacing for position in range(size)]
                else:
                    offsets = [
                        (position - (size - 1) / 2) * spacing
                        for position in range(size)
                    ]
                xs = [int(round(CENTER_X + offset)) for offset in offsets]

            for node, center_x in zip(layer_nodes, xs):
                left = _left_for_center(center_x)
                positions[node] = (left, layer_top)
                relation_by_id[node] = (
                    "down" if node in main_children else "root"
                )
                direction, left_children, right_children = plan[node]
                subtree_direction[node] = direction
                place_wing(left, layer_top, left_children, "left")
                place_wing(left, layer_top, right_children, "right")

            layer_height = max(
                max(
                    CARD_H,
                    stack_height(plan[node][1]),
                    stack_height(plan[node][2]),
                )
                for node in layer_nodes
            )
            layer_top += layer_height + VERTICAL_SPACING

        leftover = [index for index in range(count) if index not in positions]
        title_y = layer_top
        if leftover:
            if layers:
                self._section_title("Отдельные / непривязанные квесты", title_y)
                layer_top += 32
            per_row = min(4, max(1, len(leftover)))
            for start in range(0, len(leftover), per_row):
                row = leftover[start : start + per_row]
                size = len(row)
                spacing = CARD_W + column_gap
                offsets = [
                    (position - (size - 1) / 2) * spacing
                    for position in range(size)
                ]
                for node, offset in zip(row, offsets):
                    x = _left_for_center(int(round(CENTER_X + offset)))
                    positions[node] = (x, layer_top)
                    depth_by_id[node] = 0
                    side_by_id[node] = "center"
                    relation_by_id[node] = "root"
                layer_top += CARD_H + VERTICAL_SPACING

        if not layers and not leftover:
            self.canvas.setMinimumSize(800, 400)
            self.canvas.resize(800, 400)
            self._empty_state("Не удалось построить карту сюжета.")
            self._finalize_cards()
            return

        min_x = min(x for x, _y in positions.values())
        shift = 0
        if min_x < LAYOUT_MARGIN:
            shift = LAYOUT_MARGIN - min_x
            positions = {
                index: (x + shift, y) for index, (x, y) in positions.items()
            }
            self.center_x += shift

        for index, (x, y) in positions.items():
            card = self._make_card(
                index, depth_by_id[index], relation_by_id[index]
            )
            card.side = side_by_id[index]
            if index in subtree_direction:
                card.subtree_direction = subtree_direction[index]
                self.backbone_cards.append(card)
            card.setGeometry(x, y, CARD_W, CARD_H)
            self.canvas.add_card(card)

        max_x = max(x + CARD_W for x, _y in positions.values())
        max_y = max(y + CARD_H for _x, y in positions.values())
        canvas_width = max(self.center_x * 2, max_x + LAYOUT_MARGIN)
        canvas_height = max(400, max_y + LAYOUT_MARGIN)
        self.canvas.setMinimumSize(canvas_width, canvas_height)
        self.canvas.resize(canvas_width, canvas_height)

        for previous, following, role in links:
            parent_card = self.card_by_quest.get(previous)
            child_card = self.card_by_quest.get(following)
            if parent_card is None or child_card is None:
                continue
            kind = "main" if role == "main_next" else "sub"
            color = parent_card.accent_color
            self.canvas.add_edge(parent_card, child_card, kind, color)
            self.edge_items.append((parent_card, child_card, kind, color))

        self._finalize_cards()

    def _finalize_cards(self) -> None:
        """Упорядочивает карточки по индексам квестов для проверок."""
        order = sorted(
            range(len(self.card_items)),
            key=lambda position: self.card_items[position].quest_index,
        )
        self.card_items = [self.card_items[position] for position in order]
        self.card_depths = [self.card_depths[position] for position in order]
        self._card_indexes = [
            self._card_indexes[position] for position in order
        ]
        self.backbone_cards.sort(key=lambda card: card.quest_index)
        if self._delete_preview:
            self._apply_delete_highlights()


class DeleteQuestDialog(QDialog):
    """Модальный предпросмотр каскадного удаления квеста."""

    quests_deleted = Signal(list)

    def __init__(
        self,
        workspace: WorkspaceProject,
        target: object,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.target_quest_id = str(
            getattr(target, "id", target) or ""
        ).strip()
        self.plan = analyze_cascade_delete(workspace, self.target_quest_id)
        self.setWindowTitle("Каскадное удаление квеста")
        self.resize(880, 640)
        self.setModal(True)
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        cascade_ids = self.plan.cascade_quest_ids
        parents = self.plan.parent_quest_ids
        detached = self.plan.detached_quest_ids
        summary = QLabel(self)
        summary.setWordWrap(True)
        summary.setText(
            f"Удаляемый квест: {self.plan.target_title} "
            f"({self.plan.target_quest_id})\n"
            f"Каскад: {len(cascade_ids)} шт. — "
            + ", ".join(cascade_ids)
            + "\nВышестоящие родители (останутся): "
            + (", ".join(parents) if parents else "—")
            + (
                "\nОтвязываемые общие потомки: " + ", ".join(detached)
                if detached else ""
            )
        )
        layout.addWidget(summary)

        self.story_map = StoryMapWidget(self.workspace, self)
        self.story_map.set_delete_highlight_ids(
            set(cascade_ids), set(parents)
        )
        layout.addWidget(self.story_map, 1)
        QTimer.singleShot(
            0,
            lambda: self.story_map.scroll_to_quest(
                self.plan.target_quest_id
            ),
        )

        infos_caption = QLabel(
            "Инфопоршни, которые будут удалены из Палитры: "
            f"{len(self.plan.cascade_info_portions)} шт.",
            self,
        )
        infos_caption.setObjectName("fieldCaption")
        layout.addWidget(infos_caption)
        self.info_list = QListWidget(self)
        self.info_list.setObjectName("deleteInfoPortions")
        self.info_list.setMaximumHeight(110)
        if self.plan.cascade_info_portions:
            self.info_list.addItems(self.plan.cascade_info_portions)
        else:
            self.info_list.addItem("Нет собственных инфопоршней")
        layout.addWidget(self.info_list)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Отмена", self)
        self.confirm_button = QPushButton("Подтвердить удаление", self)
        self.confirm_button.setObjectName("dangerButton")
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout.addLayout(buttons)

        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.confirm_delete)

    def confirm_delete(self) -> None:
        """Закрывает предпросмотр: тяжёлое удаление выполнит MainWindow."""
        self.accept()


__all__ = [
    "CARD_H",
    "CARD_HEIGHT",
    "CARD_W",
    "CARD_WIDTH",
    "CENTER_X",
    "CONNECTOR_WIDTH",
    "DeleteQuestDialog",
    "HORIZONTAL_SPACING",
    "LAYOUT_MARGIN",
    "LEVEL_ONE_NODE_HEX",
    "MIN_SATURATION_FACTOR",
    "MapCanvas",
    "QuestCard",
    "ROOT_NODE_HEX",
    "SATURATION_DECAY_PER_DEPTH",
    "STORY_BADGE_HEX",
    "StoryMapWidget",
    "VALUE_DECAY_PER_DEPTH",
    "VERTICAL_SPACING",
    "WARFARE_BADGE_HEX",
]
