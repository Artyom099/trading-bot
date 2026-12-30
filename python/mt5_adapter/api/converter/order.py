from __future__ import annotations

from math import isfinite
from typing import Any

from mt5_adapter.model.order import DEFAULT_MAGIC, Order


def _finite_number(value: Any, field: str) -> float:
    message = f"{field} must be a finite number"
    if isinstance(value, bool):
        raise TypeError(message)
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as err:
        raise ValueError(message) from err
    if not isfinite(number):
        raise ValueError(message)
    return number


def parse_order(body: dict[str, Any]) -> Order:
    side = body["side"]
    symbol = body["symbol"]
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy/sell")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")

    volume = _finite_number(body["volume"], "volume")
    if volume <= 0:
        raise ValueError("volume must be > 0")

    sl = _finite_number(0 if body.get("sl") is None else body["sl"], "sl")
    tp = _finite_number(0 if body.get("tp") is None else body["tp"], "tp")

    comment = str(body.get("comment") or "")
    magic = body.get("magic", DEFAULT_MAGIC)
    if type(magic) is not int or not 1 <= magic <= 2**63 - 1:
        raise ValueError("magic must be an integer between 1 and 9223372036854775807")

    return Order(side=side, symbol=symbol, volume=volume, sl=sl, tp=tp, comment=comment, magic=magic)
