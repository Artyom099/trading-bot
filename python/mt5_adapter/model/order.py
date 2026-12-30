from dataclasses import dataclass

DEFAULT_MAGIC = 20261005


@dataclass(frozen=True)
class Order:
    side: str
    symbol: str
    volume: float
    sl: float
    tp: float
    comment: str = ""
    magic: int = DEFAULT_MAGIC


