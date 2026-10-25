import pytest

from app.core.config import Config

URLS = {
    "CORE_DATABASE_URL": "sqlite+aiosqlite:///./a.db",
    "CATALOG_DATABASE_URL": "sqlite+aiosqlite:///./b.db",
}


@pytest.mark.parametrize(
    ("raw", "expected"), [("/api", "/api"), ("api", "/api"), ("/api/", "/api"), ("", "")]
)
def test_prefixes_are_normalized(raw: str, expected: str):
    config = Config(API_PREFIX=raw, ASSISTANT_PREFIX=raw.replace("api", "assistant"), **URLS)
    assert expected == config.API_PREFIX
    assert expected.replace("api", "assistant") == config.ASSISTANT_PREFIX


def test_old_database_variable_names_still_work():
    config = Config(
        USERS_DATABASE_URL="sqlite+aiosqlite:///./u.db", CREDITS_DATABASE_URL="sqlite+aiosqlite:///./c.db"
    )
    assert (config.CORE_DATABASE_URL, config.CATALOG_DATABASE_URL) == (
        "sqlite+aiosqlite:///./u.db",
        "sqlite+aiosqlite:///./c.db",
    )
