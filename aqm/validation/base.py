"""Базовый интерфейс валидаторов AQM."""

from __future__ import annotations

from typing import Any


class BaseValidator:
    """Общий контракт валидатора.

    Валидаторы проекта накапливают замечания в переданном
    :class:`~aqm.validation.report.ValidationReport`. Валидаторы
    сгенерированных артефактов возвращают список
    :class:`~aqm.validation.report.ValidationIssue`.
    """

    def validate(self, *args: Any, **kwargs: Any) -> Any:
        """Выполняет проверку.

        Raises:
            NotImplementedError: Всегда, если наследник не переопределил
                метод.
        """
        raise NotImplementedError


__all__ = ["BaseValidator"]
