from mt5_adapter.model.operation import (
    OperationConflict,
    RegisteredSLOperation,
    RegistrationResult,
    SavedOperationResult,
    SLChangeParameters,
)
from mt5_adapter.repository.operations import (
    SQLiteOperationRepository,
    StorageChangedError,
    StorageError,
)


class OperationRegistrationService:
    def __init__(self, repository: SQLiteOperationRepository) -> None:
        self._repository = repository

    def register(self, parameters: SLChangeParameters) -> RegistrationResult:
        try:
            result = self._repository.register(parameters)
        except StorageChangedError:
            return OperationConflict("storage_changed", "request belongs to a different operation storage")
        if result.kind == "created":
            return RegisteredSLOperation(result.operation)
        if result.kind == "conflict":
            return OperationConflict("operation_conflict", "operation_id is already registered with different parameters")
        operation = result.operation
        status = operation.state["status"]
        if status == "pending":
            return OperationConflict("operation_pending", "operation is pending; query its status")
        if status == "unknown":
            return OperationConflict("operation_unknown", "operation result is unknown; query its status")
        http_status, body = operation.http_status, operation.http_body
        if http_status is None or body is None:
            raise StorageError("completed operation has no saved HTTP result")
        if status == "succeeded":
            if http_status != 204 or body != b"":
                raise StorageError("succeeded operation must have a saved empty HTTP 204 result")
        elif not 400 <= http_status <= 599:
            raise StorageError("failed operation must have a saved HTTP error result")
        return SavedOperationResult(http_status, body)
