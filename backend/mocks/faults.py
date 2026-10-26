"""Инъекция сбоев: задержка, ответы 503, ответы дольше таймаута клиента, ответы не по контракту.

Два уровня. Общие настройки источника (доля ошибок и таймаутов, задержка) задаются переменными
окружения и меняются на лету через /_control. Поведение по конкретному ИНН («бюро по этой
компании всегда недоступно») задаёт синтетический мир — так сценарии проверки воспроизводимы.
"""

import asyncio
import random
from dataclasses import asdict, dataclass, replace
from enum import StrEnum

from mocks.config import MockConfig
from synthetic.model import Behavior, World


class Source(StrEnum):
    REGISTRY = "registry"
    TRANSPARENT_BUSINESS = "transparent_business"
    CREDIT_BUREAU = "credit_bureau"


class SourceUnavailable(Exception):
    """Смоделированный отказ источника — ответ 503."""


@dataclass(frozen=True)
class FaultSettings:
    latency_ms: int
    jitter_ms: int
    error_rate: float
    timeout_rate: float
    timeout_delay_ms: int


class FaultPlan:
    def __init__(self, config: MockConfig, world: World) -> None:
        self.defaults = FaultSettings(
            latency_ms=config.LATENCY_MS,
            jitter_ms=config.JITTER_MS,
            error_rate=config.ERROR_RATE,
            timeout_rate=config.TIMEOUT_RATE,
            timeout_delay_ms=config.TIMEOUT_DELAY_MS,
        )
        self.world_behaviors = {
            company.inn: {Source(source): behavior for source, behavior in company.behaviors.items()}
            for company in world.companies
            if company.behaviors
        }
        self.rng = random.Random(config.FAULT_SEED)
        self.reset()

    def reset(self) -> None:
        self.sources = dict.fromkeys(Source, self.defaults)
        self.inn_behaviors = {inn: dict(behaviors) for inn, behaviors in self.world_behaviors.items()}

    def update(self, source: Source, **changes) -> FaultSettings:
        self.sources[source] = replace(self.sources[source], **changes)
        return self.sources[source]

    def set_behavior(self, inn: str, source: Source, behavior: Behavior | None) -> None:
        behaviors = self.inn_behaviors.setdefault(inn, {})
        if behavior is None:
            behaviors.pop(source, None)
        else:
            behaviors[source] = behavior

    def snapshot(self) -> dict:
        return {
            "sources": {source.value: asdict(settings) for source, settings in self.sources.items()},
            "inn_behaviors": {
                inn: {source.value: behavior.value for source, behavior in behaviors.items()}
                for inn, behaviors in sorted(self.inn_behaviors.items())
                if behaviors
            },
        }

    async def apply(self, source: Source, inn: str) -> Behavior | None:
        """Задержка и сбои перед ответом. SourceUnavailable — ответить 503; Behavior.INVALID —
        ответить не по контракту; None — обычный ответ."""
        settings = self.sources[source]
        forced = self.inn_behaviors.get(inn, {}).get(source)
        if forced == Behavior.UNAVAILABLE:
            raise SourceUnavailable()
        if forced == Behavior.TIMEOUT or self.rng.random() < settings.timeout_rate:
            await asyncio.sleep(settings.timeout_delay_ms / 1000)
        if self.rng.random() < settings.error_rate:
            raise SourceUnavailable()
        delay = settings.latency_ms + (self.rng.randint(0, settings.jitter_ms) if settings.jitter_ms else 0)
        if delay:
            await asyncio.sleep(delay / 1000)
        return Behavior.INVALID if forced == Behavior.INVALID else None
