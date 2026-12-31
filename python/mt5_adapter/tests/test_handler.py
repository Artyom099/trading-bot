from __future__ import annotations

import json
import logging
import threading
import unittest
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any, ClassVar, cast
from unittest import mock
from uuid import UUID

from mt5_adapter.api.v1.handler import new_handler
from mt5_adapter.client.mt5.model import MT5OrderRequest, OrderResult
from mt5_adapter.client.mt5.terminal import AccountState, Terminal
from mt5_adapter.repository.operations import StorageError
from mt5_adapter.service.trading import TradingService
from mt5_adapter.tests.test_terminal import fake_mt5


class StubTerminal:
    """Подмена Terminal: возвращает заданный результат или бросает исключение."""

    live = True
    allowed_account_mode = "demo"

    def __init__(self, result: OrderResult | None = None, error: Exception | None = None) -> None:
        self.result: OrderResult = result or {
            "ok": True,
            "mode": "live",
            "outcome": "filled",
            "retcode": 10009,
            "comment": "done",
            "order": 1,
            "deal": 2,
        }
        self.error = error

    def account(self, *, include_margin: bool = False) -> AccountState:
        if self.error:
            raise self.error
        account: AccountState = {"login": 1, "server": "Broker-Demo", "mode": "demo"}
        if include_margin:
            account["margin_mode"] = "hedging"
        return account

    def send_order(self, *_args: Any, **_kwargs: Any) -> OrderResult:
        if self.error:
            raise self.error
        return self.result


