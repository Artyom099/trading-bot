from mt5_adapter.model.trading import Health, OrderResult


def to_health_response(health: Health) -> dict[str, object]:
    account = health.account
    return {
        "status": "ok",
        "live": health.live,
        "account": {
            "login": account.login, 
            "server": account.server, 
            "mode": account.mode, 
            "margin_mode": account.margin_mode,
        } if account else None,
        "allowed_account_mode": health.allowed_account_mode,
        "storage_id": str(health.storage_id),
    }


def to_order_response(result: OrderResult) -> dict[str, object]:
    response: dict[str, object] = {"ok": result.ok}
    for field in ("mode", "error", "retcode", "comment", "order", "deal", "outcome", "code"):
        value = getattr(result, field)
        if value is not None:
            response[field] = value
    return response


def order_http_status(result: OrderResult) -> int:
    if result.outcome in ("filled", "partial", "dry_run"):
        return 200
    if result.outcome == "unknown":
        return 502
    statuses = {
        "invalid_request": 400,
        "account_mode_not_allowed": 403,
        "unknown_symbol": 404,
        "unsupported_filling_mode": 422,
        "internal_error": 500,
        "mt5_unavailable": 503,
        "mt5_rejected": 502,
    }
    return statuses.get(result.code or "internal_error", 500)
