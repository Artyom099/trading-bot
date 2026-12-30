from __future__ import annotations

import logging
import threading
from importlib import import_module
from typing import Literal, NotRequired, TypedDict, cast

from mt5_adapter.client.mt5.model import MT5API, MT5OrderRequest
from mt5_adapter.model.enums import ErrorCode, OrderOutcome
from mt5_adapter.model.order import DEFAULT_MAGIC

log = logging.getLogger("mt5-adapter")


# Биты маски `symbol_info().filling_mode`. В Python-пакете MetaTrader5 этих констант нет
# (они есть только в MQL5), поэтому значения заданы здесь по документации MQL5.
SYMBOL_FILLING_FOK = 1
SYMBOL_FILLING_IOC = 2

# Коды ENUM_SYMBOL_TRADE_EXECUTION из MQL5 для symbol_info().trade_exemode.
SYMBOL_TRADE_EXECUTION_REQUEST = 0
SYMBOL_TRADE_EXECUTION_INSTANT = 1
SYMBOL_TRADE_EXECUTION_MARKET = 2
SYMBOL_TRADE_EXECUTION_EXCHANGE = 3


def pick_filling_mode(mt5: MT5API, trade_exemode: int, symbol_filling_mode: int) -> int | None:
    """IOC, затем FOK по режиму исполнения и маске; None запрещает отправку."""
    if trade_exemode in (SYMBOL_TRADE_EXECUTION_REQUEST, SYMBOL_TRADE_EXECUTION_INSTANT):
        return mt5.ORDER_FILLING_IOC
    if trade_exemode not in (SYMBOL_TRADE_EXECUTION_MARKET, SYMBOL_TRADE_EXECUTION_EXCHANGE):
        return None
    if symbol_filling_mode & SYMBOL_FILLING_IOC:
        return mt5.ORDER_FILLING_IOC
    if symbol_filling_mode & SYMBOL_FILLING_FOK:
        return mt5.ORDER_FILLING_FOK
    return None


ACCOUNT_MODES = ("demo", "real")
AccountMode = Literal["demo", "real", "contest"]


class AccountState(TypedDict):
    login: int
    server: str
    mode: AccountMode


class _DryRunOrderResult(TypedDict):
    ok: Literal[True]
    mode: Literal["dry-run"]


class _OrderError(TypedDict):
    ok: Literal[False]
    error: str
    mode: NotRequired[Literal["live"]]
    outcome: NotRequired[OrderOutcome]
    code: NotRequired[ErrorCode]


class _LiveOrderResult(TypedDict):
    ok: bool
    mode: Literal["live"]
    retcode: int
    comment: str
    order: int
    deal: int


OrderResult = _DryRunOrderResult | _OrderError | _LiveOrderResult


def account_mode(mt5: MT5API, trade_mode: int) -> AccountMode:
    """Переводит `account_info().trade_mode` в demo / real / contest."""
    if trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO:
        return "demo"
    if trade_mode == mt5.ACCOUNT_TRADE_MODE_REAL:
        return "real"
    return "contest"


def order_comment(label: str) -> str:
    """Комментарий ордера в MT5: "trader" или "trader tp1". MT5 обрезает комментарий до 31 символа."""
    return f"trader {label}".strip()[:31]


