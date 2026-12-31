from dataclasses import dataclass

from mt5_adapter.model.enums import Side
from mt5_adapter.model.trading import AccountIdentity


@dataclass(frozen=True)
class Position:
    ticket: int
    position_id: int
    magic: int
    symbol: str
    side: Side
    price_open: float
    sl: float
    tp: float
    time_msc: int


@dataclass(frozen=True)
class PositionsSnapshot:
    account: AccountIdentity
    positions: list[Position]
