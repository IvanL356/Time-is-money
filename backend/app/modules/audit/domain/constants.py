from enum import StrEnum


class AuditActor(StrEnum):
    """Кто совершил действие. Конкретный пользователь — actor_user_id и роль на тот момент."""

    CLIENT = "client"
    BANK = "bank"
    SYSTEM = "system"


# prev_hash самой первой записи журнала
GENESIS_HASH = "0" * 64
