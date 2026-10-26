from app.core.errors import Conflict, NotAuthenticated, PermissionDenied


class EmailTaken(Conflict):
    code = "email_taken"
    detail = "Пользователь с таким email уже зарегистрирован"


class InvalidCredentials(NotAuthenticated):
    code = "invalid_credentials"
    detail = "Неверный email или пароль"


class InvalidToken(NotAuthenticated):
    code = "invalid_token"
    detail = "Токен недействителен или истёк"


class BankStaffOnly(PermissionDenied):
    code = "bank_staff_only"
    detail = "Раздел для сотрудников банка"


class ManagerOnly(PermissionDenied):
    code = "manager_only"
    detail = "Решения по заявкам принимает менеджер; аналитику раздел доступен для просмотра"


class ClientOnly(PermissionDenied):
    code = "client_only"
    detail = "Кабинет клиента — для представителей бизнеса; сотрудникам банка — раздел банка"


class AnalystOnly(PermissionDenied):
    code = "analyst_only"
    detail = "Журнал аудита доступен кредитному аналитику"
