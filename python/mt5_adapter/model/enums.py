from typing import Literal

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


