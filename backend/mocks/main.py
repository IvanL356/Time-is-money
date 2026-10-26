"""Приложение мок-сервисов. Запуск: uvicorn mocks.main:app --port 8090 (в compose — сервис mocks).

Каждый источник — свой префикс с версией, как отдельная внешняя система:
/registry/v1, /transparent-business/v1, /credit-bureau/v1. Служебное — /health и /_control.
"""

import json
import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, FastAPI, Header, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from mocks import schemas as s
from mocks.config import MockConfig
from mocks.faults import FaultPlan, Source, SourceUnavailable
from synthetic.config import world_from_settings
from synthetic.generator import INDUSTRY_BY_OKVED
from synthetic.model import Behavior, Company, World

logger = logging.getLogger("mocks")

INN = Annotated[str, Path(pattern=r"^(\d{10}|\d{12})$", description="ИНН: 10 цифр у ООО, 12 у ИП")]
STATUS_TITLES = {
    "active": "Действующее",
    "liquidating": "В процессе ликвидации",
    "liquidated": "Ликвидировано",
    "bankruptcy": "Процедура банкротства",
}


def mask_inn(inn: str) -> str:
    """ИНН предпринимателя — персональные данные: в логах только начало и конец."""
    return inn[:2] + "*" * (len(inn) - 4) + inn[-2:] if len(inn) > 4 else "***"


def _okved(code: str) -> s.Okved:
    return s.Okved(code=code, title=INDUSTRY_BY_OKVED[code].okved_title)


def registry_record(company: Company, world: World) -> s.RegistryRecord:
    record = company.registry
    return s.RegistryRecord(
        inn=company.inn,
        ogrn=company.ogrn,
        kind="individual_entrepreneur" if company.legal_form == "ip" else "legal_entity",
        full_name=record.full_name,
        short_name=record.short_name,
        status=s.Status(code=record.status, title=STATUS_TITLES[record.status]),
        registration_date=company.registration_date,
        okved=_okved(company.okved),
        okved_additional=[_okved(code) for code in record.okved_additional],
        address=s.Address(region=record.region, city=record.city, line=record.address_line),
        head=s.Head(full_name=record.head.full_name, position=record.head_position),
        founders=[s.Founder(full_name=name, share_percent=share) for name, share in record.founders],
        authorized_capital=record.authorized_capital,
        data_as_of=world.as_of,
    )


def tax_profile(company: Company, world: World) -> s.TaxProfile:
    tax = company.tax
    return s.TaxProfile(
        inn=company.inn,
        year=tax.year,
        tax_regime=tax.tax_regime,
        sme=s.SmeInfo(category=tax.sme_category, included_since=tax.sme_since),
        average_headcount=tax.average_headcount,
        revenue=tax.revenue,
        expenses=tax.expenses,
        taxes_paid=tax.taxes_paid,
        tax_arrears=tax.tax_arrears,
        penalties=tax.penalties,
        flags=s.TaxFlags(
            mass_address=tax.mass_address, mass_head=tax.mass_head, unreliable_info=tax.unreliable_info
        ),
        data_as_of=world.as_of,
    )


def credit_report(company: Company) -> s.CreditReport:
    loans = company.credit_history.loans
    active = [loan for loan in loans if loan.is_active]
    return s.CreditReport(
        report_id=uuid.uuid4().hex,
        inn=company.inn,
        subject_name=company.registry.short_name,
        generated_at=datetime.now(UTC),
        summary=s.CreditSummary(
            active_loans=len(active),
            total_outstanding=sum(loan.outstanding for loan in active),
            total_monthly_payment=sum(loan.monthly_payment for loan in active),
            worst_overdue_days=max((loan.max_overdue_days for loan in loans), default=0),
            current_overdue_days=max((loan.current_overdue_days for loan in loans), default=0),
            current_overdue_amount=sum(loan.current_overdue_amount for loan in loans),
            inquiries_30d=company.credit_history.inquiries_30d,
        ),
        loans=[
            s.LoanRecord(
                id=loan.id,
                type=loan.type,
                lender=loan.lender,
                status="active" if loan.is_active else "closed",
                opened_at=loan.opened_at,
                closed_at=loan.closed_at,
                amount=loan.amount,
                outstanding=loan.outstanding,
                monthly_payment=loan.monthly_payment,
                max_overdue_days=loan.max_overdue_days,
                current_overdue_days=loan.current_overdue_days,
                current_overdue_amount=loan.current_overdue_amount,
            )
            for loan in loans
        ],
    )


def _error(status_code: int, code: str, detail: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"code": code, "detail": detail}, headers=headers)


