"""Модели HTTP-контракта, включая ещё не подключённые эндпоинты."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, NotRequired, TypedDict
from uuid import UUID

from mt5_adapter.model.enums import (
    AccountMode,
    AllowedAccountMode,
    DealEntry,
    DealReason,
    DealType,
    ErrorCode,
    ExecutionMode,
    MarginMode,
    OperationStatus,
    OrderOutcome,
    Side,
)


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