class HandlerTest(unittest.TestCase):
    def setUp(self) -> None:
        # Ожидаемые исключения пишутся в лог адаптера, в выводе тестов они не нужны.
        logging.getLogger("mt5-adapter").setLevel(logging.CRITICAL)

    def _serve(self, terminal: StubTerminal | Terminal, read_storage_id: Callable[[], UUID] | None = None) -> str:
        provider = read_storage_id if read_storage_id is not None else lambda: UUID(int=1)
        server = ThreadingHTTPServer(("127.0.0.1", 0), new_handler(TradingService(cast(Terminal, terminal), provider)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        return f"http://127.0.0.1:{server.server_address[1]}"

    def _request(self, url: str, body: dict[str, Any] | str | None = None) -> tuple[int, dict[str, Any]]:
        data = None
        if body is not None:
            data = (body if isinstance(body, str) else json.dumps(body)).encode()

        request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    ORDER: ClassVar[dict[str, str | float]] = {"side": "buy", "symbol": "GOLD", "volume": 0.01, "sl": 90.0, "tp": 110.0}

    def test_order_ok(self) -> None:
        base = self._serve(StubTerminal())
        status, body = self._request(base + "/v1/orders", self.ORDER)
        self.assertEqual((status, body["ok"]), (200, True))

    def test_order_outcomes_and_http_status_for_old_and_new_requests(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        cases = [(10009, 2, 200, "filled"), (10010, 2, 200, "partial"), (10010, 1, 502, "unknown"),
                 (10008, 2, 502, "unknown"), (10011, 2, 502, "unknown"), (10012, 2, 502, "unknown"),
                 (10025, 2, 502, "unknown"), (10036, 2, 502, "unknown"), (99999, 2, 502, "unknown")]
        codes = [10004, 10006, 10007, *range(10013, 10023), 10024, 10026, 10027,
                 10029, 10030, *range(10032, 10036), *range(10040, 10047)]
        cases.extend((code, 2, 502, "rejected") for code in codes)
        for code, filling, expected_status, outcome in cases:
            for fields in ({}, {"magic": 5001}):
                raw = SimpleNamespace(retcode=code, comment="broker reply", order=0, deal=0)
                with (self.subTest(code=code, filling=filling, fields=fields),
                      mock.patch.object(mt5, "symbol_info", return_value=SimpleNamespace(trade_exemode=2, filling_mode=filling)),
                      mock.patch.object(mt5, "order_send", return_value=raw) as send):
                    status, body = self._request(base + "/v1/orders", {**self.ORDER, **fields})
                    self.assertEqual((status, body["outcome"], body["ok"], body["mode"]),
                                     (expected_status, outcome, expected_status == 200, "live"))
                    self.assertEqual(body["retcode"], code)
                    self.assertEqual(body["comment"], "broker reply")
                    if outcome in ("unknown", "rejected"):
                        self.assertEqual(body["code"], "execution_unknown" if outcome == "unknown" else "mt5_rejected")
                        self.assertTrue(body["error"])
                    send.assert_called_once()

    def test_unknown_execution_never_retries(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for raw in (None, RuntimeError("connection lost after send"), SimpleNamespace(retcode=10016, deal=42)):
            with (self.subTest(raw=raw), mock.patch.object(mt5, "order_send") as send,
                  self.assertLogs("mt5-adapter", level="WARNING") as logs):
                if isinstance(raw, Exception):
                    send.side_effect = raw
                else:
                    send.return_value = raw
                status, body = self._request(base + "/v1/orders", self.ORDER)
                self.assertEqual((status, body["ok"], body["outcome"], body["code"]),
                                 (502, False, "unknown", "execution_unknown"))
                self.assertTrue(body["error"])
                self.assertIn("magic=20261005", "\n".join(logs.output))
                send.assert_called_once()

    def test_local_rejections_happen_before_send(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for method, value, status, code in (
            ("account_info", None, 503, "mt5_unavailable"),
            ("account_info", SimpleNamespace(login=1, server="Broker-Demo", trade_mode=2), 403, "account_mode_not_allowed"),
            ("symbol_select", False, 404, "unknown_symbol"),
            ("symbol_info_tick", None, 503, "mt5_unavailable"),
        ):
            with (self.subTest(method=method), mock.patch.object(mt5, method, return_value=value),
                  mock.patch.object(mt5, "order_send") as send):
                got_status, body = self._request(base + "/v1/orders", self.ORDER)
                self.assertEqual((got_status, body["code"], body["ok"], body["outcome"]), (status, code, False, "rejected"))
                self.assertNotIn("retcode", body)
                send.assert_not_called()
        with (mock.patch("mt5_adapter.client.mt5.terminal.order_comment", side_effect=RuntimeError("preparation failed")),
              mock.patch.object(mt5, "order_send") as send):
            status, body = self._request(base + "/v1/orders", self.ORDER)
            self.assertEqual((status, body["code"], body["outcome"]), (500, "internal_error", "rejected"))
            send.assert_not_called()

    def test_unexpected_error_during_classification_is_unknown(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        with (mock.patch("mt5_adapter.client.mt5.terminal.classify_open_result", side_effect=RuntimeError("classification failed")),
              mock.patch.object(mt5, "order_send", wraps=mt5.order_send) as send):
            status, body = self._request(base + "/v1/orders", self.ORDER)
            self.assertEqual((status, body["outcome"], body["code"]), (502, "unknown", "execution_unknown"))
            send.assert_called_once()

    def test_unexpected_dry_run_error_is_local_failure(self) -> None:
        terminal = StubTerminal(error=RuntimeError("dry-run failure"))
        terminal.live = False
        base = self._serve(terminal)
        status, body = self._request(base + "/v1/orders", self.ORDER)
        self.assertEqual((status, body["outcome"], body["code"], body["mode"]), (500, "rejected", "internal_error", "dry-run"))

    def test_bad_content_length_returns_structured_rejection(self) -> None:
        base = self._serve(StubTerminal())
        for length in ("wrong", "-1"):
            request = urllib.request.Request(base + "/v1/orders", data=b"", headers={"Content-Length": length})
            with self.subTest(length=length), self.assertRaises(urllib.error.HTTPError) as response:
                urllib.request.urlopen(request, timeout=5)
            with response.exception as error:
                self.assertEqual(error.code, 400)
                body = json.loads(error.read())
                self.assertEqual((body["outcome"], body["ok"], body["mode"], body["code"]),
                                 ("rejected", False, "live", "invalid_request"))

    def test_order_magic_reaches_mt5_and_omission_keeps_legacy_default(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for fields, expected in (
            ({}, 20261005), ({"magic": 1}, 1), ({"magic": 5001}, 5001),
            ({"magic": 2**53 + 1}, 2**53 + 1), ({"magic": 2**63 - 1}, 2**63 - 1),
        ):
            with self.subTest(fields=fields):
                before = len(mt5.sent)
                status, body = self._request(base + "/v1/orders", {**self.ORDER, **fields})
                self.assertEqual((status, body["ok"]), (200, True))
                self.assertEqual(len(mt5.sent), before + 1)
                self.assertIs(type(mt5.sent[-1]["magic"]), int)
                self.assertEqual(mt5.sent[-1]["magic"], expected)

    def test_filling_policy_for_execution_modes_and_old_or_new_requests(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        cases = (
            (0, 0, 1), (0, 1, 1), (1, 0, 1), (1, 1, 1),
            (2, 0, None), (2, 4, None), (2, 1, 0), (2, 2, 1), (2, 3, 1),
            (3, 0, None), (3, 1, 0), (3, 2, 1), (3, 3, 1), (99, 3, None), (-1, 2, None),
        )
        for execution_mode, mask, expected in cases:
            for fields in ({}, {"magic": 5001}):
                with (self.subTest(execution_mode=execution_mode, mask=mask, fields=fields),
                      mock.patch.object(mt5, "symbol_info", return_value=SimpleNamespace(
                          trade_exemode=execution_mode, filling_mode=mask,
                      ))):
                    before = len(mt5.sent)
                    status, body = self._request(base + "/v1/orders", {**self.ORDER, **fields})
                    if expected is None:
                        self.assertEqual(status, 422)
                        self.assertEqual(body["ok"], False)
                        self.assertEqual(body["mode"], "live")
                        self.assertEqual(body["outcome"], "rejected")
                        self.assertEqual(body["code"], "unsupported_filling_mode")
                        self.assertIn(f"trade_exemode={execution_mode}", body["error"])
                        self.assertIn(f"filling_mode={mask}", body["error"])
                        self.assertEqual(len(mt5.sent), before)
                    else:
                        self.assertEqual((status, body["ok"]), (200, True))
                        self.assertEqual(len(mt5.sent), before + 1)
                        self.assertEqual(mt5.sent[-1]["type_filling"], expected)
                        self.assertNotEqual(mt5.sent[-1]["type_filling"], mt5.ORDER_FILLING_RETURN)

    def test_unavailable_symbol_settings_are_not_unsupported_filling_mode(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for info in (None, SimpleNamespace(filling_mode=2), SimpleNamespace(trade_exemode=2), RuntimeError("IPC failure")):
            with (self.subTest(info=info), mock.patch.object(mt5, "symbol_info") as symbol_info):
                if isinstance(info, Exception):
                    symbol_info.side_effect = info
                else:
                    symbol_info.return_value = info
                status, body = self._request(base + "/v1/orders", self.ORDER)
                self.assertEqual(status, 503)
                self.assertEqual(body["ok"], False)
                self.assertEqual(body["outcome"], "rejected")
                self.assertEqual(body["code"], "mt5_unavailable")
                self.assertTrue(body["error"])
                self.assertEqual(mt5.sent, [])

    def test_dry_run_does_not_read_execution_settings(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        base = self._serve(terminal)
        with mock.patch.object(mt5, "symbol_info", side_effect=RuntimeError("must not read")) as symbol_info:
            for fields in ({}, {"magic": 5001}):
                status, body = self._request(base + "/v1/orders", {**self.ORDER, **fields})
                self.assertEqual((status, body["ok"], body["mode"]), (200, True, "dry-run"))
            symbol_info.assert_not_called()
        self.assertEqual(mt5.sent, [])

    def test_invalid_magic_is_rejected_before_terminal_in_live_and_dry_run(self) -> None:
        mt5 = fake_mt5()
        for live in (True, False):
            terminal = Terminal()
            terminal._mt5 = mt5
            terminal.live = live
            base = self._serve(terminal)
            with mock.patch.object(terminal, "send_order", wraps=terminal.send_order) as send_order:
                for magic in (None, True, False, "5001", "", 1.0, 1.5, float("nan"), float("inf"),
                              0, -1, 2**63, 10**400, [], {}):
                    with self.subTest(live=live, magic=magic):
                        status, body = self._request(base + "/v1/orders", {**self.ORDER, "magic": magic})
                        self.assertEqual(status, 400)
                        self.assertEqual(body["code"], "invalid_request")
                        self.assertIn("magic", body["error"])
                # Экспоненциальная запись разбирается JSON-декодером как float.
                status, body = self._request(
                    base + "/v1/orders", '{"side":"buy","symbol":"GOLD","volume":0.01,"magic":1e3}'
                )
                self.assertEqual(status, 400)
                self.assertEqual(body["code"], "invalid_request")
                send_order.assert_not_called()
            self.assertEqual(mt5.sent, [])

    def test_order_rejected_by_terminal(self) -> None:
        base = self._serve(StubTerminal(result={"ok": False, "mode": "live", "outcome": "rejected", "code": "mt5_rejected", "error": "rejected", "retcode": 10016, "comment": "rejected"}))
        status, body = self._request(base + "/v1/orders", self.ORDER)
        self.assertEqual(status, 502)
        self.assertEqual(body["error"], "rejected")

    def test_order_exception_becomes_502(self) -> None:
        base = self._serve(StubTerminal(error=AttributeError("no attribute SYMBOL_FILLING_IOC")))
        status, body = self._request(base + "/v1/orders", self.ORDER)
        self.assertEqual(status, 502)
        self.assertFalse(body["ok"])
        self.assertIn("SYMBOL_FILLING_IOC", body["error"])

    def test_health_exception_becomes_500(self) -> None:
        base = self._serve(StubTerminal(error=RuntimeError("terminal gone")))
        status, body = self._request(base + "/health")
        self.assertEqual(status, 500)
        self.assertIn("terminal gone", body["error"])

    def test_health_maps_margin_modes_and_preserves_account_fields(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for raw_mode, expected in ((0, "netting"), (1, "exchange"), (2, "hedging")):
            for trade_mode, account_mode in ((0, "demo"), (1, "contest"), (2, "real")):
                info = SimpleNamespace(login=9223372036854775807, server="Broker-Demo", trade_mode=trade_mode, margin_mode=raw_mode)
                with (self.subTest(margin=raw_mode, trade_mode=trade_mode),
                      mock.patch.object(mt5, "account_info", return_value=info)):
                    status, body = self._request(base + "/health")
                    self.assertEqual(status, 200)
                    self.assertEqual(body, {
                        "status": "ok", "live": True, "storage_id": str(UUID(int=1)),
                        "allowed_account_mode": "demo",
                        "account": {"login": 9223372036854775807, "server": "Broker-Demo",
                                    "mode": account_mode, "margin_mode": expected},
                    })
        self.assertEqual(mt5.sent, [])

    def test_health_dry_run_and_unavailable_account_keep_storage_identity(self) -> None:
        mt5 = fake_mt5(account_exists=False)
        terminal = Terminal()
        terminal._mt5 = mt5
        base = self._serve(terminal)
        for live in (False, True):
            terminal.live = live
            with self.subTest(live=live):
                status, body = self._request(base + "/health")
                self.assertEqual((status, body["live"], body["account"], body["storage_id"]),
                                 (200, live, None, str(UUID(int=1))))

    def test_health_unknown_or_missing_margin_does_not_block_opening(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for fields in ({}, {"margin_mode": 99}, {"margin_mode": None}, {"margin_mode": True}, {"margin_mode": "2"}):
            info = SimpleNamespace(login=123, server="Broker-Demo", trade_mode=0, **fields)
            with (self.subTest(fields=fields), mock.patch.object(mt5, "account_info", return_value=info)):
                status, body = self._request(base + "/health")
                self.assertEqual((status, body["account"], body["storage_id"]), (200, None, str(UUID(int=1))))
                status, body = self._request(base + "/v1/orders", self.ORDER)
                self.assertEqual((status, body["outcome"]), (200, "filled"))
        self.assertEqual(len(mt5.sent), 5)

    def test_health_reads_storage_identity_on_each_request_and_propagates_errors(self) -> None:
        provider = mock.Mock(side_effect=[UUID(int=1), UUID(int=2), StorageError("metadata unavailable")])
        terminal = StubTerminal()
        base = self._serve(terminal, provider)
        for number in (1, 2):
            status, body = self._request(base + "/health")
            self.assertEqual((status, body["storage_id"]), (200, str(UUID(int=number))))
        with mock.patch.object(terminal, "account", wraps=terminal.account) as read_account:
            status, body = self._request(base + "/health")
            self.assertEqual((status, body["code"]), (500, "internal_error"))
            self.assertNotIn("storage_id", body)
            self.assertIn("metadata unavailable", body["error"])
            read_account.assert_not_called()
        self.assertEqual(provider.call_count, 3)

    def test_health_waits_for_order_send(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)

        order_sending = threading.Event()
        release_order = threading.Event()
        health_started = threading.Event()
        read_account = terminal.account

        def hold_order(_request: MT5OrderRequest) -> SimpleNamespace:
            order_sending.set()
            if not release_order.wait(timeout=5):
                raise TimeoutError("test did not release order_send")
            return SimpleNamespace(retcode=10009, comment="done", order=1, deal=2)

        def account(*, include_margin: bool = False) -> AccountState | None:
            if order_sending.is_set():
                health_started.set()
            return read_account(include_margin=include_margin)

        with (
            mock.patch.object(mt5, "order_send", hold_order),
            mock.patch.object(mt5, "account_info", wraps=mt5.account_info) as account_info,
            mock.patch.object(terminal, "account", account),
            ThreadPoolExecutor(max_workers=2) as executor,
        ):
            order = executor.submit(self._request, base + "/v1/orders", self.ORDER)
            try:
                self.assertTrue(order_sending.wait(timeout=2))
                health = executor.submit(self._request, base + "/health")
                self.assertTrue(health_started.wait(timeout=2))
                with self.assertRaises(TimeoutError):
                    health.result(timeout=0.1)
                account_info.assert_called_once_with()
            finally:
                release_order.set()

            self.assertEqual(order.result(timeout=5)[0], 200)
            status, body = health.result(timeout=5)
            self.assertEqual(status, 200)
            self.assertEqual(body["account"], {"login": 12345, "server": "Broker-Demo", "mode": "demo", "margin_mode": "hedging"})
            self.assertEqual(account_info.call_count, 2)

    def test_invalid_body(self) -> None:
        base = self._serve(StubTerminal())
        status, _ = self._request(base + "/v1/orders", {"side": "hold"})
        self.assertEqual(status, 400)

    def test_invalid_order_fields_do_not_reach_terminal(self) -> None:
        terminal = StubTerminal()
        base = self._serve(terminal)
        invalid_fields: dict[str, tuple[Any, ...]] = {
            "symbol": (123, None, True, "", " \t\n", [], {}),
            "volume": (None, 0, -0.01),
        }
        invalid_numbers = (
            float("nan"), float("inf"), -float("inf"), "NaN", "Infinity", "-Infinity",
            "1e400", True, False, "", "bad", [], {}, 10**400,
        )
        for field in ("volume", "sl", "tp"):
            invalid_fields[field] = invalid_fields.get(field, ()) + invalid_numbers

        with mock.patch.object(terminal, "send_order", wraps=terminal.send_order) as send_order:
            for field, values in invalid_fields.items():
                for value in values:
                    with self.subTest(field=field, value=value):
                        status, body = self._request(base + "/v1/orders", {**self.ORDER, field: value})
                        self.assertEqual(status, 400)
                        self.assertIn(field, body["error"])
                        send_order.assert_not_called()

            # Число в стандартном JSON тоже может переполнить float при разборе.
            with self.subTest(volume="JSON exponent overflow"):
                status, body = self._request(
                    base + "/v1/orders", '{"side":"buy","symbol":"GOLD","volume":1e400}'
                )
                self.assertEqual(status, 400)
                self.assertIn("volume", body["error"])
                send_order.assert_not_called()

    def test_unknown_path(self) -> None:
        base = self._serve(StubTerminal())
        status, _ = self._request(base + "/nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
