from mt5_adapter.api.model import PositionsResponse
from mt5_adapter.model.position import PositionsSnapshot


def to_positions_response(snapshot: PositionsSnapshot) -> PositionsResponse:
    return {
        "account": {"server": snapshot.account.server, "login": snapshot.account.login},
        "positions": [{
            "ticket": position.ticket,
            "position_id": position.position_id,
            "magic": position.magic,
            "symbol": position.symbol,
            "side": position.side,
            "price_open": position.price_open,
            "sl": position.sl,
            "tp": position.tp,
            "time_msc": position.time_msc,
        } for position in snapshot.positions],
    }
