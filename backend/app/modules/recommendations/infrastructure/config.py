from enum import StrEnum

from pydantic_settings import BaseSettings, SettingsConfigDict


class ScorerBackend(StrEnum):
    RULE_BASED = "rule_based"  # встроенные правила, работают без модели
    ML = "ml"  # модель ML-команды (транспорт — app/integrations/ml)


class RecommendationsConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    SCORER_BACKEND: ScorerBackend = ScorerBackend.RULE_BASED


recommendations_settings = RecommendationsConfig()
