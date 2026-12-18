"""Domain errors with stable codes for API and verifier output."""

from __future__ import annotations

from dataclasses import dataclass


class DomainError(Exception):
    """Base error for expected domain failures."""

    code = "DOMAIN_ERROR"

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(DomainError):
    code = "VALIDATION_ERROR"


class NotFoundError(DomainError):
    code = "NOT_FOUND"


class ConflictError(DomainError):
    """State conflict, e.g. confirming an already resolved draft."""

    code = "CONFLICT"


@dataclass(frozen=True)
class Violation:
    code: str
    message: str
    member_id: str | None = None
    recipe_id: str | None = None
    food_id: str | None = None
    limit: float | None = None
    actual: float | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "member_id": self.member_id,
            "recipe_id": self.recipe_id,
            "food_id": self.food_id,
            "limit": self.limit,
            "actual": self.actual,
        }


class InfeasibleError(DomainError):
    """Raised when no plan satisfies hard constraints."""

    code = "INFEASIBLE"

    def __init__(self, message: str, violations: list[Violation] | tuple[Violation, ...] = ()) -> None:
        super().__init__(message, details={"violations": [v.as_dict() for v in violations]})
        self.violations: tuple[Violation, ...] = tuple(violations)


class VerificationFailedError(DomainError):
    """Raised when a candidate plan fails the independent verifier."""

    code = "VERIFICATION_FAILED"

    def __init__(self, violations: list[Violation] | tuple[Violation, ...]) -> None:
        super().__init__(
            "plan failed independent verification",
            details={"violations": [v.as_dict() for v in violations]},
        )
        self.violations: tuple[Violation, ...] = tuple(violations)


class CanteenVerificationFailedError(DomainError):
    """Raised when a canteen menu/report fails independent verification."""

    code = "CANTEEN_VERIFICATION_FAILED"

    def __init__(self, violations: list[object]) -> None:
        super().__init__(
            "canteen report failed independent verification",
            details={"violations": [v.model_dump(mode="json") for v in violations]},  # type: ignore[attr-defined]
        )
        self.violations = tuple(violations)


class AIUnavailableError(DomainError):
    """Raised when the configured LLM endpoint cannot be reached."""

    code = "AI_UNAVAILABLE"


class AIOutputInvalidError(DomainError):
    """Raised when an LLM response cannot be parsed into the contract."""

    code = "AI_OUTPUT_INVALID"


class GuardrailBlockedError(DomainError):
    """Raised when input guardrails refuse a request before any LLM call."""

    code = "GUARDRAIL_BLOCKED"


class StorageUnavailableError(DomainError):
    """Raised when configured object storage cannot complete an operation."""

    code = "STORAGE_UNAVAILABLE"