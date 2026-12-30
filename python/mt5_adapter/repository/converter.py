from __future__ import annotations

import math
from typing import cast, get_args
from uuid import UUID

from mt5_adapter.model.enums import ErrorCode, OperationStatus
from mt5_adapter.model.operation import OperationState, SLChangeParameters, SLOperation

from .model import RepoOperationState, RepoSLOperation


def to_repo_state(
    state: OperationState,
    *,
    mt5_call_started: bool,
    http_status: int | None,
    http_body: bytes | None,
) -> RepoOperationState:
    status = state["status"]
    if status not in get_args(OperationStatus):
        raise ValueError(f"invalid operation status: {status!r}")
    code, error = state.get("code"), state.get("error")
    if code is not None and code not in get_args(ErrorCode):
        raise ValueError(f"invalid operation error code: {code!r}")
    if error is not None:
        error = _require_type(error, str, "operation error must be a string")
    if status in ("failed", "unknown") and (code is None or error is None):
        raise ValueError("failed/unknown operation requires code and error")
    mt5_call_started = _require_type(mt5_call_started, bool, "mt5_call_started must be bool")
    retcode, comment = state.get("retcode"), state.get("comment")
    if retcode is not None:
        _int64(retcode, "retcode")
    if comment is not None:
        comment = _require_type(comment, str, "operation comment must be a string")
    if (http_status is None) != (http_body is None):
        raise ValueError("HTTP status and body must both be present or both absent")
    if http_status is not None and (
        type(http_status) is not int or not 100 <= http_status <= 599
    ):
        raise ValueError("invalid HTTP status")
    if http_body is not None:
        http_body = _require_type(http_body, bytes, "HTTP body must be bytes")
    if http_status == 204 and http_body != b"":
        raise ValueError("HTTP 204 must have an empty body")
    return RepoOperationState(
        status,
        code,
        error,
        retcode,
        comment,
        int(mt5_call_started),
        http_status,
        http_body,
    )


def to_repo_operation(operation: SLOperation) -> RepoSLOperation:
    p = operation.parameters
    _require_type(p.operation_id, UUID, "operation_id must be UUID")
    _require_type(p.storage_id, UUID, "storage_id must be UUID")
    server = _require_type(p.server, str, "account server must be a string")
    if not server:
        raise ValueError("account server must be a non-empty string")
    for name, value in (
        ("account login", p.login),
        ("ticket", p.ticket),
        ("position_id", p.expected_position_id),
    ):
        _int64(value, name)
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    for name, value in (("sl", p.sl), ("expected_sl", p.expected_sl)):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be finite")
    state = to_repo_state(
        operation.state,
        mt5_call_started=operation.mt5_call_started,
        http_status=operation.http_status,
        http_body=operation.http_body,
    )
    return RepoSLOperation(
        operation_id=str(p.operation_id),
        storage_id=str(p.storage_id),
        account_server=p.server,
        account_login=p.login,
        ticket=p.ticket,
        expected_position_id=p.expected_position_id,
        sl=p.sl,
        expected_sl=p.expected_sl,
        status=state.status,
        code=state.code,
        error=state.error,
        retcode=state.retcode,
        comment=state.comment,
        mt5_call_started=state.mt5_call_started,
        http_status=state.http_status,
        http_body=state.http_body,
    )


def to_model_operation(row: RepoSLOperation) -> SLOperation:
    if type(row.mt5_call_started) is not int or row.mt5_call_started not in (0, 1):
        raise ValueError("invalid stored mt5_call_started")
    state: OperationState = {"status": cast(OperationStatus, row.status)}
    if row.code is not None:
        state["code"] = cast(ErrorCode, row.code)
    if row.error is not None:
        state["error"] = row.error
    if row.retcode is not None:
        state["retcode"] = row.retcode
    if row.comment is not None:
        state["comment"] = row.comment
    operation = SLOperation(
        parameters=SLChangeParameters(
            UUID(row.operation_id),
            UUID(row.storage_id),
            row.account_server,
            row.account_login,
            row.ticket,
            row.expected_position_id,
            row.sl,
            row.expected_sl,
        ),
        state=state,
        mt5_call_started=bool(row.mt5_call_started),
        http_status=row.http_status,
        http_body=row.http_body,
    )
    # Повреждённая запись не превращается в достоверный результат.
    to_repo_operation(operation)
    return operation


def _int64(value: int, name: str) -> None:
    if type(value) is not int or not -(2**63) <= value < 2**63:
        raise ValueError(f"{name} must be int64")


def _require_type[T](value: object, expected: type[T], message: str) -> T:
    if not isinstance(value, expected):
        raise TypeError(message)
    return value
