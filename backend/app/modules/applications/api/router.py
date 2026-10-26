import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app.core.database import CatalogDb, CoreDb
from app.modules.applications.api.dependencies import ExpectedVersion
from app.modules.applications.api.schemas import (
    ApplicationCreate,
    ApplicationUpdate,
    CancelRequest,
    EscalateRequest,
    SignRequest,
)
from app.modules.applications.application import explanations, services, views
from app.modules.applications.domain.values import (
    ApplicationSummary,
    ApplicationView,
    DocumentView,
    ExplanationView,
)
from app.modules.applications.infrastructure.model_explainer import ModelExplainer
from app.modules.companies.application import services as companies
from app.modules.companies.domain.constants import CompanyPermission
from app.modules.documents.domain.constants import (
    KIND_TITLES,
    MAX_DOCUMENT_BYTES,
    DocumentKind,
    DocumentOrigin,
)
from app.modules.documents.domain.errors import DocumentTooLarge
from app.modules.documents.domain.values import NewDocument
from app.modules.identity.api.dependencies import CurrentUser
from app.modules.recommendations.domain.strategy_limits import StrategyLimits

router = APIRouter(tags=["Заявки"])

ApplicationId = uuid.UUID


async def _view(
    core: CoreDb, catalog: CatalogDb, application_id: uuid.UUID, user_id: uuid.UUID, response: Response
):
    application, membership = await services.access(core, application_id, user_id, CompanyPermission.VIEW)
    response.headers["ETag"] = f'"{application.version}"'
    return await views.view(core, catalog, application, membership, user_id)


