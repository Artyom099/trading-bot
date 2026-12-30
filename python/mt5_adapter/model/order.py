from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    side: str
    symbol: str
    volume: float
    sl: float
    tp: float
    comment: str = ""