class Terminal:
    """Связь с локальным MT5 через официальный Python API (Windows Named Pipe)."""

    def __init__(self, allowed_account_mode: str = "demo") -> None:
        if allowed_account_mode not in ACCOUNT_MODES:
            raise ValueError(f"allowed_account_mode must be one of {ACCOUNT_MODES}, got {allowed_account_mode!r}")

        self._mt5: MT5API | None = None
        self.live = False
        self.allowed_account_mode = allowed_account_mode
        # Отправка ордера вызывает account() под этой же блокировкой.
        self._send_lock = threading.RLock()

    def connect(self) -> None:
        try:
            mt5 = cast(MT5API, cast(object, import_module("MetaTrader5")))
        except ImportError:
            log.warning("MetaTrader5 is not installed, running in dry-run")
            return

        self._mt5 = mt5
        self.live = bool(mt5.initialize())
        if not self.live:
            log.warning("MetaTrader5.initialize() failed, running in dry-run")
            return

        self._log_symbols(mt5)

        account = self.account()
        if account is None:
            log.warning("MT5 account info is unavailable, orders will be rejected")
            return

        log.info(
            "mt5 account login=%s server=%s mode=%s (allowed: %s)",
            account["login"],
            account["server"],
            account["mode"],
            self.allowed_account_mode,
        )
        if account["mode"] != self.allowed_account_mode:
            log.warning("account mode %s is not allowed, orders will be rejected", account["mode"])

    @staticmethod
    def _log_symbols(mt5: MT5API) -> None:
        try:
            symbols = mt5.symbols_get()
        except Exception as err:  # noqa: BLE001 — сбой диагностики не должен блокировать запуск
            log.warning("MetaTrader5.symbols_get() failed: %s", err)
            return

        if symbols is None:
            log.warning("MetaTrader5.symbols_get() failed: %s", mt5.last_error())
            return

        log.info("mt5 symbol catalog count=%d", len(symbols))

    def account(self) -> AccountState | None:
        """Текущий счёт терминала. Читается каждый раз: в терминале можно переключить счёт."""
        with self._send_lock:
            if not self.live or self._mt5 is None:
                return None

            info = self._mt5.account_info()
            if info is None:
                return None

            return {
                "login": info.login,
                "server": info.server,
                "mode": account_mode(self._mt5, info.trade_mode),
            }

    def shutdown(self) -> None:
        if self.live and self._mt5 is not None:
            self._mt5.shutdown()

    def send_order(
        self, side: str, symbol: str, volume: float, sl: float, tp: float, comment: str = "", *, magic: int = DEFAULT_MAGIC
    ) -> OrderResult:
        mt5 = self._mt5
        if not self.live or mt5 is None:
            log.info(
                "dry-run %s %s volume=%s sl=%s tp=%s comment=%s magic=%s", side, symbol, volume, sl, tp, comment, magic,
            )
            return {"ok": True, "mode": "dry-run"}

        with self._send_lock:
            return self._send_live(mt5, side, symbol, volume, sl, tp, comment, magic)

    def _send_live(
        self, mt5: MT5API, side: str, symbol: str, volume: float, sl: float, tp: float, comment: str, magic: int
    ) -> _OrderError | _LiveOrderResult:
        account = self.account()
        if account is None:
            return {"ok": False, "error": "cannot verify MT5 account, order rejected"}

        if account["mode"] != self.allowed_account_mode:
            return {
                "ok": False,
                "error": (
                    f"account mode {account['mode']} (login {account['login']}) is not allowed: "
                    f"MT5_ALLOWED_ACCOUNT_MODE={self.allowed_account_mode}"
                ),
            }

        if not mt5.symbol_select(symbol, True):
            return {"ok": False, "error": f"unknown symbol {symbol}"}

        try:
            info = mt5.symbol_info(symbol)
            if info is None:
                return {
                    "ok": False,
                    "mode": "live",
                    "outcome": "rejected",
                    "code": "mt5_unavailable",
                    "error": f"no symbol info for {symbol}",
                }
            filling_mode = pick_filling_mode(mt5, info.trade_exemode, info.filling_mode)
        except Exception as err:
            log.exception("cannot read execution settings for %s", symbol)
            return {
                "ok": False,
                "mode": "live",
                "outcome": "rejected",
                "code": "mt5_unavailable",
                "error": f"cannot read execution settings for {symbol}: {err}",
            }
        if filling_mode is None:
            return {
                "ok": False,
                "mode": "live",
                "outcome": "rejected",
                "code": "unsupported_filling_mode",
                "error": (
                    f"no permitted IOC/FOK for {symbol}: "
                    f"trade_exemode={info.trade_exemode}, filling_mode={info.filling_mode}"
                ),
            }

        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            return {"ok": False, "error": f"no tick for {symbol}"}

        order_type = mt5.ORDER_TYPE_BUY if side == "buy" else mt5.ORDER_TYPE_SELL
        price = tick.ask if side == "buy" else tick.bid
        request: MT5OrderRequest = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": volume,
            "type": order_type,
            "price": price,
            "deviation": 20,
            "magic": magic,
            "comment": order_comment(comment),
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": filling_mode,
        }
        if sl:
            request["sl"] = sl
        if tp:
            request["tp"] = tp

        result = mt5.order_send(request)
        if result is None:
            return {"ok": False, "error": str(mt5.last_error())}

        ok = result.retcode == mt5.TRADE_RETCODE_DONE
        return {
            "ok": ok,
            "mode": "live",
            "retcode": result.retcode,
            "comment": result.comment,
            "order": result.order,
            "deal": result.deal,
        }
