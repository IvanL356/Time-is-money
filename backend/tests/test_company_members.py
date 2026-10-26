"""Участники компании и их права: собственник, бухгалтер, сотрудник (RBAC клиента)."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.database import core_engine
from app.modules.companies.domain.constants import CompanyPermission, MemberRole
from app.modules.companies.domain.permissions import member_permissions

P = CompanyPermission
ADD_MEMBER = text(
    "INSERT INTO company_members (company_id, user_id, role, can_submit) "
    "VALUES (:company_id, :user_id, :role, :can_submit)"
)


def test_owner_can_everything():
    assert member_permissions(MemberRole.OWNER, can_submit=True) == frozenset(CompanyPermission)


@pytest.mark.parametrize("role", [MemberRole.ACCOUNTANT, MemberRole.EMPLOYEE])
def test_staff_submits_only_with_authority(role: MemberRole):
    without = member_permissions(role, can_submit=False)
    assert {P.VIEW, P.PREPARE_APPLICATION} <= without
    assert P.SUBMIT_APPLICATION not in without
    assert P.SUBMIT_APPLICATION in member_permissions(role, can_submit=True)
    # Обязательства компании — только собственник, даже с полномочием на подачу
    for permission in (P.ACCEPT_OFFER, P.SIGN_DOCUMENTS, P.DELETE, P.MANAGE_MEMBERS):
        assert permission not in member_permissions(role, can_submit=True)


def test_only_accountant_edits_profile_besides_owner():
    assert P.EDIT_PROFILE in member_permissions(MemberRole.ACCOUNTANT, can_submit=False)
    assert P.EDIT_PROFILE not in member_permissions(MemberRole.EMPLOYEE, can_submit=True)


async def add_member(client: AsyncClient, company_id: str, role: MemberRole) -> None:
    """Участник напрямую в БД: приглашение сотрудников через API появится вместе с кабинетом."""
    user_id = (await client.get("/api/v1/auth/me")).json()["id"]
    params = {
        "company_id": uuid.UUID(company_id).hex,
        "user_id": uuid.UUID(user_id).hex,
        "role": role.value,
        "can_submit": False,
    }
    async with core_engine.begin() as connection:
        await connection.execute(ADD_MEMBER, params)


async def test_member_roles_in_api(auth_client: AsyncClient, stranger: AsyncClient):
    company = (
        await auth_client.post(
            "/api/v1/companies", json={"legal_form": "ooo", "name": "Общая", "activity": "Услуги"}
        )
    ).json()
    url = f"/api/v1/companies/{company['id']}"
    assert (await stranger.get(url)).status_code == 404  # пока не участник — компании «нет»

    await add_member(stranger, company["id"], MemberRole.ACCOUNTANT)
    assert [c["id"] for c in (await stranger.get("/api/v1/companies")).json()] == [company["id"]]
    assert (await stranger.get(f"{url}/finances")).status_code == 200
    assert (await stranger.patch(url, json={"activity": "Бухгалтерские услуги"})).status_code == 200

    resp = await stranger.delete(url)
    assert (resp.status_code, resp.json()["code"]) == (403, "company_permission_denied")
    assert (await auth_client.get(url)).json()["activity"] == "Бухгалтерские услуги"


async def test_employee_cannot_edit_profile(auth_client: AsyncClient, stranger: AsyncClient):
    company = (
        await auth_client.post(
            "/api/v1/companies", json={"legal_form": "ip", "name": "Мастерская", "activity": "Ремонт"}
        )
    ).json()
    await add_member(stranger, company["id"], MemberRole.EMPLOYEE)
    resp = await stranger.patch(f"/api/v1/companies/{company['id']}", json={"name": "Захват"})
    assert (resp.status_code, resp.json()["code"]) == (403, "company_permission_denied")


async def test_legal_form_of_company_with_inn_is_locked(demo_client: AsyncClient, companies: dict):
    company = companies["ООО «СтройДом»"]  # у демо-компаний есть ИНН
    resp = await demo_client.patch(f"/api/v1/companies/{company['id']}", json={"legal_form": "ip"})
    assert (resp.status_code, resp.json()["code"]) == (409, "company_legal_form_locked")
