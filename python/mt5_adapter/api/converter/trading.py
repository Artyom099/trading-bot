from mt5_adapter.model.trading import Health, OrderResult


def to_health_response(health: Health) -> dict[str, object]:
    account = health.account
    return {
        "status": "ok",
        "live": health.live,
        "account": {"login": account.login, "server": account.server, "mode": account.mode} if account else None,
        "allowed_account_mode": health.allowed_account_mode,
    }


def to_order_response(result: OrderResult) -> dict[str, object]:
    response: dict[str, object] = {"ok": result.ok}
    for field in ("mode", "error", "retcode", "comment", "order", "deal", "outcome", "code"):
        value = getattr(result, field)
        if value is not None:
            response[field] = value
    return response
