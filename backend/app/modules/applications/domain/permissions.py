"""Какое право в компании нужно клиенту для действия над заявкой. Машина состояний решает,
возможно ли действие в этом статусе, эта таблица — может ли его сделать этот человек."""

from app.modules.applications.domain.constants import Action, ApplicationStatus
from app.modules.companies.domain.constants import CompanyPermission as P

CLIENT_ACTION_PERMISSIONS: dict[Action, P] = {
    Action.SUBMIT: P.SUBMIT_APPLICATION,
    Action.RESUBMIT: P.PREPARE_APPLICATION,  # ответить на уточнения может и сотрудник
    Action.CANCEL: P.SUBMIT_APPLICATION,  # отозвать заявку — тот, кто вправе её подать
    Action.ESCALATE: P.SUBMIT_APPLICATION,
    Action.ACCEPT_OFFER: P.ACCEPT_OFFER,
    Action.SIGN: P.SIGN_DOCUMENTS,
}

# Где клиент может менять заявку и загружать документы
EDITABLE_STATUSES = frozenset({ApplicationStatus.DRAFT, ApplicationStatus.NEEDS_INFO})

# Кнопки, которых нет в машине состояний: правка и документы
EDIT = "edit"
UPLOAD_DOCUMENT = "upload_document"
