from dataclasses import dataclass


@dataclass(frozen=True)
class RepoOperationState:
    status: str
    code: str | None
    error: str | None
    retcode: int | None
    comment: str | None
    mt5_call_started: int
    http_status: int | None
    http_body: bytes | None


@dataclass(frozen=True)
class RepoSLOperation(RepoOperationState):
    operation_id: str
    storage_id: str
    account_server: str
    account_login: int
    ticket: int
    expected_position_id: int
    sl: float
    expected_sl: float
