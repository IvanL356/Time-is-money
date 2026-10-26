"""Проверка ИНН и ОГРН/ОГРНИП по контрольным цифрам — без обращения к реестрам.

Опечатку в номере видно сразу, ещё до запроса в ЕГРЮЛ: клиент исправляет её в форме, а не ждёт
ответа банка. Формулы — из правил ФНС (контрольное число ИНН и остаток деления для ОГРН).
"""

from app.modules.companies.domain.constants import INN_LENGTH, OGRN_LENGTH, LegalForm

_INN10_WEIGHTS = (2, 4, 10, 3, 5, 9, 4, 6, 8)
_INN12_WEIGHTS_11 = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
_INN12_WEIGHTS_12 = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)


def _check_digit(digits: str, weights: tuple[int, ...]) -> int:
    return sum(int(digit) * weight for digit, weight in zip(digits, weights, strict=True)) % 11 % 10


def inn_check_digits(body: str) -> str:
    """Контрольные цифры к телу ИНН: 9 цифр → 1 цифра (ООО), 10 цифр → 2 цифры (ИП)."""
    if len(body) == 9:
        return str(_check_digit(body, _INN10_WEIGHTS))
    if len(body) == 10:
        first = str(_check_digit(body, _INN12_WEIGHTS_11))
        return first + str(_check_digit(body + first, _INN12_WEIGHTS_12))
    raise ValueError("тело ИНН — 9 или 10 цифр")


def is_valid_inn(inn: str) -> bool:
    if not inn.isdigit() or len(inn) not in (10, 12):
        return False
    body_length = 9 if len(inn) == 10 else 10
    return inn[body_length:] == inn_check_digits(inn[:body_length])


def ogrn_check_digit(body: str) -> str:
    """Контрольная цифра ОГРН (12 цифр, делитель 11) или ОГРНИП (14 цифр, делитель 13)."""
    if len(body) == 12:
        return str(int(body) % 11 % 10)
    if len(body) == 14:
        return str(int(body) % 13 % 10)
    raise ValueError("тело ОГРН — 12 цифр, ОГРНИП — 14")


def is_valid_ogrn(ogrn: str) -> bool:
    if not ogrn.isdigit() or len(ogrn) not in (13, 15):
        return False
    return ogrn[-1] == ogrn_check_digit(ogrn[:-1])


def registry_problems(legal_form: LegalForm, inn: str | None, ogrn: str | None) -> list[str]:
    """Ошибки в номерах простым языком; пустой список — номера корректны или не указаны."""
    problems = []
    if inn is not None:
        if len(inn) != INN_LENGTH[legal_form] or not inn.isdigit():
            problems.append(
                f"ИНН {'ООО' if legal_form == LegalForm.OOO else 'ИП'} — {INN_LENGTH[legal_form]} цифр"
            )
        elif not is_valid_inn(inn):
            problems.append("В ИНН ошибка: не сходится контрольная цифра — проверьте номер")
    if ogrn is not None:
        name = "ОГРН" if legal_form == LegalForm.OOO else "ОГРНИП"
        if len(ogrn) != OGRN_LENGTH[legal_form] or not ogrn.isdigit():
            problems.append(f"{name} — {OGRN_LENGTH[legal_form]} цифр")
        elif not is_valid_ogrn(ogrn):
            problems.append(f"В {name} ошибка: не сходится контрольная цифра — проверьте номер")
    return problems


def legal_form_by_inn(inn: str) -> LegalForm | None:
    """Форма бизнеса по длине ИНН: 10 цифр — ООО, 12 — ИП."""
    return {10: LegalForm.OOO, 12: LegalForm.IP}.get(len(inn)) if inn.isdigit() else None


def inn_problem(inn: str) -> str | None:
    """Ошибка в ИНН, когда форма бизнеса ещё неизвестна; None — номер корректен."""
    legal_form = legal_form_by_inn(inn)
    if legal_form is None:
        return "ИНН — 10 цифр у ООО или 12 цифр у ИП"
    problems = registry_problems(legal_form, inn, None)
    return problems[0] if problems else None
