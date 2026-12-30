import json

from mt5_adapter.model.operation import OperationConflict, SavedOperationResult


def to_registration_response(result: OperationConflict | SavedOperationResult) -> tuple[int, bytes]:
    if isinstance(result, SavedOperationResult):
        return result.http_status, result.body

    return 409, json.dumps({"code": result.code, "error": result.error}).encode()
