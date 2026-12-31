from mt5_adapter.api.converter.operation import to_recovery_result
from mt5_adapter.api.v1.handler import new_handler
from mt5_adapter.client.mt5.terminal import Terminal
from mt5_adapter.config.env import Config
from mt5_adapter.service.operation_recovery import OperationRecoveryService
from mt5_adapter.service.operation_registration import OperationRegistrationService
from mt5_adapter.service.storage import open_operation_storage
from mt5_adapter.service.trading import TradingService


class Dependencies:
    def __init__(self, config: Config) -> None:
        self.operation_repository = open_operation_storage(config.sqlite_path)
        try:
            self.operation_recovery = OperationRecoveryService(self.operation_repository, to_recovery_result)
            self.operation_recovery.recover()
            self.operation_registration = OperationRegistrationService(self.operation_repository)
            self.terminal = Terminal(config.allowed_account_mode)
            self.service = TradingService(self.terminal, self.operation_repository.get_storage_id)
            self.handler = new_handler(self.service)
        except BaseException:
            self.operation_repository.close()
            raise

    def close(self) -> None:
        try:
            self.terminal.shutdown()
        finally:
            self.operation_repository.close()
