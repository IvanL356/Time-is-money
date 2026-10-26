from httpx import AsyncClient


async def test_register_login_me(client: AsyncClient):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "Owner@Example.com", "password": "secret123", "full_name": "Анна"},
    )
    assert resp.status_code == 201
    assert resp.json()["email"] == "owner@example.com"
    assert resp.json()["last_login_at"] is None

    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "owner@example.com", "password": "secret123", "full_name": "Анна"},
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "email_taken"

    resp = await client.post(
        "/api/v1/auth/login", data={"username": "owner@example.com", "password": "wrong-pass"}
    )
    assert resp.status_code == 401

    resp = await client.post(
        "/api/v1/auth/login", data={"username": "owner@example.com", "password": "secret123"}
    )
    token = resp.json()["access_token"]

    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Анна"
    assert resp.json()["last_login_at"].endswith("Z"), "вход запоминается для аналитики"


async def test_password_longer_than_72_bytes_is_rejected_not_crashing(client: AsyncClient):
    # 42 символа кириллицей = 84 байта: bcrypt 5 на таком пароле падает
    long_password = "пароль" * 7
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "long-pass@example.com", "password": long_password, "full_name": "Анна"},
    )
    assert resp.status_code == 422
    assert "72 байта" in resp.text

    resp = await client.post(
        "/api/v1/auth/login", data={"username": "owner@example.com", "password": long_password}
    )
    assert resp.status_code == 401


async def test_protected_routes_require_token(client: AsyncClient):
    for path in ("/api/v1/auth/me", "/api/v1/companies", "/api/v1/consultations"):
        resp = await client.get(path)
        assert resp.status_code == 401, path


async def test_bad_token_is_rejected(client: AsyncClient):
    resp = await client.get("/api/v1/companies", headers={"Authorization": "Bearer not-a-jwt"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_token"


async def test_health_and_ready(client: AsyncClient):
    assert (await client.get("/health")).json()["status"] == "ok"
    resp = await client.get("/ready")
    assert resp.status_code == 200
    assert resp.json()["checks"] == {"core_db": True, "catalog_db": True}
