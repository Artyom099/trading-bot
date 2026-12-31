from __future__ import annotations

from typing import NotRequired, Protocol, TypedDict

from mt5_adapter.model.enums import ErrorCode, ExecutionMode, OrderOutcome


class OrderResult(TypedDict):
    ok: bool
    mode: ExecutionMode
    outcome: OrderOutcome
    code: NotRequired[ErrorCode]
    error: NotRequired[str]
    retcode: NotRequired[int]
    comment: NotRequired[str]
    order: NotRequired[int]
    deal: NotRequired[int]


class _SymbolName(Protocol):
    @property
    def name(self) -> str: ...


class _SymbolInfo(Protocol):
    @property
    def trade_exemode(self) -> int: ...

    @property
    def filling_mode(self) -> int: ...


class _AccountInfo(Protocol):
    @property
    def margin_mode(self) -> int: ...

    @property
    def login(self) -> int: ...

    @property
    def server(self) -> str: ...

    @property
    def trade_mode(self) -> int: ...


class _Tick(Protocol):
    @property
    def ask(self) -> float: ...

    @property
    def bid(self) -> float: ...


class _OrderResult(Protocol):
    @property
    def retcode(self) -> int: ...

    @property
    def comment(self) -> str: ...

    @property
    def order(self) -> int: ...

    @property
    def deal(self) -> int: ...


class _OrderStops(TypedDict, total=False):
    sl: float
    tp: float


class MT5OrderRequest(_OrderStops):
    action: int
    symbol: str
    volume: float
    type: int
    price: float
    deviation: int
    magic: int
    comment: str
    type_time: int
    type_filling: int


class MT5API(Protocol):
    """Часть Python API MetaTrader5, которую использует адаптер."""

    ACCOUNT_TRADE_MODE_DEMO: int
    ACCOUNT_TRADE_MODE_REAL: int
    ORDER_TYPE_BUY: int
    ORDER_TYPE_SELL: int
    ORDER_FILLING_FOK: int
    ORDER_FILLING_IOC: int
    ORDER_FILLING_RETURN: int
    ORDER_TIME_GTC: int
    TRADE_ACTION_DEAL: int
    TRADE_RETCODE_DONE: int

    def initialize(self) -> bool: ...

    def shutdown(self) -> None: ...

    def account_info(self) -> _AccountInfo | None: ...

    def symbols_get(self) -> tuple[_SymbolName, ...] | None: ...

    def symbol_select(self, symbol: str, enable: bool, /) -> bool: ...

    def symbol_info(self, symbol: str, /) -> _SymbolInfo | None: ...

    def symbol_info_tick(self, symbol: str, /) -> _Tick | None: ...

    def order_send(self, request: MT5OrderRequest, /) -> _OrderResult | None: ...

    def last_error(self) -> tuple[int, str]: ...
