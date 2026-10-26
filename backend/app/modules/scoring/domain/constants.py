from enum import StrEnum


class RiskGrade(StrEnum):
    """Класс риска по баллу скоринга: A — минимальный, E — максимальный. Границы баллов —
    в конфигурации правил скоринга, а не в коде."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"


MAX_SCORE = 1000
