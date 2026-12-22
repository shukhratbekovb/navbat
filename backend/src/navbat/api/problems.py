"""RFC 9457 problem details (`application/problem+json`) for every error response.

Body:
    {
      "type": "urn:navbat:error:NOT_FOUND",   # identifies the problem type
      "title": "Resource not found",          # stable summary from the catalog
      "status": 404,
      "detail": "Booking 42 not found",       # this occurrence, human readable
      "instance": "/bookings/42",             # request path
      "code": "NOT_FOUND",                    # extension: code from ErrorCode
      ...                                     # extension members (optional)
    }
"""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from navbat.core.errors import ERROR_TITLES, DomainError, ErrorCode

logger = logging.getLogger(__name__)

PROBLEM_MEDIA_TYPE = "application/problem+json"
PROBLEM_TYPE_PREFIX = "urn:navbat:error:"

# Reserved RFC 9457 members: extensions must not override them.
_RESERVED = frozenset({"type", "title", "status", "detail", "instance", "code"})

# ---------------------------------------------------------------------------
# THE single place where error codes get HTTP statuses.
# Domain code never chooses a status: it raises DomainError with a code.
# ---------------------------------------------------------------------------
HTTP_STATUS_BY_CODE: dict[ErrorCode, HTTPStatus] = {
    ErrorCode.BAD_REQUEST: HTTPStatus.BAD_REQUEST,  # 400
    ErrorCode.INVALID_CURSOR: HTTPStatus.BAD_REQUEST,  # 400
    ErrorCode.UNAUTHORIZED: HTTPStatus.UNAUTHORIZED,  # 401
    ErrorCode.FORBIDDEN: HTTPStatus.FORBIDDEN,  # 403
    ErrorCode.NOT_FOUND: HTTPStatus.NOT_FOUND,  # 404
    ErrorCode.METHOD_NOT_ALLOWED: HTTPStatus.METHOD_NOT_ALLOWED,  # 405
    ErrorCode.CONFLICT: HTTPStatus.CONFLICT,  # 409
    ErrorCode.VALIDATION_ERROR: HTTPStatus.UNPROCESSABLE_ENTITY,  # 422
    ErrorCode.BUSINESS_RULE_VIOLATION: HTTPStatus.UNPROCESSABLE_ENTITY,  # 422
    ErrorCode.TOO_MANY_REQUESTS: HTTPStatus.TOO_MANY_REQUESTS,  # 429
    ErrorCode.INTERNAL_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,  # 500
    ErrorCode.SERVICE_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,  # 503
}

# Reverse lookup for framework HTTPExceptions (404 for unknown route, 405, ...),
# derived from the mapping above: on shared statuses the first code wins
# (422 -> VALIDATION_ERROR).
_CODE_BY_HTTP_STATUS: dict[int, ErrorCode] = {
    status: code for code, status in reversed(HTTP_STATUS_BY_CODE.items())
}


class Problem(BaseModel):
    """Schema of an error response (for OpenAPI docs and client codegen)."""

    model_config = ConfigDict(extra="allow")

    type: str
    title: str
    status: int
    detail: str | None = None
    instance: str | None = None
    code: ErrorCode


def problem_response(
    code: ErrorCode,
    *,
    request: Request,
    detail: str | None = None,
    status: int | None = None,
    extensions: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        key: value for key, value in (extensions or {}).items() if key not in _RESERVED
    }
    body.update(
        type=f"{PROBLEM_TYPE_PREFIX}{code}",
        title=ERROR_TITLES[code],
        status=status or int(HTTP_STATUS_BY_CODE[code]),
        code=code,
        instance=request.url.path,
    )
    if detail:
        body["detail"] = detail
    return JSONResponse(
        jsonable_encoder(body),
        status_code=body["status"],
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


async def _domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    exc = cast(DomainError, exc)  # handler is registered for DomainError only
    return problem_response(exc.code, request=request, detail=exc.detail, extensions=exc.extensions)


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    exc = cast(RequestValidationError, exc)
    # Only safe fields: `input` may echo back passwords or tokens.
    errors = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg"), "type": err.get("type")}
        for err in exc.errors()
    ]
    return problem_response(
        ErrorCode.VALIDATION_ERROR,
        request=request,
        detail="One or more fields are invalid.",
        extensions={"errors": errors},
    )


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    exc = cast(StarletteHTTPException, exc)
    default = ErrorCode.INTERNAL_ERROR if exc.status_code >= 500 else ErrorCode.BAD_REQUEST
    code = _CODE_BY_HTTP_STATUS.get(exc.status_code, default)
    # Starlette's default detail is just the status phrase: don't repeat the title.
    detail = exc.detail if exc.detail != HTTPStatus(exc.status_code).phrase else None
    return problem_response(
        code,
        request=request,
        detail=detail,
        status=exc.status_code,
        headers=exc.headers,
    )


async def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    # Never leak exception text or tracebacks to the client.
    return problem_response(ErrorCode.INTERNAL_ERROR, request=request)


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)


# Use in route decorators / FastAPI(responses=...) to document errors in OpenAPI.
PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    "default": {
        "model": Problem,
        "description": "Error (RFC 9457 problem details)",
        "content": {PROBLEM_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}},
    },
}
