"""Сворачиваемое поле необязательного английского текста ``[ENG]``.

``EngTextField`` — компактный спойлер, который по умолчанию свёрнут и
эмитит ``changed`` при редактировании перевода.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

_COLLAPSED = "▶ Английский текст (ENG) — необязательно"
_EXPANDED = "▼ Английский текст (ENG)"


class EngTextField(QWidget):
    """Компактный спойлер с полем ``[ENG]`` (по умолчанию свёрнут)."""

    changed = Signal()

    def __init__(
        self,
        value: str = "",
        parent: QWidget | None = None,
        *,
        multiline: bool = False,
        placeholder: str = "English text (optional)",
    ) -> None:
        super().__init__(parent)
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.toggle_button = QPushButton(_COLLAPSED, self)
        self.toggle_button.setObjectName("secondaryButton")
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(False)
        self.toggle_button.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Fixed
        )
        layout.addWidget(self.toggle_button)

        if multiline:
            editor: QLineEdit | QPlainTextEdit = QPlainTextEdit(self)
            editor.setFixedHeight(72)
            editor.setPlaceholderText(placeholder)
            editor.setPlainText(value or "")
        else:
            editor = QLineEdit(self)
            editor.setPlaceholderText(placeholder)
            editor.setText(value or "")
            editor.setClearButtonEnabled(True)
        editor.setVisible(False)
        self.edit = editor
        self.input = editor
        layout.addWidget(editor)

        self.toggle_button.toggled.connect(self._on_toggled)
        self._connect_changed(editor)

    def _connect_changed(
        self, editor: QLineEdit | QPlainTextEdit
    ) -> None:
        if isinstance(editor, QPlainTextEdit):
            editor.textChanged.connect(self._emit_changed)
        else:
            editor.textChanged.connect(self._emit_changed)

    def _emit_changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _on_toggled(self, expanded: bool) -> None:
        self.edit.setVisible(expanded)
        self.toggle_button.setText(_EXPANDED if expanded else _COLLAPSED)

    def text(self) -> str:
        """Возвращает введённый английский текст."""
        if isinstance(self.edit, QPlainTextEdit):
            return self.edit.toPlainText()
        return self.edit.text()

    def setText(self, value: str) -> None:
        """Устанавливает текст без лишних сигналов ``changed``."""
        self._loading = True
        try:
            if isinstance(self.edit, QPlainTextEdit):
                self.edit.setPlainText(value or "")
            else:
                self.edit.setText(value or "")
        finally:
            self._loading = False

    set_value = setText

    def is_expanded(self) -> bool:
        """Раскрыт ли спойлер."""
        return self.toggle_button.isChecked()


__all__ = ["EngTextField"]
