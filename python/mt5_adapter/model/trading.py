from dataclasses import dataclass
from uuid import UUID

from mt5_adapter.model.enums import ErrorCode, ExecutionMode, MarginMode, OrderOutcome


@dataclass(frozen=True)
class AccountIdentity:
    login: int
    server: str


@dataclass(frozen=True)
class Account(AccountIdentity):
    mode: str
    margin_mode: MarginMode


@dataclass(frozen=True)
class Health:
    live: bool
    account: Account | None
    allowed_account_mode: str
    storage_id: UUID


@dataclass(frozen=True)
class OrderResult:
    ok: bool
    mode: ExecutionMode
    outcome: OrderOutcome
    error: str | None = None
    retcode: int | None = None
    comment: str | None = None
    order: int | None = None
    deal: int | None = None
    code: ErrorCode | None = None
