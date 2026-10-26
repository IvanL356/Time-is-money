from http import HTTPStatus

from app.core.errors import AppError, Conflict, NotFound


class DocumentNotFound(NotFound):
    code = "document_not_found"
    detail = "Документ не найден"


class DocumentTooLarge(AppError):
    status_code = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    code = "document_too_large"
    detail = "Файл больше 5 МБ — загрузите документ поменьше или сожмите его"


class UnsupportedDocumentType(AppError):
    status_code = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_document_type"
    detail = "Подойдут PDF, TXT, CSV, PNG, JPEG или XLSX"


class DocumentKindNotAllowed(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "document_kind_not_allowed"
    detail = "Такой документ загружает не клиент, а банк"


class EmptyDocument(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "empty_document"
    detail = "Файл пустой"


class DocumentNotDeletable(Conflict):
    code = "document_not_deletable"
    detail = "Документ банка удалить нельзя — удаляются только загруженные клиентом файлы"


class DocumentsChanged(Conflict):
    """Клиент подписывает не те документы, что лежат в заявке: их пересоздали после просмотра."""

    code = "documents_changed"
    detail = "Документы заявки изменились — откройте их заново и подпишите"
