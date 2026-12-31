import unittest

from mt5_adapter.api.converter.trading import to_health_response, to_order_response
from mt5_adapter.model.trading import Health, OrderResult


class TradingResponseTest(unittest.TestCase):
    def test_diagnostics_keep_zero_and_empty_values(self) -> None:
        result = OrderResult(ok=False, mode="live", outcome="unknown", retcode=0, comment="", order=0, deal=0)
        self.assertEqual(to_order_response(result), {
            "ok": False, "mode": "live", "outcome": "unknown", "retcode": 0, "comment": "", "order": 0, "deal": 0,
        })
        self.assertEqual(to_order_response(OrderResult(ok=False, mode="live", outcome="unknown", error="unavailable")), {
            "ok": False, "mode": "live", "outcome": "unknown", "error": "unavailable",
        })

    def test_dry_run_response_keeps_null_account(self) -> None:
        self.assertEqual(to_health_response(Health(False, None, "demo")), {
            "status": "ok", "live": False, "account": None, "allowed_account_mode": "demo",
        })
        self.assertEqual(to_order_response(OrderResult(ok=True, mode="dry-run", outcome="dry_run")), {
            "ok": True, "mode": "dry-run", "outcome": "dry_run",
        })
