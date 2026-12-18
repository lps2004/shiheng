"""Map domain errors to stable HTTP problem responses."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shiheng.shared.errors import (
    AIUnavailableError,
    CanteenVerificationFailedError,
    ConflictError,
    DomainError,
    InfeasibleError,
    NotFoundError,
    StorageUnavailableError,
    ValidationError,
    VerificationFailedError,
)


def _status_for(error: DomainError) -> int:
    if isinstance(error, NotFoundError):
        return 404
    if isinstance(error, (InfeasibleError, ConflictError)):
        return 409
    if isinstance(error, ValidationError):
        return 422
    if isinstance(error, (AIUnavailableError, StorageUnavailableError)):
        return 503
    if isinstance(error, (VerificationFailedError, CanteenVerificationFailedError)):
        return 500
    return 400


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _handle_domain_error(_request: Request, error: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=_status_for(error),
            content={
                "error": {
                    "code": error.code,
                    "message": error.message,
                    "details": error.details,
                }
            },
        )