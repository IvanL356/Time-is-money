"""Клиент OpenAI-совместимого API: POST {LLM_BASE_URL}/chat/completions. Ошибки — те же, что у
модели ML-команды, поэтому вызывающий отвечает без ИИ так же, как при её недоступности."""

import logging

import httpx

from app.integrations.llm.config import LLMConfig, llm_settings
from app.integrations.ml.errors import MLBadResponse, MLUnavailable

logger = logging.getLogger(__name__)


async def chat_completion(
    messages: list[dict[str, str]],
    config: LLMConfig | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Текст ответа модели на диалог [{role, content}]. transport — для тестов."""
    config = config or llm_settings
    if not config.is_configured:
        logger.warning("LLM: не заданы LLM_BASE_URL и LLM_MODEL — ответ без стороннего ИИ")
        raise MLUnavailable()
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"} if config.LLM_API_KEY else {}
    body = {"model": config.LLM_MODEL, "messages": messages, "temperature": config.LLM_TEMPERATURE}
    try:
        async with httpx.AsyncClient(
            timeout=config.LLM_TIMEOUT_SECONDS, headers=headers, transport=transport
        ) as client:
            response = await client.post(f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions", json=body)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("LLM: провайдер не ответил: %s", exc)
        raise MLUnavailable() from exc
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise MLBadResponse() from exc
    if not isinstance(content, str) or not content.strip():
        raise MLBadResponse()
    return content.strip()
