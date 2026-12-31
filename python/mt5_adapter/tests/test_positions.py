from __future__ import annotations

import logging
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import mock

from mt5_adapter.client.mt5.model import MT5OrderRequest
from mt5_adapter.client.mt5.terminal import Terminal
from mt5_adapter.tests import test_handler as http_helpers
from mt5_adapter.tests.test_terminal import fake_mt5


def position(**changes: object) -> SimpleNamespace:
    values = {
        "ticket": 9223372036854775807, "identifier": 9223372036854775806, "magic": 5002,
        "symbol": "GOLD", "type": 0, "price_open": 2000.25, "sl": 0, "tp": 2020.5,
        "time_msc": 1798624800123, "time_update_msc": 1798624999999,
    }
    return SimpleNamespace(**(values | changes))


class PositionsTest(unittest.TestCase):
    _serve = http_helpers.HandlerTest._serve
    _request = http_helpers.HandlerTest._request

    def setUp(self) -> None:
        logging.getLogger("mt5-adapter").setLevel(logging.CRITICAL)

    def test_positions_include_account_all_fields_and_all_magic_values(self) -> None:
        mt5 = fake_mt5(positions=(position(), position(ticket=10, identifier=11, magic=0, type=1),
                                  position(ticket=20, identifier=21, magic=20261005)))
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        with mock.patch.object(mt5, "positions_get", wraps=mt5.positions_get) as read:
            status, body = self._request(self._serve(terminal) + "/v1/positions")
            read.assert_called_once_with()
        self.assertEqual(status, 200)
        self.assertEqual(body["account"], {"login": 12345, "server": "Broker-Demo"})
        self.assertEqual(len(body["positions"]), 3)
        self.assertEqual(body["positions"][0], {
            "ticket": 9223372036854775807, "position_id": 9223372036854775806,
            "magic": 5002, "symbol": "GOLD", "side": "buy", "price_open": 2000.25,
            "sl": 0, "tp": 2020.5, "time_msc": 1798624800123,
        })
        self.assertEqual(body["positions"][1]["side"], "sell")
        self.assertEqual([row["magic"] for row in body["positions"]], [5002, 0, 20261005])
        self.assertEqual(mt5.sent, [])

    def test_empty_list_is_success_but_missing_data_is_not_empty(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        status, body = self._request(base + "/v1/positions")
        self.assertEqual((status, body["positions"]), (200, []))
        for result in (None, {}, "", False, RuntimeError("SDK failed")):
            with self.subTest(result=result), mock.patch.object(mt5, "positions_get") as read:
                if isinstance(result, Exception):
                    read.side_effect = result
                else:
                    read.return_value = result
                status, body = self._request(base + "/v1/positions")
                self.assertEqual((status, body["code"]), (503, "mt5_unavailable"))
                self.assertNotIn("positions", body)

    def test_dry_run_and_account_validation_do_not_query_positions(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        base = self._serve(terminal)
        with mock.patch.object(mt5, "positions_get", wraps=mt5.positions_get) as read:
            status, body = self._request(base + "/v1/positions")
            self.assertEqual((status, body["code"]), (503, "mt5_unavailable"))
            terminal.live = True
            for info, expected in (
                (None, 503),
                (SimpleNamespace(login=0, server="Broker-Demo", trade_mode=0), 503),
                (SimpleNamespace(login=1, server=" ", trade_mode=0), 503),
                (SimpleNamespace(login=1, server="Broker-Demo", trade_mode=2), 403),
                (SimpleNamespace(login=1, server="Broker-Demo", trade_mode=1), 403),
                (SimpleNamespace(login=1, server="Broker-Demo", trade_mode=False), 503),
                (SimpleNamespace(login=1, server="Broker-Demo", trade_mode=99), 503),
            ):
                with self.subTest(info=info), mock.patch.object(mt5, "account_info", return_value=info):
                    status, body = self._request(base + "/v1/positions")
                    self.assertEqual(status, expected)
                    self.assertEqual(body["code"], "account_mode_not_allowed" if expected == 403 else "mt5_unavailable")
            read.assert_not_called()

    def test_missing_fields_and_invalid_values_cannot_form_snapshot(self) -> None:
        mt5 = fake_mt5()
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        cases = []
        for field in ("ticket", "identifier", "magic", "symbol", "type", "price_open", "sl", "tp", "time_msc"):
            raw = position()
            delattr(raw, field)
            cases.extend([raw, position(**{field: None})])
        for field, value in (("ticket", True), ("ticket", 0), ("identifier", "11"),
                             ("magic", 2**63), ("time_msc", 1.5), ("symbol", ""),
                             ("type", 2), ("type", False), ("type", "0"),
                             ("price_open", float("inf")), ("sl", float("nan")),
                             ("price_open", 10**400),
                             ("tp", "2020"), ("tp", True)):
            cases.append(position(**{field: value}))
        for raw in cases:
            with self.subTest(raw=raw), mock.patch.object(mt5, "positions_get", return_value=(position(), raw)):
                status, body = self._request(base + "/v1/positions")
                self.assertEqual((status, body["code"]), (503, "mt5_unavailable"))
                self.assertNotIn("positions", body)
        self.assertEqual(mt5.sent, [])

    def test_account_change_during_read_is_not_a_valid_snapshot(self) -> None:
        mt5 = fake_mt5(positions=(position(),))
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        for field in ("login", "server"):
            before = {"login": 1, "server": "Broker-Demo", "trade_mode": 0}
            after = {**before, field: 2 if field == "login" else "Other-Server"}
            with (self.subTest(field=field), mock.patch.object(mt5, "account_info", side_effect=[
                SimpleNamespace(**before), SimpleNamespace(**after),
            ])):
                status, body = self._request(base + "/v1/positions")
                self.assertEqual((status, body["code"]), (503, "mt5_unavailable"))
                self.assertNotIn("positions", body)

    def test_positions_wait_for_order_execution_lock(self) -> None:
        mt5 = fake_mt5(positions=(position(),))
        terminal = Terminal()
        terminal._mt5 = mt5
        terminal.live = True
        base = self._serve(terminal)
        order_started, positions_started, release = threading.Event(), threading.Event(), threading.Event()
        original_positions = terminal.positions

        def hold_order(_request: MT5OrderRequest) -> SimpleNamespace:
            order_started.set()
            if not release.wait(5):
                raise TimeoutError("test did not release order")
            return SimpleNamespace(retcode=10009)

        def read_positions():
            positions_started.set()
            return original_positions()

        with (mock.patch.object(mt5, "order_send", hold_order), mock.patch.object(terminal, "positions", read_positions),
              mock.patch.object(mt5, "positions_get", wraps=mt5.positions_get) as read, ThreadPoolExecutor(2) as pool):
            order = pool.submit(self._request, base + "/v1/orders", http_helpers.HandlerTest.ORDER)
            try:
                self.assertTrue(order_started.wait(2))
                positions = pool.submit(self._request, base + "/v1/positions")
                self.assertTrue(positions_started.wait(2))
                with self.assertRaises(TimeoutError):
                    positions.result(0.1)
                read.assert_not_called()
            finally:
                release.set()
            self.assertEqual(order.result(5)[0], 200)
            self.assertEqual(positions.result(5)[0], 200)
            read.assert_called_once_with()
