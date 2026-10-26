"""Наборы правил в конфигурации (config/rules/*.toml), а не в коде.

Файл читается один раз; его версия (поле version) и SHA-256 содержимого записываются в каждую
оценку и каждое решение — любое из них можно воспроизвести и объяснить. Поменяли правила —
новая версия: старые решения остаются привязаны к своей.
"""

import hashlib
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class RulesConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    RULES_DIR: Path = ROOT / "config" / "rules"
    SCORING_RULESET: str = "scoring-v1"  # имя файла без .toml
    CREDIT_POLICY: str = "credit-policy-v1"


rules_settings = RulesConfig()


@dataclass(frozen=True)
class RulesFile:
    name: str
    version: str
    sha256: str
    text: str
    data: dict[str, Any]


@lru_cache
def load_rules(name: str, directory: Path | None = None) -> RulesFile:
    path = (directory or rules_settings.RULES_DIR) / f"{name}.toml"
    raw = path.read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    if "version" not in data:
        raise ValueError(f"{path}: нет поля version")
    return RulesFile(
        name=name,
        version=data["version"],
        sha256=hashlib.sha256(raw).hexdigest(),
        text=raw.decode("utf-8"),
        data=data,
    )
