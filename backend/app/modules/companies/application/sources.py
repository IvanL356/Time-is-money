"""Внешние источники для модуля: клиент реестров и ФНС. Зависимость для роутера (Depends) —
в тестах её подменяют на клиент к мок-сервису в том же процессе."""

from app.integrations.external.client import ExternalSources, get_external_sources

__all__ = ["ExternalSources", "get_external_sources"]
