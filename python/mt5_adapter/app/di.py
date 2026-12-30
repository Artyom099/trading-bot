from mt5_adapter.api.v1.handler import new_handler
from mt5_adapter.client.mt5.terminal import Terminal
from mt5_adapter.config.env import Config
from mt5_adapter.service.trading import TradingService


class Dependencies:
    def __init__(self, config: Config) -> None:
        self.terminal = Terminal(config.allowed_account_mode)
        self.service = TradingService(self.terminal)
        self.handler = new_handler(self.service)
