"""Error catalog consistency + RFC 9457 problem+json responses."""

import re
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from navbat.api.problems import HTTP_STATUS_BY_CODE
from navbat.core.errors import (
    ERROR_TITLES,
    BusinessRuleError,
    ConflictError,
    DomainError,
    ErrorCode,
    NotFoundError,
    PermissionDeniedError,
)
from navbat.main import create_app

PROBLEM_JSON = "application/problem+json"


# ---------- catalog & single status mapping ----------


def test_every_code_has_title() -> None:
    assert set(ERROR_TITLES) == set(ErrorCode)


def test_every_code_has_http_status() -> None:
    assert set(HTTP_STATUS_BY_CODE) == set(ErrorCode)


@pytest.mark.parametrize("code", list(ErrorCode))
def test_code_format(code: ErrorCode) -> None:
    assert re.fullmatch(r"[A-Z][A-Z0-9_]*", code.value)
    assert code.value == code.name


@pytest.mark.parametrize("code", list(ErrorCode))
def test_mapped_statuses_are_errors(code: ErrorCode) -> None:
    assert 400 <= HTTP_STATUS_BY_CODE[code] < 600


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (NotFoundError(), 404),
        (ConflictError(), 409),
        (BusinessRuleError(), 422),
        (PermissionDeniedError(), 403),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, DomainError) else str(value),
)
def test_domain_error_classes_map_to_status(error: DomainError, status: int) -> None:
    assert HTTP_STATUS_BY_CODE[error.code] == status


# ---------- HTTP ----------


class Payload(BaseModel):
    name: str
    seats: int


def build_app() -> FastAPI:
    app = create_app()

    @app.get("/_test/not-found")
    async def raise_not_found() -> None:
        raise NotFoundError("Booking 42 not found", booking_id=42)

    @app.get("/_test/conflict")
    async def raise_conflict() -> None:
        raise ConflictError("Slot is already taken")

    @app.get("/_test/business-rule")
    async def raise_business_rule() -> None:
        raise BusinessRuleError("Cannot book a slot in the past", slot_id="s-1")

    @app.get("/_test/explicit-code")
    async def raise_explicit_code() -> None:
        raise DomainError(code=ErrorCode.TOO_MANY_REQUESTS)

    @app.get("/_test/reserved-extension")
    async def raise_reserved_extension() -> None:
        raise NotFoundError("nope", status=200, type="hack", instance="/hack")

    @app.post("/_test/validate")
    async def validate(payload: Payload) -> Payload:
        return payload

    @app.get("/_test/crash")
    async def crash() -> None:
        raise RuntimeError("secret internal details")

    return app


@pytest.fixture
async def api() -> AsyncIterator[AsyncClient]:
    # raise_app_exceptions=False: get the 500 response instead of the exception
    transport = ASGITransport(app=build_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


async def test_domain_error_is_problem_json(api: AsyncClient) -> None:
    response = await api.get("/_test/not-found")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "urn:navbat:error:NOT_FOUND",
        "title": "Resource not found",
        "status": 404,
        "detail": "Booking 42 not found",
        "instance": "/_test/not-found",
        "code": "NOT_FOUND",
        "booking_id": 42,
    }


# --- one test per domain status: 404 / 409 / 422 ---


async def test_not_found_error_returns_404(api: AsyncClient) -> None:
    response = await api.get("/_test/not-found")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 404
    assert body["code"] == "NOT_FOUND"


async def test_conflict_error_returns_409(api: AsyncClient) -> None:
    response = await api.get("/_test/conflict")

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 409
    assert body["code"] == "CONFLICT"
    assert body["title"] == ERROR_TITLES[ErrorCode.CONFLICT]
    assert body["detail"] == "Slot is already taken"


async def test_business_rule_error_returns_422(api: AsyncClient) -> None:
    response = await api.get("/_test/business-rule")

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == 422
    assert body["code"] == "BUSINESS_RULE_VIOLATION"
    assert body["detail"] == "Cannot book a slot in the past"
    assert body["slot_id"] == "s-1"


async def test_explicit_code_without_detail(api: AsyncClient) -> None:
    response = await api.get("/_test/explicit-code")

    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "TOO_MANY_REQUESTS"
    assert "detail" not in body


async def test_extensions_cannot_override_reserved_members(api: AsyncClient) -> None:
    response = await api.get("/_test/reserved-extension")

    body = response.json()
    assert response.status_code == body["status"] == 404
    assert body["type"] == "urn:navbat:error:NOT_FOUND"
    assert body["instance"] == "/_test/reserved-extension"


async def test_validation_error(api: AsyncClient) -> None:
    response = await api.post("/_test/validate", json={"name": "x", "seats": "many"})

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["errors"] == [
        {
            "loc": ["body", "seats"],
            "msg": "Input should be a valid integer, unable to parse string as an integer",
            "type": "int_parsing",
        }
    ]
    assert "many" not in response.text  # user input is not echoed back


async def test_unknown_route_is_problem_json(api: AsyncClient) -> None:
    response = await api.get("/does-not-exist")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["code"] == "NOT_FOUND"
    assert "detail" not in body


async def test_method_not_allowed(api: AsyncClient) -> None:
    response = await api.delete("/_test/conflict")

    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"
    assert "allow" in response.headers


async def test_unhandled_error_does_not_leak(api: AsyncClient) -> None:
    response = await api.get("/_test/crash")

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text


async def test_openapi_documents_problem_schema(api: AsyncClient) -> None:
    schema = (await api.get("/openapi.json")).json()

    assert "Problem" in schema["components"]["schemas"]
    default = schema["paths"]["/health"]["get"]["responses"]["default"]
    assert PROBLEM_JSON in default["content"]
