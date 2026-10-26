from pydantic_settings import BaseSettings, SettingsConfigDict

from synthetic.generator import DEFAULT_CLIENTS, DEFAULT_PROSPECTS, DEFAULT_SEED, generate_world
from synthetic.model import World


class SyntheticConfig(BaseSettings):
    """Параметры мира. Бэкенд и мок-сервисы должны получать одинаковые значения — тогда
    компании кабинета находятся в реестрах, а их кредитные истории — в бюро."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    SYNTHETIC_SEED: int = DEFAULT_SEED
    SYNTHETIC_CLIENTS: int = DEFAULT_CLIENTS  # фоновые клиенты банка со своими владельцами
    SYNTHETIC_PROSPECTS: int = DEFAULT_PROSPECTS  # компании только в реестрах


def world_from_settings(config: SyntheticConfig | None = None) -> World:
    config = config or SyntheticConfig()
    return generate_world(config.SYNTHETIC_SEED, config.SYNTHETIC_CLIENTS, config.SYNTHETIC_PROSPECTS)
