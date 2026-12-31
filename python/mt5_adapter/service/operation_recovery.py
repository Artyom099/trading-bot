import logging
from collections.abc import Callable

from mt5_adapter.model.operation import OperationState, SavedOperationResult
from mt5_adapter.repository.operations import SQLiteOperationRepository

log = logging.getLogger("mt5-adapter")


class OperationRecoveryService:
    def __init__(
        self,
        repository: SQLiteOperationRepository,
        to_http_result: Callable[[OperationState], SavedOperationResult],
    ) -> None:
        self._repository = repository
        self._to_http_result = to_http_result

    def recover(self) -> None:
        """Выполнять при старте до подключения MT5 и приёма HTTP-запросов."""
        for operation in self._repository.list_by_status("pending"):
            state = operation.state.copy()
            if operation.mt5_call_started:
                state.update(
                    status="unknown",
                    code="execution_unknown",
                    error="adapter restarted after MT5 call was marked as started; execution result is unknown",
                )
            else:
                state.update(
                    status="failed",
                    code="operation_interrupted",
                    error="adapter restarted before MT5 call started",
                )
            result = self._to_http_result(state)
            self._repository.update_state(
                operation.parameters.operation_id,
                state,
                mt5_call_started=operation.mt5_call_started,
                http_status=result.http_status,
                http_body=result.body,
            )

        for operation in self._repository.list_by_status("unknown"):
            parameters = operation.parameters
            log.warning(
                "SL operation outcome is unknown operation_id=%s server=%s login=%s "
                "ticket=%s position_id=%s reason=%s",
                parameters.operation_id,
                parameters.server,
                parameters.login,
                parameters.ticket,
                parameters.expected_position_id,
                operation.state.get("error"),
            )
