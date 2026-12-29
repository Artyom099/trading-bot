"""Модели HTTP-контракта без обработчиков, валидации и обращений к MT5/SQLite."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, NotRequired, TypedDict
from uuid import UUID

Side = Literal["buy", "sell"]
AccountMode = Literal["demo", "real", "contest"]
AllowedAccountMode = Literal["demo", "real"]
MarginMode = Literal["hedging", "netting", "exchange"]
ExecutionMode = Literal["live", "dry-run"]
OrderOutcome = Literal["filled", "partial", "rejected", "unknown", "dry_run"]
OperationStatus = Literal["pending", "succeeded", "failed", "unknown"]
DealEntry = Literal["in", "out", "inout", "out_by"]
DealType = Literal[
    "buy", "sell", "balance", "credit", "charge", "correction", "bonus",
    "commission", "commission_daily", "commission_monthly",
    "commission_agent_daily", "commission_agent_monthly", "interest",
    "buy_canceled", "sell_canceled", "dividend", "dividend_franked", "tax",
]
DealReason = Literal[
    "client", "mobile", "web", "expert", "sl", "tp", "so", "rollover",
    "vmargin", "split", "corporate_action",
]
ErrorCode = Literal[
    "invalid_request", "account_mode_not_allowed", "position_closed",
    "position_not_found", "operation_not_found", "unknown_symbol",
    "account_changed", "sl_changed", "operation_pending", "operation_unknown",
    "operation_conflict", "storage_changed", "unsupported_filling_mode",
    "mt5_rejected", "execution_unknown", "internal_error", "mt5_unavailable",
    "operation_interrupted",
]


class Account(TypedDict):
    server: str
    login: int


class AccountInfo(Account):
    mode: AccountMode
    margin_mode: MarginMode


class HealthResponse(TypedDict):
    status: Literal["ok"]
    live: bool
    storage_id: str
    account: AccountInfo | None
    allowed_account_mode: AllowedAccountMode


class OrderRequest(TypedDict):
    side: Side
    symbol: str
    volume: float
    sl: NotRequired[float | None]
    tp: NotRequired[float | None]
    comment: NotRequired[str]
    magic: NotRequired[int]


class OrderResponse(TypedDict):
    ok: bool
    mode: ExecutionMode
    outcome: OrderOutcome
    code: NotRequired[ErrorCode]
    error: NotRequired[str]
    retcode: NotRequired[int]
    comment: NotRequired[str]
    order: NotRequired[int]
    deal: NotRequired[int]


class Position(TypedDict):
    ticket: int
    position_id: int
    magic: int
    symbol: str
    side: Side
    price_open: float
    sl: float
    tp: float
    time_msc: int


class PositionsResponse(TypedDict):
    account: Account
    positions: list[Position]


class Deal(TypedDict):
    ticket: int
    order: int
    position_id: int
    magic: int
    symbol: str
    type: DealType
    entry: DealEntry
    reason: DealReason
    volume: float
    time_msc: int


@dataclass(frozen=True)
class DealsPeriodQuery:
    from_time: datetime
    to_time: datetime


@dataclass(frozen=True)
class PositionDealsQuery:
    position_id: int


class DealsResponse(TypedDict):
    account: Account
    deals: list[Deal]


class PositionDealsResponse(DealsResponse):
    opening_complete: bool | None


class ChangeSLRequest(TypedDict):
    operation_id: str
    storage_id: str
    account: Account
    expected_position_id: int
    sl: float
    expected_sl: float


@dataclass(frozen=True)
class OperationQuery:
    operation_id: UUID


class OperationState(TypedDict):
    status: OperationStatus
    code: NotRequired[ErrorCode]
    error: NotRequired[str]
    retcode: NotRequired[int]
    comment: NotRequired[str]


class OperationResponse(OperationState):
    storage_id: str
    operation_id: str
    account: Account
    ticket: int
    expected_position_id: int


class ErrorResponse(TypedDict):
    code: ErrorCode
    error: str
    retcode: NotRequired[int]
    comment: NotRequired[str]
    storage_id: NotRequired[str]


@dataclass(frozen=True)
class SLChangeParameters:
    """Разобранные параметры операции, включая тикет из пути PATCH."""

    operation_id: UUID
    storage_id: UUID
    server: str
    login: int
    ticket: int
    expected_position_id: int
    sl: float
    expected_sl: float


@dataclass(frozen=True)
class SLOperation:
    """Запись реестра адаптера; HTTP-статус относится к исходному PATCH."""

    parameters: SLChangeParameters
    state: OperationState
    mt5_call_started: bool = False
    http_status: int | None = None
