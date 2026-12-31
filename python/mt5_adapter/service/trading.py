from collections.abc import Callable
from uuid import UUID

from mt5_adapter.client.mt5.terminal import Terminal
from mt5_adapter.model.enums import ExecutionMode
from mt5_adapter.model.order import Order
from mt5_adapter.model.position import Position, PositionsSnapshot
from mt5_adapter.model.trading import Account, AccountIdentity, Health, OrderResult


class TradingService:
    def __init__(self, terminal: Terminal, read_storage_id: Callable[[], UUID]) -> None:
        self._terminal = terminal
        self._read_storage_id = read_storage_id

    @property
    def mode(self) -> ExecutionMode:
        return "live" if self._terminal.live else "dry-run"

    def health(self) -> Health:
        storage_id = self._read_storage_id()
        account = self._terminal.account(include_margin=True)
        margin = account.get("margin_mode") if account is not None else None
        snapshot = None
        if account is not None and margin is not None:
            snapshot = Account(login=account["login"], server=account["server"], mode=account["mode"], margin_mode=margin)
        return Health(
            live=self._terminal.live,
            account=snapshot,
            allowed_account_mode=self._terminal.allowed_account_mode,
            storage_id=storage_id,
        )

    def positions(self) -> PositionsSnapshot:
        snapshot = self._terminal.positions()
        return PositionsSnapshot(
            account=AccountIdentity(**snapshot["account"]),
            positions=[Position(**position) for position in snapshot["positions"]],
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
