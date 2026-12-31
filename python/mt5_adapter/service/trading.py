from mt5_adapter.client.mt5.terminal import Terminal
from mt5_adapter.model.enums import ExecutionMode
from mt5_adapter.model.order import Order
from mt5_adapter.model.trading import Account, Health, OrderResult


class TradingService:
    def __init__(self, terminal: Terminal) -> None:
        self._terminal = terminal

    @property
    def mode(self) -> ExecutionMode:
        return "live" if self._terminal.live else "dry-run"

    def health(self) -> Health:
        account = self._terminal.account()
        return Health(
            live=self._terminal.live,
            account=Account(**account) if account is not None else None,
            allowed_account_mode=self._terminal.allowed_account_mode,
        )

    def open_order(self, order: Order) -> OrderResult:
        result = self._terminal.send_order(
            order.side, order.symbol, order.volume, order.sl, order.tp, order.comment, magic=order.magic,
        )
        return OrderResult(
            ok=result["ok"], 
            mode=result["mode"],
            error=result.get("error"),
            retcode=result.get("retcode"), 
            comment=result.get("comment"),
            order=result.get("order"), 
            deal=result.get("deal"),
            outcome=result["outcome"],
            code=result.get("code"),
        )
