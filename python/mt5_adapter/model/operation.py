from dataclasses import dataclass
from typing import Literal, NotRequired, TypedDict
from uuid import UUID

from mt5_adapter.model.enums import ErrorCode, OperationStatus


class OperationState(TypedDict):
    status: OperationStatus
    code: NotRequired[ErrorCode]
    error: NotRequired[str]
    retcode: NotRequired[int]
    comment: NotRequired[str]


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
    # None — HTTP-результат ещё не сохранён; b"" — сохранённый пустой ответ.
    http_body: bytes | None = None


@dataclass(frozen=True)
class OperationRegistration:
    kind: Literal["created", "repeated", "conflict"]
    operation: SLOperation


@dataclass(frozen=True)
class RegisteredSLOperation:
    """Только этот результат разрешает обработчику продолжить исполнение."""

    operation: SLOperation


@dataclass(frozen=True)
class SavedOperationResult:
    http_status: int
    body: bytes


@dataclass(frozen=True)
class OperationConflict:
    code: Literal["storage_changed", "operation_conflict", "operation_pending", "operation_unknown"]
    error: str


RegistrationResult = RegisteredSLOperation | SavedOperationResult | OperationConflict
