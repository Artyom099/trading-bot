import logging
from math import isfinite

from mt5_adapter.client.mt5.model import OrderResult
from mt5_adapter.model.enums import ErrorCode

log = logging.getLogger("mt5-adapter")

# Только согласованные подтверждённые отказы; остальные коды не доказывают неисполнение.
OPEN_REJECTION_CODES = frozenset[int]({
    10004, 10006, 10007, *range(10013, 10023), 10024, 10026, 10027,
    10029, 10030, *range(10032, 10036), *range(10040, 10047),
})


def order_failure(code: ErrorCode, error: str) -> OrderResult:
    return {
        "ok": False, 
        "mode": "live", 
        "outcome": "unknown" if code == "execution_unknown" else "rejected",
        "code": code, 
        "error": error,
    }


def classify_open_result(raw: object, *, ioc: bool) -> OrderResult:
    result = order_failure("execution_unknown", "MT5 returned no confirmed execution result")
    values: dict[str, object] = {}
    malformed = False

    for name in ("retcode", "comment", "order", "deal", "volume"):
        try:
            value: object = getattr(raw, name, None)
        except Exception:
            log.exception("cannot read MT5 result field %s", name)
            malformed = True
            continue
        if value is None:
            continue
        if name == "comment":
            valid = isinstance(value, str)
        elif name == "volume":
            valid = (type(value) is int and value >= 0) or (type(value) is float and isfinite(value) and value >= 0)
        elif name == "retcode":
            valid = type(value) is int and -(2**63) <= value <= 2**63 - 1
        else:
            valid = type(value) is int and 0 <= value <= 2**63 - 1
        if not valid:
            malformed = True
            continue
        values[name] = value

    # Сохранять доступные значения, включая retcode=0, пустой comment и нулевые ID.
    for name in ("retcode", "order", "deal"):
        value = values.get(name)
        if isinstance(value, int):
            if name == "retcode":
                result["retcode"] = value
            elif name == "order":
                result["order"] = value
            else:
                result["deal"] = value

    comment = values.get("comment")
    if isinstance(comment, str):
        result["comment"] = comment
    retcode = result.get("retcode")
    if malformed or retcode is None:
        return result

    if retcode == 10009 or (retcode == 10010 and ioc):
        result.update(ok=True, outcome="filled" if retcode == 10009 else "partial")
        del result["code"]
        del result["error"]
    elif retcode in OPEN_REJECTION_CODES:
        volume, deal = values.get("volume", 0), result.get("deal", 0)
        if (isinstance(volume, (int, float)) and volume > 0) or deal > 0:
            result["error"] = "MT5 rejection code contradicts evidence of execution"
        else:
            result.update(outcome="rejected", code="mt5_rejected", error=result.get("comment") or f"MT5 rejected order: {retcode}")
            
    return result
