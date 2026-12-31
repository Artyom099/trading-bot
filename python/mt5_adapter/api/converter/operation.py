import json

from mt5_adapter.model.operation import (
    OperationConflict,
    OperationState,
    SavedOperationResult,
)


def to_registration_response(result: OperationConflict | SavedOperationResult) -> tuple[int, bytes]:
    if isinstance(result, SavedOperationResult):
        return result.http_status, result.body

    return 409, json.dumps({"code": result.code, "error": result.error}).encode()


def to_recovery_result(state: OperationState) -> SavedOperationResult:
    status = 503 if state["status"] == "failed" else 502
    body = {key: value for key, value in state.items() if key != "status"}
    return SavedOperationResult(status, json.dumps(body).encode())
