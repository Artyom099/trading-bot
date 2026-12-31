from math import isfinite

from mt5_adapter.client.mt5.model import AccountIdentityState, PositionState
from mt5_adapter.model.enums import Side


def to_account_identity(raw: object) -> AccountIdentityState:
    return {"login": _integer(raw, "login", positive=True), "server": _text(raw, "server")}


def to_positions(raw: object) -> list[PositionState]:
    if not isinstance(raw, (tuple, list)):
        raise TypeError("positions_get did not return a position list")
    return [_position(value) for value in raw]


def _position(raw: object) -> PositionState:
    kind = _integer(raw, "type")
    sides: dict[int, Side] = {0: "buy", 1: "sell"}
    side = sides.get(kind)
    if side is None:
        raise ValueError(f"unknown position type: {kind}")
    return {
        "ticket": _integer(raw, "ticket", positive=True),
        "position_id": _integer(raw, "identifier", positive=True),
        "magic": _integer(raw, "magic"),
        "symbol": _text(raw, "symbol"),
        "side": side,
        "price_open": _number(raw, "price_open"),
        "sl": _number(raw, "sl"),
        "tp": _number(raw, "tp"),
        "time_msc": _integer(raw, "time_msc"),
    }


def _integer(raw: object, field: str, *, positive: bool = False) -> int:
    value: object = getattr(raw, field)
    if type(value) is not int or not -(2**63) <= value <= 2**63 - 1 or (positive and value <= 0):
        raise ValueError(f"{field} must be {'positive ' if positive else ''}int64")
    return value


def _text(raw: object, field: str) -> str:
    value: object = getattr(raw, field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _number(raw: object, field: str) -> float:
    value: object = getattr(raw, field)
    if (type(value) is int and isfinite(value)) or (type(value) is float and isfinite(value)):
        return value
    raise ValueError(f"{field} must be a finite number")
