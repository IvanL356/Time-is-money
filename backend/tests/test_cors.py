import pytest
from httpx import AsyncClient


def preflight(origin: str) -> dict:
    return {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }


@pytest.mark.parametrize(
    "origin",
    [
        "http://127.0.0.1:5173",  # так открывается фронт: vite --host 127.0.0.1
        "http://localhost:5173",
        "http://127.0.0.1:4173",  # vite preview
    ],
)
async def test_local_frontend_is_allowed(client: AsyncClient, origin: str):
    for path in ("/api/companies", "/assistant/chats"):
        resp = await client.options(path, headers=preflight(origin))
        assert resp.status_code == 200, path
        assert resp.headers["access-control-allow-origin"] == origin
        assert "POST" in resp.headers["access-control-allow-methods"]


async def test_foreign_origin_is_rejected(client: AsyncClient):
    resp = await client.options("/api/companies", headers=preflight("https://evil.example.com"))
    assert resp.status_code == 400
    assert "access-control-allow-origin" not in resp.headers
