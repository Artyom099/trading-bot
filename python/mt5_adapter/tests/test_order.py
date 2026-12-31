from __future__ import annotations

import unittest

from mt5_adapter.api.converter.order import parse_order
from mt5_adapter.model.order import Order


class ParseOrderTest(unittest.TestCase):
    def test_valid_sell(self) -> None:
        got = parse_order(
            {
                "side": "sell",
                "symbol": "XAUUSD",
                "volume": 0.01,
                "sl": 4175.89,
                "tp": 4163.38,
            }
        )
        self.assertEqual(
            got,
            Order(side="sell", symbol="XAUUSD", volume=0.01, sl=4175.89, tp=4163.38),
        )
        self.assertEqual(got.magic, 20261005)

    def test_magic_accepts_positive_int64_without_precision_loss(self) -> None:
        body = {"side": "buy", "symbol": "XAUUSD", "volume": 0.01}
        for magic in (1, 5001, 2**53 + 1, 2**63 - 1):
            with self.subTest(magic=magic):
                got = parse_order({**body, "magic": magic})
                self.assertIs(type(got.magic), int)
                self.assertEqual(got.magic, magic)

    def test_magic_rejects_wrong_types_and_values_outside_positive_int64(self) -> None:
        body = {"side": "buy", "symbol": "XAUUSD", "volume": 0.01}
        for magic in (None, True, False, "5001", "", 1.0, 1.5, float("nan"), float("inf"),
                      0, -1, 2**63, 10**400, [], {}):
            with self.subTest(magic=magic), self.assertRaisesRegex(ValueError, "magic"):
                parse_order({**body, "magic": magic})

    def test_optional_sl_tp_default_zero(self) -> None:
        got = parse_order({"side": "buy", "symbol": "EURUSD", "volume": 0.1})
        self.assertEqual(got.sl, 0.0)
        self.assertEqual(got.tp, 0.0)

    def test_null_sl_tp_default_zero(self) -> None:
        got = parse_order(
            {"side": "buy", "symbol": "EURUSD", "volume": 0.1, "sl": None, "tp": None}
        )
        self.assertEqual(got.sl, 0.0)
        self.assertEqual(got.tp, 0.0)

    def test_comment_is_optional(self) -> None:
        body = {"side": "buy", "symbol": "XAUUSD", "volume": 0.01}
        self.assertEqual(parse_order(body).comment, "")
        self.assertEqual(parse_order({**body, "comment": "tp2"}).comment, "tp2")

    def test_invalid_side(self) -> None:
        with self.assertRaises(ValueError):
            parse_order({"side": "long", "symbol": "XAUUSD", "volume": 0.01})

    def test_non_positive_volume(self) -> None:
        for volume in (0, -0.01):
            with self.subTest(volume=volume), self.assertRaises(ValueError):
                parse_order({"side": "buy", "symbol": "XAUUSD", "volume": volume})

    def test_invalid_symbol(self) -> None:
        for symbol in (123, None, True, "", " \t\n", [], {}):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError, "symbol"):
                parse_order({"side": "buy", "symbol": symbol, "volume": 0.01})

    def test_invalid_numbers(self) -> None:
        body = {"side": "buy", "symbol": "XAUUSD", "volume": 0.01}
        invalid = (
            float("nan"), float("inf"), -float("inf"), "NaN", "Infinity", "-Infinity",
            "1e400", True, False, "", "bad", [], {}, 10**400,
        )
        for field in ("volume", "sl", "tp"):
            for value in invalid:
                with self.subTest(field=field, value=value), self.assertRaisesRegex((TypeError, ValueError), field):
                    parse_order({**body, field: value})

        with self.assertRaisesRegex(ValueError, "volume"):
            parse_order({**body, "volume": None})

    def test_numeric_strings_are_preserved(self) -> None:
        got = parse_order({"side": "buy", "symbol": "XAUUSD", "volume": "0.01", "sl": "90", "tp": "110"})
        self.assertEqual((got.volume, got.sl, got.tp), (0.01, 90.0, 110.0))

    def test_finite_sl_tp_are_not_checked_against_market(self) -> None:
        got = parse_order({"side": "buy", "symbol": "XAUUSD", "volume": 0.01, "sl": -1, "tp": 0})
        self.assertEqual((got.sl, got.tp), (-1.0, 0.0))

    def test_missing_required(self) -> None:
        body = {"side": "buy", "symbol": "XAUUSD", "volume": 0.01}
        for key in ("side", "symbol", "volume"):
            with self.subTest(key=key):
                incomplete = dict(body)
                del incomplete[key]
                with self.assertRaises(KeyError):
                    parse_order(incomplete)


if __name__ == "__main__":
    unittest.main()
