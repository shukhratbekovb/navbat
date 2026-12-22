"""Error catalog (справочник кодов ошибок) and domain exceptions.

Pure domain: no HTTP here. Status codes are assigned in ONE place:
`navbat.api.problems.HTTP_STATUS_BY_CODE`.

Adding a new error:
    1. add a member to `ErrorCode` and its title to `ERROR_TITLES`
    2. map it to an HTTP status in `navbat.api.problems.HTTP_STATUS_BY_CODE`
    3. raise `DomainError(code=ErrorCode.X, detail="...")` or a subclass.
Tests fail if a code is missing from either mapping.
"""

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Stable machine-readable codes. Clients switch on these, never on text.

    Never rename or reuse a published code: add a new one instead.
    """

    # --- request / protocol ---
    BAD_REQUEST = "BAD_REQUEST"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_CURSOR = "INVALID_CURSOR"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    CONFLICT = "CONFLICT"
    TOO_MANY_REQUESTS = "TOO_MANY_REQUESTS"

    # --- domain (business rules) ---
    BUSINESS_RULE_VIOLATION = "BUSINESS_RULE_VIOLATION"

    # --- server ---
    INTERNAL_ERROR = "INTERNAL_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"


# Short, stable summary of each problem type (RFC 9457 "title").
ERROR_TITLES: dict[ErrorCode, str] = {
    ErrorCode.BAD_REQUEST: "Bad request",
    ErrorCode.VALIDATION_ERROR: "Request validation failed",
    ErrorCode.INVALID_CURSOR: "Invalid pagination cursor",
    ErrorCode.UNAUTHORIZED: "Authentication required",
    ErrorCode.FORBIDDEN: "Access denied",
    ErrorCode.NOT_FOUND: "Resource not found",
    ErrorCode.METHOD_NOT_ALLOWED: "Method not allowed",
    ErrorCode.CONFLICT: "Conflict with current state",
    ErrorCode.TOO_MANY_REQUESTS: "Too many requests",
    ErrorCode.BUSINESS_RULE_VIOLATION: "Business rule violated",
    ErrorCode.INTERNAL_ERROR: "Internal server error",
    ErrorCode.SERVICE_UNAVAILABLE: "Service temporarily unavailable",
}


class DomainError(Exception):
    """Base for all expected, client-facing errors.

    `detail` is shown to the client: never put secrets or internals there.
    `extensions` become extra members of the problem document
    (e.g. `{"slot_id": "..."}`), they must be JSON-serializable.
    """

    code: ErrorCode = ErrorCode.BUSINESS_RULE_VIOLATION

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: ErrorCode | None = None,
        **extensions: Any,
    ) -> None:
        if code is not None:
            self.code = code
        self.detail = detail
        self.extensions = extensions
        super().__init__(detail or ERROR_TITLES[self.code])

    @property
    def title(self) -> str:
        return ERROR_TITLES[self.code]


# Typical domain errors. HTTP status comes from the single mapping in the API layer:
#   NotFoundError -> 404, ConflictError -> 409, BusinessRuleError -> 422,
#   PermissionDeniedError -> 403.


class NotFoundError(DomainError):
    """Entity does not exist (or is not visible to the caller)."""

    code = ErrorCode.NOT_FOUND


class ConflictError(DomainError):
    """Operation clashes with current state: duplicate, already taken, stale version."""

    code = ErrorCode.CONFLICT


class PermissionDeniedError(DomainError):
    """Caller is known but not allowed to do this."""

    code = ErrorCode.FORBIDDEN


class BusinessRuleError(DomainError):
    """Input is well-formed but breaks a business rule (e.g. booking in the past)."""

    code = ErrorCode.BUSINESS_RULE_VIOLATION
