"""Вкладка «Карта сюжета»: карточки квестов и стрелки цепочки."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QScroller,
    QVBoxLayout,
    QWidget,
)

from qt_studio.models import WorkspaceProject


CARD_WIDTH = 270.0
CARD_HEIGHT = 118.0
COLUMN_GAP = 110.0
ROW_GAP = 34.0

_COLORS = {
    "story": QColor("#2f5d8a"),
    "warfare": QColor("#7a4a1f"),
}
_BORDER = QColor("#4d7aa8")
_TEXT = QColor("#e8eef7")
_MUTED = QColor("#a9b8c9")
_ARROW = QColor("#6f8fb0")


class _MapView(QGraphicsView):
    """Прокручиваемое полотно карты с двойным кликом по карточке."""

    card_activated = Signal(int)

    def __init__(self, scene: QGraphicsScene, parent: QWidget | None = None) -> None:
        super().__init__(scene, parent)
        self.setObjectName("storyMapView")
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setRenderHint(QPainter.TextAntialiasing, True)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setBackgroundBrush(QBrush(QColor("#11161d")))

    def _card_index_at(self, position) -> int | None:
        """Возвращает индекс карточки под курсором."""
        item = self.itemAt(position)
        while item is not None:
            data = item.data(0)
            if isinstance(data, int):
                return data
            item = item.parentItem()
        return None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt API)
        """Двойной клик по карточке открывает квест на редактирование."""
        index = self._card_index_at(event.position().toPoint())
        if index is not None:
            self.card_activated.emit(index)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class StoryMapWidget(QWidget):
    """Схема всех квестов проекта и связей ``available_info``."""

    quest_open_requested = Signal(int)

    def __init__(
        self,
        workspace: WorkspaceProject | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.card_items: list[QGraphicsRectItem] = []
        self.edge_items: list[QGraphicsPathItem] = []
        self._card_indexes: list[int] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel("Карта сюжета — связи квестов по цепочке", self)
        title.setObjectName("cardTitle")
        hint = QLabel(
            "Двойной клик по карточке открывает квест на редактирование.",
            self,
        )
        hint.setObjectName("mutedLabel")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(hint)
        layout.addLayout(header)

        self.scene = QGraphicsScene(self)
        self.view = _MapView(self.scene, self)
        self.view.card_activated.connect(self.open_quest)
        try:
            QScroller.grabGesture(
                self.view.viewport(), QScroller.LeftMouseButtonGesture
            )
        except (AttributeError, TypeError):
            pass
        layout.addWidget(self.view, 1)

        self.refresh()

    # ------------------------------------------------------------------
    # Данные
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
    def cards(self) -> list[QGraphicsRectItem]:
        """Псевдоним списка карточек для внешних проверок."""
        return self.card_items

    @property
    def arrows(self) -> list[QGraphicsPathItem]:
        """Псевдоним списка стрелок цепочки."""
        return self.edge_items

    def open_quest(self, index: int) -> None:
        """Запрашивает открытие квеста по индексу рабочей зоны."""
        if self.workspace is not None and 0 <= index < len(self.workspace.quests):
            self.quest_open_requested.emit(index)

    def _links(self) -> list[tuple[int, int]]:
        """Возвращает рёбра ``(предыдущий, следующий)`` по цепочке."""
        if self.workspace is None:
            return []
        quests = self.workspace.quests
        result: list[tuple[int, int]] = []
        for next_index, quest in enumerate(quests):
            available = (quest.available_info or "").strip()
            if not available:
                continue
            for previous_index, candidate in enumerate(quests):
                if previous_index == next_index:
                    continue
                if candidate.effective_complete_info() == available:
                    result.append((previous_index, next_index))
        return result

    def _levels(self, links: list[tuple[int, int]]) -> list[int]:
        """Раскладывает квесты по колонкам с учётом длины цепочки."""
        if self.workspace is None:
            return []
        count = len(self.workspace.quests)
        incoming: dict[int, list[int]] = {index: [] for index in range(count)}
        for previous, following in links:
            incoming[following].append(previous)
        levels = [0] * count
        resolving: set[int] = set()

        def resolve(index: int) -> int:
            if index in resolving:
                return levels[index]
            resolving.add(index)
            best = 0
            for previous in incoming.get(index, []):
                best = max(best, resolve(previous) + 1)
            resolving.discard(index)
            levels[index] = best
            return best

        for index in range(count):
            resolve(index)
        return levels

    # ------------------------------------------------------------------
    # Отрисовка
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Полностью перерисовывает сцену карты."""
        self.scene.clear()
        self.card_items = []
        self.edge_items = []
        self._card_indexes = []
        if self.workspace is None or not self.workspace.quests:
            self.scene.setSceneRect(QRectF(0, 0, 640, 360))
            return

        links = self._links()
        levels = self._levels(links)
        rows: dict[int, int] = {}
        positions: dict[int, QPointF] = {}
        for index in range(len(self.workspace.quests)):
            level = levels[index]
            row = rows.get(level, 0)
            rows[level] = row + 1
            positions[index] = QPointF(
                level * (CARD_WIDTH + COLUMN_GAP),
                row * (CARD_HEIGHT + ROW_GAP),
            )

        for previous, following in links:
            self._draw_edge(positions[previous], positions[following])

        for index, quest in enumerate(self.workspace.quests):
            self._draw_card(index, quest, positions[index])

        bounds = self.scene.itemsBoundingRect().adjusted(-40, -30, 40, 30)
        self.scene.setSceneRect(bounds)

    def _draw_card(self, index: int, quest, position: QPointF) -> None:
        """Рисует карточку квеста с названием, квестодателем и режимом."""
        card = QGraphicsRectItem(
            QRectF(position.x(), position.y(), CARD_WIDTH, CARD_HEIGHT)
        )
        card.setData(0, index)
        card.setPen(QPen(_BORDER, 1.4))
        mode = "Warfare" if quest.requires_warfare else "Story"
        card.setBrush(QBrush(_COLORS["warfare" if quest.requires_warfare else "story"]))
        card.setToolTip(
            f"{quest.title_ru or quest.id}\n"
            f"ID: {quest.id}\n"
            f"Квестодатель: {quest.giver_npc or '—'}\n"
            f"Этапов: {len(quest.stages)}"
        )
        self.scene.addItem(card)
        self.card_items.append(card)

        title = QGraphicsTextItem(quest.title_ru or quest.id, card)
        title.setDefaultTextColor(_TEXT)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        title.setFont(font)
        title.setPos(position.x() + 12, position.y() + 8)
        title.setTextWidth(CARD_WIDTH - 24)

        details = QGraphicsTextItem("", card)
        details.setDefaultTextColor(_MUTED)
        details.setPos(position.x() + 12, position.y() + 48)
        details.setTextWidth(CARD_WIDTH - 24)
        details.setHtml(
            f"Квестодатель: {quest.giver_npc or '—'}<br>"
            f"Этапов: {len(quest.stages)} · Режим: <b>{mode}</b>"
        )

        self._card_indexes.append(index)

    def _draw_edge(self, start: QPointF, end: QPointF) -> None:
        """Рисует стрелку от правого края карточки к левому краю следующей."""
        begin = QPointF(start.x() + CARD_WIDTH, start.y() + CARD_HEIGHT / 2)
        finish = QPointF(end.x(), end.y() + CARD_HEIGHT / 2)
        path = QPainterPath(begin)
        bend = max(40.0, abs(finish.x() - begin.x()) / 2)
        path.cubicTo(
            QPointF(begin.x() + bend, begin.y()),
            QPointF(finish.x() - bend, finish.y()),
            finish,
        )
        edge = QGraphicsPathItem(path)
        edge.setPen(QPen(_ARROW, 2.0))
        edge.setZValue(-1)
        self.scene.addItem(edge)
        self.edge_items.append(edge)

        arrow = QPainterPath(finish)
        arrow.lineTo(finish.x() - 14, finish.y() - 6)
        arrow.moveTo(finish)
        arrow.lineTo(finish.x() - 14, finish.y() + 6)
        head = QGraphicsPathItem(arrow)
        head.setPen(QPen(_ARROW, 2.0))
        head.setZValue(-1)
        self.scene.addItem(head)


__all__ = ["StoryMapWidget"]
