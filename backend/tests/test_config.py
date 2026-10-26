import pytest

from app.core.config import Config

URLS = {
    "CORE_DATABASE_URL": "sqlite+aiosqlite:///./a.db",
    "CATALOG_DATABASE_URL": "sqlite+aiosqlite:///./b.db",
}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("/api/v1", "/api/v1"), ("api/v1", "/api/v1"), ("/api/v1/", "/api/v1"), ("/api", "/api"), ("", "")],
)
def test_api_prefix_is_normalized(raw: str, expected: str):
    prefix = Config(API_PREFIX=raw, **URLS).API_PREFIX
    assert prefix == expected


def test_old_database_variable_names_still_work():
    config = Config(
        USERS_DATABASE_URL="sqlite+aiosqlite:///./u.db", CREDITS_DATABASE_URL="sqlite+aiosqlite:///./c.db"
    )
    assert (config.CORE_DATABASE_URL, config.CATALOG_DATABASE_URL) == (
        "sqlite+aiosqlite:///./u.db",
        "sqlite+aiosqlite:///./c.db",
    )
