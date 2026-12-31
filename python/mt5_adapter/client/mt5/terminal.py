from __future__ import annotations

import logging
import threading
from importlib import import_module
from typing import Literal, NotRequired, TypedDict, cast

from mt5_adapter.client.mt5.converter import classify_open_result, order_failure
from mt5_adapter.client.mt5.model import (
    MT5API,
    AccountIdentityState,
    MT5OrderRequest,
    OrderResult,
    PositionsState,
)
from mt5_adapter.client.mt5.positions import to_account_identity, to_positions
from mt5_adapter.model.enums import MarginMode
from mt5_adapter.model.errors import AccountModeNotAllowedError, MT5UnavailableError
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
# Значения ENUM_ACCOUNT_MARGIN_MODE: RETAIL_NETTING, EXCHANGE, RETAIL_HEDGING.
MARGIN_MODES: dict[int, MarginMode] = {0: "netting", 1: "exchange", 2: "hedging"}


class AccountState(TypedDict):
    login: int
    server: str
    mode: AccountMode
    margin_mode: NotRequired[MarginMode]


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

    def account(self, *, include_margin: bool = False) -> AccountState | None:
        """Текущий счёт терминала. Читается каждый раз: в терминале можно переключить счёт."""
        with self._send_lock:
            if not self.live or self._mt5 is None:
                return None

            info = self._mt5.account_info()
            if info is None:
                return None

            account: AccountState = {
                "login": info.login,
                "server": info.server,
                "mode": account_mode(self._mt5, info.trade_mode),
            }
            if include_margin:
                try:
                    raw_mode: object = getattr(info, "margin_mode", None)
                except Exception:
                    log.exception("cannot read MT5 margin_mode")
                    return account
                margin = MARGIN_MODES.get(raw_mode) if type(raw_mode) is int else None
                if margin is None:
                    log.warning("MT5 margin_mode is unavailable or unknown: %r", raw_mode)
                else:
                    account["margin_mode"] = margin
            return account

    def positions(self) -> PositionsState:
        with self._send_lock:
            if not self.live or self._mt5 is None:
                raise MT5UnavailableError("positions are unavailable in dry-run")
            try:
                before = self._read_trading_account(self._mt5)
                positions = to_positions(self._mt5.positions_get())
                after = self._read_trading_account(self._mt5)
                if before != after:
                    raise ValueError("MT5 account changed while reading positions")
                return {"account": before, "positions": positions}
            except AccountModeNotAllowedError:
                raise
            except Exception as err:
                log.exception("cannot read MT5 positions")
                raise MT5UnavailableError(f"cannot read positions: {err}") from err

    def _read_trading_account(self, mt5: MT5API) -> AccountIdentityState:
        info = mt5.account_info()
        if info is None:
            raise ValueError("MT5 account is unavailable")
        identity = to_account_identity(info)
        raw_mode: object = info.trade_mode
        if type(raw_mode) is not int or raw_mode not in (0, 1, 2):
            raise ValueError("MT5 account trade_mode is unknown")
        mode = account_mode(mt5, raw_mode)
        if mode != self.allowed_account_mode:
            raise AccountModeNotAllowedError(f"account mode {mode} is not allowed: {self.allowed_account_mode}")
        return identity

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
            return {"ok": True, "mode": "dry-run", "outcome": "dry_run"}

        with self._send_lock:
            try:
                prepared = self._prepare_order(mt5, side, symbol, volume, sl, tp, comment, magic)
            except Exception as err:
                log.exception("order preparation failed before order_send")
                return order_failure("internal_error", f"order preparation failed: {err}")
            if "action" not in prepared:
                return prepared
            return self._execute_order(mt5, prepared, magic)

    def _prepare_order(
        self, mt5: MT5API, side: str, symbol: str, volume: float, sl: float, tp: float, comment: str, magic: int
    ) -> MT5OrderRequest | OrderResult:
        try:
            account = self.account()
        except Exception as err:
            log.exception("cannot read MT5 account")
            return order_failure("mt5_unavailable", f"cannot read MT5 account: {err}")
        if account is None:
            return order_failure("mt5_unavailable", "cannot verify MT5 account, order rejected")

        if account["mode"] != self.allowed_account_mode:
            return order_failure(
                "account_mode_not_allowed",
                f"account mode {account['mode']} (login {account['login']}) is not allowed: "
                f"MT5_ALLOWED_ACCOUNT_MODE={self.allowed_account_mode}",
            )

        try:
            selected = mt5.symbol_select(symbol, True)
        except Exception as err:
            log.exception("cannot select MT5 symbol %s", symbol)
            return order_failure("mt5_unavailable", f"cannot select symbol {symbol}: {err}")
        if not selected:
            return order_failure("unknown_symbol", f"unknown symbol {symbol}")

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

        try:
            tick = mt5.symbol_info_tick(symbol)
        except Exception as err:
            log.exception("cannot read MT5 tick for %s", symbol)
            return order_failure("mt5_unavailable", f"cannot read tick for {symbol}: {err}")
        if tick is None:
            return order_failure("mt5_unavailable", f"no tick for {symbol}")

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
        return request

    @staticmethod
    def _execute_order(mt5: MT5API, request: MT5OrderRequest, magic: int) -> OrderResult:
        try:
            raw = mt5.order_send(request)
            result = classify_open_result(raw, ioc=request["type_filling"] == mt5.ORDER_FILLING_IOC)
            if raw is None:
                result["error"] = f"order_send returned None: {mt5.last_error()}"
        except Exception as err:
            log.exception("order_send execution result is unknown")
            result = order_failure("execution_unknown", f"order_send result is unknown: {err}")
        if result["outcome"] == "unknown":
            log.warning("order execution unknown symbol=%s magic=%s reason=%s", request["symbol"], magic, result.get("error"))
        return result
