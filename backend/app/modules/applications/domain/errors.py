from http import HTTPStatus

from app.core.errors import AppError, Conflict, NotFound, PermissionDenied


class InvalidTransition(Conflict):
    """Действие невозможно в текущем статусе заявки (или не выполнено его условие)."""

    code = "invalid_transition"
    detail = "Это действие недоступно в текущем статусе заявки"


class TransitionForbidden(PermissionDenied):
    """Переход существует, но выполнять его может другой участник (например, только банк)."""

    code = "transition_forbidden"
    detail = "Это действие выполняет другой участник процесса"


class ApplicationNotFound(NotFound):
    """И для несуществующей заявки, и для заявки чужой компании."""

    code = "application_not_found"
    detail = "Заявка не найдена"


class ApplicationPermissionDenied(PermissionDenied):
    code = "application_permission_denied"
    detail = "Для этого действия не хватает прав в компании"


class ApplicationNotEditable(Conflict):
    code = "application_not_editable"
    detail = "Заявку можно менять, пока это черновик или банк просит уточнения"


class ApplicationIncomplete(AppError):
    """Отправить нельзя: есть что исправить. Список — в поле issues ответа."""

    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "application_incomplete"
    detail = "Заявку пока нельзя отправить — исправьте отмеченное"


class InfoStillMissing(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "info_still_missing"
    detail = "Банк просил дополнить заявку — часть сведений ещё не добавлена"


class VersionMismatch(AppError):
    """If-Match не совпал с версией заявки: её изменили, пока клиент смотрел старую."""

    status_code = HTTPStatus.PRECONDITION_FAILED
    code = "version_mismatch"
    detail = "Заявку уже изменили — обновите страницу и повторите"


class ApplicationChanged(Conflict):
    """Два изменения одновременно: прошло первое, второе отклонено (оптимистическая блокировка)."""

    code = "application_changed"
    detail = "Заявку только что изменили — обновите страницу и повторите"


class UnknownProduct(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "unknown_product"
    detail = "Такого кредитного продукта нет в каталоге"


class AlreadyAssigned(Conflict):
    """Заявку уже ведёт другой менеджер: двое не решают одну заявку."""

    code = "already_assigned"
    detail = "Заявку уже взял в работу другой менеджер"


class NotAssignee(Conflict):
    code = "not_assignee"
    detail = "Решение принимает менеджер, который взял заявку в работу, — сначала возьмите её"


class InvalidDecision(AppError):
    """Решение менеджера не прошло проверку: условия вне продукта, нет пунктов запроса и т. п.
    Список — в поле issues ответа."""

    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "invalid_decision"
    detail = "Решение нельзя сохранить — исправьте отмеченное"


class DecisionNotReady(Conflict):
    code = "decision_not_ready"
    detail = "Решения по заявке пока нет — пересказ появится вместе с ним"


class OfferExpired(Conflict):
    code = "offer_expired"
    detail = "Срок предложения банка истёк — можно подать новую заявку"


class SignatureExpired(Conflict):
    code = "signature_expired"
    detail = "Срок подписания документов истёк — можно подать новую заявку"
