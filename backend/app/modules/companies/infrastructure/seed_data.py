"""Демо-компании для локальной разработки — те же, что во фронтенде (src/data/profiles.ts):
коды cafe / build / shop, выручка и прибыль совпадают, чтобы ассистент видел те же цифры,
что и пользователь на дашборде. Цифры условные; на общей базе показатели заводит Data.
"""

from datetime import date

from app.modules.companies.domain.constants import LegalForm

# Месяцы фронтенда: «Окт» … «Мар» и ещё один месяц до них — чтобы у первого из шести
# показываемых тоже был ПМкМ. Сам ПМкМ считает загрузчик (app/cli/seed.py) — по формуле Data.
MONTHS = [date(2025, month, 1) for month in range(9, 13)] + [date(2026, month, 1) for month in range(1, 4)]


def _finances(revenue: list[int], profit: list[int]) -> list[tuple[date, int, int]]:
    return list(zip(MONTHS, revenue, profit, strict=True))


DEMO_COMPANIES: list[dict] = [
    {
        "slug": "cafe",
        "name": "Кофейня «Зерно»",
        "legal_form": LegalForm.IP,
        "activity": "Общественное питание",
        "business_age_months": 38,
        # Прибыль растёт каждый месяц → «Нарастить выручку»
        "finances": _finances(
            [1_180_000, 1_240_000, 1_310_000, 1_420_000, 1_380_000, 1_490_000, 1_580_000],
            [160_000, 172_000, 186_000, 205_000, 214_000, 232_000, 251_000],
        ),
    },
    {
        "slug": "build",
        "name": "ООО «СтройДом»",
        "legal_form": LegalForm.OOO,
        "activity": "Строительство и ремонт",
        "business_age_months": 64,
        # ПМкМ то в плюсе, то в минусе → «Найти баланс»
        "finances": _finances(
            [2_100_000, 2_350_000, 1_900_000, 2_600_000, 2_050_000, 2_700_000, 2_300_000],
            [310_000, 355_000, 260_000, 390_000, 280_000, 410_000, 330_000],
        ),
    },
    {
        "slug": "shop",
        "name": "Магазин «Уют»",
        "legal_form": LegalForm.IP,
        "activity": "Розничная торговля",
        "business_age_months": 27,
        # Прибыль падает каждый месяц и уходит в минус → «Выйти в плюс»
        "finances": _finances(
            [1_650_000, 1_580_000, 1_490_000, 1_410_000, 1_300_000, 1_220_000, 1_150_000],
            [180_000, 150_000, 118_000, 85_000, 52_000, 24_000, -8_000],
        ),
    },
]
