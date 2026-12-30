from dataclasses import dataclass

from mt5_adapter.model.enums import ErrorCode, OrderOutcome


@dataclass(frozen=True)
class Account:
    login: int
    server: str
    mode: str


@dataclass(frozen=True)
class Health:
    live: bool
    account: Account | None
    allowed_account_mode: str


@dataclass(frozen=True)
class OrderResult:
    ok: bool
    mode: str | None = None
    error: str | None = None
    retcode: int | None = None
    comment: str | None = None
    order: int | None = None
    deal: int | None = None
    outcome: OrderOutcome | None = None
    code: ErrorCode | None = None
