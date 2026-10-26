"""HTTP dialogue and product matching with a lazily loaded local classifier."""

from __future__ import annotations

import argparse
import hmac
import os
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, ValidationError

from .catalog import retrieve_catalog
from .chat import (
    ChatPayload,
    CompanyContext,
    ModelUnavailable,
    SlotValues,
    StartPayload,
    company_slots,
    dialogue_backend,
    merge_parameters,
    reply_to_chat,
    start_chat,
)
from .documents import checklist, classify_document
from .exchange import (
    ExchangeStore,
    MLRequest,
    MLResponse,
    RequestConflict,
    RequestInProgress,
)
from .labels import INTENT_LABELS
from .predict import DEFAULT_MODEL, CreditIntentClassifier
from .profile import fetch_profile
from .slots import extract_profile_slots

HTML_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Кредитный интент ММБ</title>
  <style>
    :root { color-scheme: light; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
           max-width: 720px; margin: 40px auto; padding: 0 16px; color: #0B1F35; }
    h1 { font-size: 22px; margin-bottom: 8px; }
    p.hint { color: #5a6b7d; margin-top: 0; }
    textarea { width: 100%; min-height: 110px; font-size: 16px; padding: 12px;
               border: 1px solid #c9d4e0; border-radius: 8px; box-sizing: border-box; }
    button { margin-top: 12px; background: #EF3124; color: #fff; border: 0;
             padding: 10px 18px; border-radius: 8px; font-size: 16px; cursor: pointer; }
    pre { background: #0B1F35; color: #fff; padding: 16px; border-radius: 8px;
          overflow: auto; white-space: pre-wrap; }
    #dialogue p { white-space: pre-wrap; overflow-wrap: anywhere; }
    .err { color: #EF3124; }
  </style>
</head>
<body>
  <h1>Подбор кредита для бизнеса</h1>
  <p class="hint">Виктор сравнит готовые расчёты по стратегиям. Для персональных условий откройте чат компании в кабинете. Решение о выдаче принимает банк.</p>
  <div id="dialogue" aria-live="polite"></div>
  <textarea id="text" placeholder="Помоги выбрать кредитную стратегию" disabled></textarea>
  <div><button id="go" disabled>Отправить</button> <button id="reset">Новый диалог</button></div>
  <p id="status" role="status"></p>
  <p id="source" class="hint"></p>
  <details><summary>Последний ответ API</summary><pre id="out">{}</pre></details>
  <script>
    const input = document.getElementById("text");
    const go = document.getElementById("go");
    const reset = document.getElementById("reset");
    const status = document.getElementById("status");
    const source = document.getElementById("source");
    const out = document.getElementById("out");
    const dialogue = document.getElementById("dialogue");
    let messages = [];
    let pending = null;
    let opening = null;
    let introReady = false;

    function showMessage(role, content) {
      const row = document.createElement("p");
      const label = document.createElement("strong");
      label.textContent = role === "user" ? "Вы: " : "Помощник: ";
      row.append(label, document.createTextNode(content));
      dialogue.append(row);
    }
    function setBusy(busy) {
      go.disabled = reset.disabled = busy;
      input.disabled = busy || !introReady || pending !== null;
    }
    async function readReply(response) {
      const data = await response.json();
      out.textContent = JSON.stringify(data, null, 2);
      if (!response.ok || data.status !== "ok" || !data.payload?.content?.trim()) {
        throw new Error(data.detail || data.error || "Сервис временно недоступен");
      }
      const provider = data.payload.question_backend;
      if (provider?.startsWith("qwen")) {
        source.textContent = "Реплика: локальная " + provider + " (CPU)";
      } else if (data.payload.question_error) {
        source.textContent = "Резервный вопрос: ответ модели не прошёл проверку или модель недоступна";
      } else {
        source.textContent = data.payload.stage === "ready"
          ? (data.payload.strategies ? "Сравнение расчётов backend" : "Локальный классификатор и каталог продуктов")
          : "Проверенный вводный запрос";
      }
      return data.payload;
    }
    async function openDialogue() {
      if (!opening) {
        opening = {request_id: crypto.randomUUID(), task: "chat",
          created_at: new Date().toISOString(), payload: {context: {}}};
      }
      setBusy(true);
      status.classList.remove("err");
      status.textContent = "Помощник готовит список данных…";
      try {
        const response = await fetch("/chat/start", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify(opening)
        });
        const reply = await readReply(response);
        messages.push({role: "assistant", content: reply.content});
        showMessage("assistant", reply.content);
        opening = null;
        introReady = true;
        status.textContent = "";
        go.textContent = "Отправить";
      } catch (error) {
        status.classList.add("err");
        status.textContent = "Не удалось открыть диалог: " + error.message;
        go.textContent = "Повторить открытие";
        // Keep the same opening envelope until a real intro has arrived.
      } finally {
        setBusy(false);
        if (introReady) input.focus();
      }
    }
    reset.onclick = () => {
      messages = [];
      pending = null;
      opening = null;
      introReady = false;
      dialogue.replaceChildren();
      input.value = "";
      out.textContent = "{}";
      source.textContent = "";
      openDialogue();
    };
    go.onclick = async () => {
      if (!introReady) {
        await openDialogue();
        return;
      }
      const text = input.value.trim();
      if (!pending && !text) return;
      if (!pending) {
        messages.push({role: "user", content: text});
        showMessage("user", text);
        pending = {request_id: crypto.randomUUID(), task: "chat",
          created_at: new Date().toISOString(), payload: {messages: [...messages], context: {}}};
      }
      setBusy(true);
      status.classList.remove("err");
      status.textContent = "Помощник отвечает…";
      try {
        const response = await fetch("/chat", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify(pending)
        });
        const reply = await readReply(response);
        messages.push({role: "assistant", content: reply.content});
        showMessage("assistant", reply.content);
        pending = null;
        input.value = "";
        status.textContent = reply.stage === "ready" ? "Подбор выполнен" : "";
        go.textContent = "Отправить";
      } catch (error) {
        status.classList.add("err");
        status.textContent = "Не удалось получить ответ: " + error.message;
        go.textContent = "Повторить отправку";
        // A retry sends the identical envelope, so the server can replay it safely.
      } finally {
        setBusy(false);
        if (!input.disabled) input.focus();
      }
    };
    openDialogue();
  </script>
</body>
</html>
"""


class DocumentRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=20_000)
    intent: str | None = None
    already_uploaded: list[str] = Field(default_factory=list)


class DocumentResponse(BaseModel):
    document_type: str
    confidence: float
    sensitive_redacted: bool
    excerpt_chars: int
    checklist: dict | None = None


class PredictRequest(BaseModel):
    text: str = Field(
        ..., min_length=1, max_length=4000, description="фраза предпринимателя"
    )
    retrieve_products: bool = True
    slots: SlotValues | None = None
    company_id: UUID | None = None
    consult: bool = Field(
        default=True,
        description="сначала собрать данные агентом; False — прямой диагностический вызов модели",
    )


class PredictItem(BaseModel):
    intent: str
    title: str
    confidence: float


class AgentPayload(BaseModel):
    question: str
    followups: list[str]
    suggested_intent: str | None
    reason: str
    provider: str
    model: str | None
    status: str = "ok"
    referenced_product_ids: list[str] = Field(default_factory=list)
    error: dict | None = None


class PredictResponse(BaseModel):
    intent: str | None = None
    title: str | None = None
    confidence: float | None = None
    needs_clarification: bool = True
    product_hint: str | None = None
    scores: dict[str, float] = Field(default_factory=dict)
    top2: list[PredictItem] = Field(default_factory=list)
    backend: str
    slots: dict = Field(default_factory=dict)
    missing_slots: list[str] = Field(default_factory=list)
    stage: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
    agent: AgentPayload | None = None
    catalog: dict | None = None
    profile: dict | None = None


@lru_cache(maxsize=2)
def get_classifier(model_path: str | None = None, backend: str = "linearsvc"):
    if backend == "transformer":
        from credit_intent_transformer.predict import DEFAULT_MODEL as NEURAL_MODEL
        from credit_intent_transformer.predict import CreditIntentTransformer

        return CreditIntentTransformer(Path(model_path) if model_path else NEURAL_MODEL)
    if backend != "linearsvc":
        raise ValueError("backend must be linearsvc or transformer")
    path = Path(model_path) if model_path else DEFAULT_MODEL
    if not path.exists():
        raise FileNotFoundError(f"model not found: {path}")
    return CreditIntentClassifier(path)


def require_api_key(authorization: str | None = Header(default=None)) -> None:
    expected = os.getenv("CREDIT_AI_API_KEY", "")
    if expected and not hmac.compare_digest(authorization or "", "Bearer " + expected):
        raise HTTPException(status_code=401, detail="invalid_service_key")


def create_app(
    model_path: Path | str | None = None,
    *,
    backend: str | None = None,
    exchange_path: Path | None = None,
    chat_mode: str | None = None,
) -> FastAPI:
    chat_mode = chat_mode or os.getenv("CREDIT_CHAT_MODE", "strategies")
    if chat_mode not in {"strategies", "intake"}:
        raise ValueError("chat_mode must be strategies or intake")
    backend = backend or os.environ.get("CREDIT_INTENT_BACKEND", "linearsvc")
    if backend not in {"linearsvc", "transformer"}:
        raise ValueError("backend must be linearsvc or transformer")
    app = FastAPI(
        title="Credit intent",
        description="Классификатор интента для кредитного кабинета ММБ. Не принимает кредитное решение.",
        version="0.1.0",
    )
    dialogue_backend()  # Reject unsupported dialogue configuration before serving.
    resolved = str(Path(model_path)) if model_path else None
    classifier_loaded = False

    def load_classifier():
        nonlocal classifier_loaded
        classifier = get_classifier(resolved, backend)
        classifier_loaded = True
        return classifier

    def require_profile_access(company_id: UUID | None) -> None:
        # Even a cached response with a company ID requires the service boundary.
        if company_id is not None and not os.getenv("CREDIT_AI_API_KEY"):
            raise HTTPException(
                status_code=503, detail="profile_lookup_requires_service_key"
            )

    def load_profile(company_id: UUID) -> dict:
        require_profile_access(company_id)
        profile = fetch_profile(str(company_id))
        if profile.get("status") not in {"ok", "not_found"}:
            raise HTTPException(status_code=502, detail="backend_profile_unavailable")
        if profile["status"] == "ok":
            try:
                company = CompanyContext.model_validate(profile["company"]).model_dump(
                    exclude_none=True
                )
                SlotValues.model_validate(company_slots(company))
            except (KeyError, ValidationError) as exc:
                raise HTTPException(
                    status_code=502, detail="backend_profile_unavailable"
                ) from exc
        return profile

    def hydrate_profile(payload: dict) -> tuple[dict, dict | None]:
        """Resolve the company before Gemini; never merge a stale caller snapshot."""
        company_id = payload.get("company_id")
        if company_id is None:
            return payload, None
        profile = load_profile(UUID(str(company_id)))
        company = (
            CompanyContext.model_validate(profile["company"]).model_dump(
                exclude_none=True
            )
            if profile["status"] == "ok"
            else None
        )
        context = {**(payload.get("context") or {}), "company": company}
        return {**payload, "context": context}, profile

    def handle_chat(payload: dict, *, opening: bool = False) -> dict:
        # ExchangeStore invokes this only for a new request, after its replay check.
        if chat_mode == "strategies":
            from .strategy_chat import reply, start

            return start(payload) if opening else reply(payload)
        hydrated, profile = hydrate_profile(payload)
        response = (
            start_chat(hydrated)
            if opening
            else reply_to_chat(hydrated, load_classifier)
        )
        if profile is not None:
            response["profile"] = profile
        return response

    @lru_cache(maxsize=1)
    def exchange_store():
        return ExchangeStore(exchange_path)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML_PAGE

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "backend": backend,
            "model": resolved
            or str(
                Path(__file__).resolve().parents[2] / "models" / "rubert-tiny2-v2"
                if backend == "transformer"
                else DEFAULT_MODEL
            ),
            "labels": list(INTENT_LABELS),
            "classifier_loaded": classifier_loaded,
            "dialogue_backend": dialogue_backend(),
            "chat_mode": chat_mode,
            "assistant_name": "Виктор" if chat_mode == "strategies" else None,
            "strategy_products": ["express-loan", "working-capital", "investment"],
            "external_model_required": chat_mode == "intake"
            and dialogue_backend() == "remote",
            "inference_device": os.getenv("CREDIT_INTENT_DEVICE", "auto"),
            "inference_threads": int(os.getenv("CREDIT_INTENT_THREADS", "2")),
            "question_model": (
                os.getenv("CREDIT_LOCAL_LLM_MODEL", "qwen2.5-0.5b-instruct") + "-q4_k_m"
                if os.getenv("CREDIT_LOCAL_LLM_ENABLED") == "1"
                else None
            ),
            "tasks": ["chat"],
            "service_key_required": bool(os.getenv("CREDIT_AI_API_KEY")),
        }

    @app.post("/documents/classify", response_model=DocumentResponse)
    def classify(req: DocumentRequest) -> dict:
        result = classify_document(req.text)
        uploaded = [*req.already_uploaded, result["document_type"]]
        if req.intent:
            try:
                result["checklist"] = checklist(req.intent, uploaded)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        return result

    @app.post("/predict", response_model=PredictResponse)
    def predict(req: PredictRequest, _: None = Depends(require_api_key)) -> dict:
        text = req.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="text is empty")
        try:
            updates = extract_profile_slots(text)
            if req.slots is not None:
                updates.update(req.slots.model_dump(exclude_none=True))
            company = None
            profile = None
            if req.company_id is not None:
                profile = load_profile(req.company_id)
                if profile["status"] == "ok":
                    company = CompanyContext.model_validate(
                        profile["company"]
                    ).model_dump(exclude_none=True)
            if req.consult:
                reply = reply_to_chat(
                    {
                        "messages": [{"role": "user", "content": text}],
                        "context": {"company": company},
                    },
                    load_classifier,
                    known_slots=(
                        req.slots.model_dump(exclude_none=True) if req.slots else {}
                    ),
                    include_prediction=True,
                    retrieve_products=req.retrieve_products,
                )
                result = reply.pop("prediction")
                if result is None:
                    result = {
                        "backend": backend,
                        "slots": {**reply["business"], **reply["extracted"]},
                        "agent": {
                            "status": "ok",
                            "question": reply["content"],
                            "followups": [],
                            "suggested_intent": None,
                            "reason": "",
                            "provider": (
                                "local_rules"
                                if dialogue_backend() == "local"
                                else "openai_compatible"
                            ),
                            "model": (
                                None
                                if dialogue_backend() == "local"
                                else os.getenv("CREDIT_AGENT_MODEL")
                            ),
                        },
                    }
                result["stage"] = reply["stage"]
                result["missing_fields"] = reply["missing_fields"]
            else:
                # Explicit diagnostic mode; the normal chat never uses this bypass.
                result = load_classifier().predict_with_agent(text, consult=False)
                if updates or company:
                    merge_parameters(result, updates, company)
                if req.retrieve_products:
                    result["catalog"] = retrieve_catalog(
                        result["intent"],
                        result.get("slots"),
                        needs_clarification=result["needs_clarification"],
                    )
            if profile is not None:
                result["profile"] = profile
            return result
        except ModelUnavailable as exc:
            raise HTTPException(
                status_code=502, detail="consultant_unavailable"
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/chat/start", response_model=MLResponse)
    def open_chat(envelope: MLRequest, _: None = Depends(require_api_key)):
        if envelope.task != "chat":
            raise HTTPException(status_code=422, detail="task_must_be_chat")
        try:
            request = StartPayload.model_validate(envelope.payload)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail="invalid_start_payload"
            ) from exc
        require_profile_access(request.company_id)
        try:
            return exchange_store().run(
                envelope, lambda request: handle_chat(request.payload, opening=True)
            )
        except RequestConflict as exc:
            raise HTTPException(
                status_code=409, detail="request_id_payload_conflict"
            ) from exc
        except RequestInProgress as exc:
            raise HTTPException(
                status_code=425,
                detail="request_in_progress",
                headers={"Retry-After": "2"},
            ) from exc
        except ModelUnavailable as exc:
            raise HTTPException(
                status_code=502, detail="consultant_unavailable"
            ) from exc

    @app.post("/chat", response_model=MLResponse)
    def chat(envelope: MLRequest, _: None = Depends(require_api_key)):
        if envelope.task != "chat":
            raise HTTPException(status_code=422, detail="task_must_be_chat")
        try:
            request = ChatPayload.model_validate(envelope.payload)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="invalid_chat_payload") from exc
        require_profile_access(request.company_id)
        try:
            return exchange_store().run(
                envelope,
                lambda request: handle_chat(request.payload),
            )
        except RequestConflict as exc:
            raise HTTPException(
                status_code=409, detail="request_id_payload_conflict"
            ) from exc
        except RequestInProgress as exc:
            raise HTTPException(
                status_code=425,
                detail="request_in_progress",
                headers={"Retry-After": "2"},
            ) from exc
        except ModelUnavailable as exc:
            raise HTTPException(
                status_code=502, detail="consultant_unavailable"
            ) from exc

    @app.post("/score", response_model=MLResponse)
    def score(envelope: MLRequest, _: None = Depends(require_api_key)):
        if envelope.task != "score":
            raise HTTPException(status_code=422, detail="task_must_be_score")
        # No trained underwriting model is shipped. Do not turn intent confidence
        # or generated text into a probability of loan approval.
        return MLResponse(
            request_id=envelope.request_id,
            status="error",
            error="scoring_model_not_configured",
        )

    return app


app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve LinearSVC credit-intent API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8089)
    parser.add_argument("--model", type=Path)
    parser.add_argument(
        "--backend",
        choices=["linearsvc", "transformer"],
        default=os.environ.get("CREDIT_INTENT_BACKEND", "linearsvc"),
    )
    args = parser.parse_args()
    get_classifier.cache_clear()
    serving_app = create_app(args.model, backend=args.backend)
    import uvicorn

    uvicorn.run(serving_app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