@router.post(
    "/companies/{company_id}/applications",
    response_model=ApplicationView,
    status_code=status.HTTP_201_CREATED,
)
async def create_application(
    company_id: uuid.UUID,
    data: ApplicationCreate,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Черновик заявки. Можно сразу передать продукт, сумму, срок и цель из подбора или
    калькулятора — их не придётся вводить второй раз. Готовить заявку может любой участник компании."""
    prefill = data.model_dump(exclude_none=True, mode="json")
    application = await services.create_draft(core, catalog, company_id, user.id, prefill)
    return await _view(core, catalog, application.id, user.id, response)


@router.get(
    "/companies/{company_id}/applications", response_model=list[ApplicationSummary], summary="Заявки компании"
)
async def list_applications(company_id: uuid.UUID, user: CurrentUser, core: CoreDb, catalog: CatalogDb):
    """Заявки компании, новые сверху, — со статусом простым языком."""
    await companies.get_access(core, company_id, user.id)
    names = await views.product_names(catalog)
    return [views.summary(app, names) for app in await services.list_for_company(core, company_id)]


@router.get(
    "/companies/{company_id}/recommendations/strategy-limits",
    response_model=StrategyLimits,
    tags=["Подбор кредита"],
)
async def strategy_limits(company_id: uuid.UUID, user: CurrentUser, core: CoreDb):
    """Лимиты по стратегиям: экспресс-кредит («Найти баланс»), оборотный («Выйти в плюс»)
    и инвестиционный («Нарастить выручку») — условия по прибыли, выручке и скорингу, посильный
    платёж и «сумма до». Скоринг S — по классу риска клиента (A — 99, B — 66, C–E — 33)."""
    # Ручка подбора, но живёт в модуле заявок: класс риска берётся из оценок заявок компании
    return await services.strategy_limits(core, company_id, user.id)


@router.get("/applications/{application_id}", response_model=ApplicationView)
async def get_application(
    application_id: ApplicationId, user: CurrentUser, core: CoreDb, catalog: CatalogDb, response: Response
):
    """Заявка целиком: статус и что делать дальше, доступные действия, что исправить перед
    отправкой, что просит банк, документы и история. Заголовок ETag — версия для If-Match."""
    return await _view(core, catalog, application_id, user.id, response)


@router.patch("/applications/{application_id}", response_model=ApplicationView)
async def update_application(
    application_id: ApplicationId,
    data: ApplicationUpdate,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Изменить черновик или дополнить заявку по запросу банка. С If-Match изменение не затрёт
    правку коллеги: версия устарела — 412 version_mismatch."""
    changes = data.model_dump(exclude_unset=True, mode="json")
    if data.details is not None:
        changes["details"] = data.details.model_dump(exclude_unset=True, mode="json")
    await services.update_draft(core, catalog, application_id, user.id, changes, version)
    return await _view(core, catalog, application_id, user.id, response)


@router.post("/applications/{application_id}/submit", response_model=ApplicationView)
async def submit_application(
    application_id: ApplicationId,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Отправить в банк — собственник или сотрудник с полномочием. Ошибки формы — 422
    application_incomplete со списком issues. После отправки банк сразу проверяет заявку,
    собирает сведения, оценивает риск и принимает решение: в ответе — уже итог (предодобрение,
    встречное предложение, отказ с причинами, уточнения или «у менеджера») либо «Ждём ответа
    источников», если внешний источник не ответил, — тогда повторы выполнит воркер."""
    await services.submit(core, catalog, application_id, user.id, version)
    return await _view(core, catalog, application_id, user.id, response)


@router.post("/applications/{application_id}/resubmit", response_model=ApplicationView)
async def resubmit_application(
    application_id: ApplicationId,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Вернуть дополненную заявку на проверку. Если что-то из запроса банка ещё не добавлено —
    422 info_still_missing со списком."""
    await services.resubmit(core, catalog, application_id, user.id, version)
    return await _view(core, catalog, application_id, user.id, response)


@router.post("/applications/{application_id}/escalate", response_model=ApplicationView)
async def escalate_application(
    application_id: ApplicationId,
    data: EscalateRequest,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Не устроило встречное предложение — попросить менеджера пересмотреть решение. Доступно
    в статусе «Предодобрено на других условиях», один раз на заявку; повторно — 409."""
    await services.escalate(core, application_id, user.id, version, data.comment)
    return await _view(core, catalog, application_id, user.id, response)


@router.get("/applications/{application_id}/decision/explanation", response_model=ExplanationView)
async def explain_decision(
    application_id: ApplicationId,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    explainer: Annotated[ModelExplainer | None, Depends(explanations.get_explainer)],
):
    """Решение банка простым языком. По умолчанию — шаблонный пересказ; с EXPLAINER_BACKEND=ml —
    пересказ ИИ-модели (не ответила — шаблон и fallback: true). Решения ещё нет — 409
    decision_not_ready."""
    return await explanations.explain_for_user(core, catalog, application_id, user.id, explainer)


@router.post("/applications/{application_id}/accept", response_model=ApplicationView)
async def accept_offer(
    application_id: ApplicationId,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Принять предложение банка — собственник или руководитель. Банк сразу формирует кредитный
    договор и график платежей: в ответе заявка уже «Документы готовы». Срок предложения
    прошёл — 409 offer_expired."""
    await services.accept_offer(core, application_id, user.id, version)
    return await _view(core, catalog, application_id, user.id, response)


@router.post("/applications/{application_id}/sign", response_model=ApplicationView)
async def sign_documents(
    application_id: ApplicationId,
    data: SignRequest,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Подписать договор и график (подписание смоделировано) — собственник или руководитель.
    В теле — sha256 документов из заявки: подписывается ровно то, что клиент открыл; документы
    изменились — 409 documents_changed. Без хешей (тело `{}`) подписываются текущие версии.
    После подписи банк выдаёт кредит (имитация): в ответе заявка уже «Кредит выдан»."""
    hashes = set(data.document_hashes) if data.document_hashes else None
    await services.sign(core, application_id, user.id, version, hashes)
    return await _view(core, catalog, application_id, user.id, response)


@router.post("/applications/{application_id}/cancel", response_model=ApplicationView)
async def cancel_application(
    application_id: ApplicationId,
    data: CancelRequest,
    version: ExpectedVersion,
    user: CurrentUser,
    core: CoreDb,
    catalog: CatalogDb,
    response: Response,
):
    """Отозвать заявку — собственник или сотрудник с полномочием на подачу."""
    await services.cancel(core, application_id, user.id, version, data.reason)
    return await _view(core, catalog, application_id, user.id, response)


@router.post(
    "/applications/{application_id}/documents",
    response_model=DocumentView,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    application_id: ApplicationId,
    user: CurrentUser,
    core: CoreDb,
    file: Annotated[UploadFile, File(description="PDF, TXT, CSV, PNG, JPEG или XLSX — до 5 МБ")],
    kind: Annotated[DocumentKind, Form(description="financial_statement, bank_statement, collateral, other")],
    title: Annotated[str | None, Form(max_length=255)] = None,
):
    """Загрузить документ в черновик или по запросу банка (например, отчётность)."""
    content = await file.read(MAX_DOCUMENT_BYTES + 1)
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLarge()
    document = NewDocument(
        kind=kind,
        origin=DocumentOrigin.CLIENT,
        title=title or KIND_TITLES[kind],
        file_name=(file.filename or "document")[:255],
        content_type=(file.content_type or "application/octet-stream").split(";")[0].strip(),
        content=content,
    )
    return views.document_view(await services.upload_document(core, application_id, user.id, document))


@router.get("/applications/{application_id}/documents", response_model=list[DocumentView])
async def list_documents(application_id: ApplicationId, user: CurrentUser, core: CoreDb):
    """Документы заявки: загруженные клиентом и сформированные банком (договор, график)."""
    return [
        views.document_view(info) for info in await services.list_documents(core, application_id, user.id)
    ]


@router.get("/applications/{application_id}/documents/{document_id}", response_class=Response)
async def download_document(
    application_id: ApplicationId, document_id: uuid.UUID, user: CurrentUser, core: CoreDb
):
    """Скачать документ заявки."""
    info, content = await services.get_document(core, application_id, document_id, user.id)
    return Response(
        content=content,
        media_type=info.content_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(info.file_name)}"},
    )


@router.delete(
    "/applications/{application_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_document(
    application_id: ApplicationId, document_id: uuid.UUID, user: CurrentUser, core: CoreDb
):
    """Удалить загруженный клиентом файл — в черновике или при уточнениях. Документы банка
    (договор, график) не удаляются: 409 document_not_deletable."""
    await services.delete_document(core, application_id, document_id, user.id)
