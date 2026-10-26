from pydantic_settings import BaseSettings, SettingsConfigDict

# Секреты-заглушки: с ними на сервере (staging/production) приложение не стартует
INSECURE_SECRETS = {"change-me-in-.env", "change-me", ""}


class AuthConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    JWT_SECRET: str = "change-me-in-.env"
    JWT_ALG: str = "HS256"
    JWT_EXP_MINUTES: int = 60 * 24

    # Демо-доступ для локального стенда с фронтендом без настоящего входа: запрос без токена
    # выполняется от имени тестовой учётки (кабинет клиента — собственник сценариев, раздел банка —
    # менеджер, правила и журнал — аналитик). На сервере (staging/production) не запускается
    DEMO_OPEN_ACCESS: bool = False
    DEMO_CLIENT_EMAIL: str = "owner@demo.alfa-credit.test"
    DEMO_MANAGER_EMAIL: str = "manager@demo.alfa-credit.test"
    DEMO_ANALYST_EMAIL: str = "analyst@demo.alfa-credit.test"


auth_settings = AuthConfig()
