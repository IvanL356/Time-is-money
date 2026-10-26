"""ИНН и ОГРН: контрольные цифры и понятные сообщения об ошибках. Номера — синтетические
(код региона 00), как в тестовых данных."""

import pytest

from app.modules.companies.domain.constants import LegalForm
from app.modules.companies.domain.registry import (
    inn_check_digits,
    is_valid_inn,
    is_valid_ogrn,
    ogrn_check_digit,
    registry_problems,
)
from app.modules.companies.infrastructure.seed_data import DEMO_COMPANIES


@pytest.mark.parametrize("company", DEMO_COMPANIES, ids=lambda company: company["name"])
def test_demo_companies_have_valid_numbers(company: dict):
    assert is_valid_inn(company["inn"])
    assert is_valid_ogrn(company["ogrn"])
    assert registry_problems(company["legal_form"], company["inn"], company["ogrn"]) == []


def test_check_digits():
    assert inn_check_digits("000154321") == "8"  # ИНН ООО: 10 цифр
    assert inn_check_digits("0001203040") == "18"  # ИНН ИП: 12 цифр
    assert ogrn_check_digit("118000154321") == "5"  # ОГРН: 13 цифр
    assert ogrn_check_digit("32100000203040") == "3"  # ОГРНИП: 15 цифр
    with pytest.raises(ValueError):
        inn_check_digits("123")


@pytest.mark.parametrize("inn", ["0001543219", "000120304019", "00012030401", "0001-54321", ""])
def test_invalid_inn(inn: str):
    assert not is_valid_inn(inn)


@pytest.mark.parametrize("ogrn", ["1180001543216", "321000002030404", "118000154321", "1180001543x15"])
def test_invalid_ogrn(ogrn: str):
    assert not is_valid_ogrn(ogrn)


def test_problems_are_explained():
    assert registry_problems(LegalForm.IP, "0001543218", None) == ["ИНН ИП — 12 цифр"]
    assert registry_problems(LegalForm.OOO, "0001543219", None) == [
        "В ИНН ошибка: не сходится контрольная цифра — проверьте номер"
    ]
    assert registry_problems(LegalForm.IP, None, "1180001543215") == ["ОГРНИП — 15 цифр"]
    assert registry_problems(LegalForm.OOO, None, None) == []
