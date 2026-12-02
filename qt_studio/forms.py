"""Совместимый реэкспорт форм Qt Studio.

Основные реализации находятся в :mod:`qt_studio.widgets.forms`; модуль
сохранён для стабильного публичного импорта ``qt_studio.forms``.
"""

from __future__ import annotations

from qt_studio.widgets.forms import SettingsForm, StageForm, TakeForm

__all__ = ["SettingsForm", "StageForm", "TakeForm"]
