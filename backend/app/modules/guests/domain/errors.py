from app.core.errors import NotAuthenticated


class GuestSessionRequired(NotAuthenticated):
    code = "guest_session_required"
    detail = "Нужна гостевая сессия: получите токен в POST /assistant/guest-session"


class InvalidGuestSession(NotAuthenticated):
    """Токен неизвестен или сессия истекла. Фронт на 401 сам заводит новую сессию и повторяет запрос."""

    code = "invalid_guest_session"
    detail = "Гостевая сессия недействительна или истекла"
