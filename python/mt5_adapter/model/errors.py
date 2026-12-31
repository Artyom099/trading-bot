class MT5UnavailableError(RuntimeError):
    """Обязательные данные MT5 недоступны или не подтверждены."""


class AccountModeNotAllowedError(RuntimeError):
    """Режим счёта не проходит установленную проверку доступа к торговле."""