def create_app(world: World | None = None, config: MockConfig | None = None) -> FastAPI:
    world = world or world_from_settings()
    config = config or MockConfig()
    companies = world.by_inn()
    plan = FaultPlan(config, world)

    app = FastAPI(
        title="Моки внешних источников: ЕГРЮЛ/ЕГРИП, «Прозрачный бизнес», БКИ",
        version="1.0.0",
        description="Синтетические данные. Задержки и сбои настраиваются — docs/MOCKS.md.",
    )
    app.state.plan = plan
    app.state.world = world

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        if request.url.path == "/health":
            return response  # проверки Docker раз в 10 секунд не засоряют лог
        inn = request.path_params.get("inn") or getattr(request.state, "inn", None)
        logger.info(
            json.dumps(
                {
                    "event": "mock_request",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path.replace(inn, mask_inn(inn)) if inn else request.url.path,
                    "inn": mask_inn(inn) if inn else None,
                    "status": response.status_code,
                    "duration_ms": round((time.monotonic() - started) * 1000),
                },
                ensure_ascii=False,
            )
        )
        return response

    @app.exception_handler(SourceUnavailable)
    async def unavailable(_: Request, __: SourceUnavailable) -> JSONResponse:
        return _error(
            503,
            "source_unavailable",
            "Сервис временно недоступен (смоделированный сбой)",
            {"Retry-After": "1"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = ", ".join(".".join(str(part) for part in error["loc"][1:]) for error in exc.errors())
        return _error(422, "validation_error", f"Неверный запрос: {fields}")

    def find(inn: str) -> Company:
        if company := companies.get(inn):
            return company
        raise HTTPException(404, {"code": "not_found", "detail": "Сведений по этому ИНН нет"})

    def invalid(inn: str) -> JSONResponse:
        return JSONResponse({"inn": inn, "result": "unexpected format", "payload": "<garbled>"})

    registry = APIRouter(prefix="/registry/v1", tags=["ЕГРЮЛ / ЕГРИП"])

    @registry.get(
        "/companies/{inn}",
        response_model=s.RegistryRecord,
        responses={404: {"model": s.Error}, 503: {"model": s.Error}},
    )
    async def get_registry_record(inn: INN):
        """Выписка из реестра: существует ли компания, её статус, ОКВЭД, руководитель, учредители."""
        behavior = await plan.apply(Source.REGISTRY, inn)
        company = find(inn)
        return invalid(inn) if behavior == Behavior.INVALID else registry_record(company, world)

    fns = APIRouter(prefix="/transparent-business/v1", tags=["ФНС «Прозрачный бизнес»"])

    @fns.get(
        "/companies/{inn}",
        response_model=s.TaxProfile,
        responses={404: {"model": s.Error}, 503: {"model": s.Error}},
    )
    async def get_tax_profile(inn: INN):
        """Доходы и расходы за год, налоги и недоимка, категория МСП, признаки недостоверности."""
        behavior = await plan.apply(Source.TRANSPARENT_BUSINESS, inn)
        company = find(inn)
        return invalid(inn) if behavior == Behavior.INVALID else tax_profile(company, world)

    bureau = APIRouter(prefix="/credit-bureau/v1", tags=["Бюро кредитных историй"])

    @bureau.post(
        "/reports",
        response_model=s.CreditReport,
        responses={404: {"model": s.Error}, 422: {"model": s.Error}, 503: {"model": s.Error}},
    )
    async def create_credit_report(data: s.CreditReportRequest, request: Request):
        """Кредитный отчёт: обязательства, платежи, просрочки, число запросов. Без согласия
        заёмщика бюро отчёт не выдаёт."""
        request.state.inn = data.inn
        if not data.consent.given:
            raise HTTPException(
                422,
                {"code": "consent_required", "detail": "Нужно согласие заёмщика на запрос кредитной истории"},
            )
        behavior = await plan.apply(Source.CREDIT_BUREAU, data.inn)
        company = find(data.inn)
        return invalid(data.inn) if behavior == Behavior.INVALID else credit_report(company)

    control = APIRouter(prefix="/_control", tags=["Управление сбоями"])

    def check_token(token: str | None) -> None:
        if config.CONTROL_TOKEN and token != config.CONTROL_TOKEN:
            raise HTTPException(403, {"code": "forbidden", "detail": "Нужен заголовок X-Control-Token"})

    ControlToken = Annotated[str | None, Header(alias="X-Control-Token")]

    @control.get("/faults")
    async def get_faults():
        """Текущие настройки сбоев по источникам и поведение по отдельным ИНН."""
        return plan.snapshot()

    @control.put("/faults/{source}")
    async def update_faults(source: Source, changes: s.FaultChanges, token: ControlToken = None):
        """Поменять задержку, долю ошибок или таймаутов источника на лету — например, чтобы
        показать, как заявка переживает недоступность бюро."""
        check_token(token)
        plan.update(source, **changes.model_dump(exclude_none=True))
        return plan.snapshot()

    @control.put("/inns/{inn}")
    async def set_inn_behavior(inn: INN, change: s.BehaviorChange, token: ControlToken = None):
        """Поведение источника по одному ИНН: unavailable, timeout, invalid или null."""
        check_token(token)
        try:
            source = Source(change.source)
            behavior = Behavior(change.behavior) if change.behavior else None
        except ValueError as exc:
            raise HTTPException(422, {"code": "validation_error", "detail": str(exc)}) from exc
        plan.set_behavior(inn, source, behavior)
        return plan.snapshot()

    @control.post("/reset")
    async def reset_faults(token: ControlToken = None):
        """Вернуть настройки из переменных окружения и поведение из синтетического мира."""
        check_token(token)
        plan.reset()
        return plan.snapshot()

    @control.get("/companies")
    async def list_companies():
        """Какие компании знают источники — подсказка для ручной проверки."""
        return [
            {
                "inn": company.inn,
                "name": company.name,
                "group": company.group.value,
                "status": company.registry.status,
            }
            for company in world.companies
        ]

    @app.get("/health", tags=["Служебное"])
    async def health():
        return {"status": "ok", "seed": world.seed, "companies": len(companies)}

    for router in (registry, fns, bureau, control):
        app.include_router(router)
    return app


def _configure_logging() -> None:
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False


_configure_logging()
app = create_app()
