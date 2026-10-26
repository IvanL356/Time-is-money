from enum import StrEnum

# bcrypt принимает не больше 72 байт, а не символов: кириллица занимает 2 байта на символ.
# bcrypt 5.x на более длинном пароле падает с ValueError, поэтому лимит проверяем сами.
PASSWORD_MAX_BYTES = 72


class UserRole(StrEnum):
    """Кто пользователь для системы. Права клиента внутри компании задаёт его роль в ней
    (companies: owner, accountant, employee), права сотрудника банка — роль здесь."""

    CLIENT = "client"  # представитель бизнеса: регистрируется сам
    MANAGER = "manager"  # менеджер банка: очередь ручной проверки, решения с комментарием
    ANALYST = "analyst"  # кредитный аналитик: все заявки, скоринг, аудит, версии правил


BANK_ROLES = frozenset({UserRole.MANAGER, UserRole.ANALYST})
