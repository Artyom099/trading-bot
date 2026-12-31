import unittest
from types import SimpleNamespace

from mt5_adapter.client.mt5.converter import classify_open_result


class OrderOutcomeTest(unittest.TestCase):
    def test_all_confirmed_rejection_codes_preserve_diagnostics(self) -> None:
        codes = [10004, 10006, 10007, *range(10013, 10023), 10024, 10026, 10027,
                 10029, 10030, *range(10032, 10036), *range(10040, 10047)]
        for code in codes:
            with self.subTest(code=code):
                result = classify_open_result(SimpleNamespace(retcode=code, comment="", order=123, deal=0, volume=0.0), ioc=True)
                self.assertEqual((result["ok"], result["outcome"], result.get("code")), (False, "rejected", "mt5_rejected"))
                self.assertEqual((result.get("retcode"), result.get("comment"), result.get("order"), result.get("deal")),
                                 (code, "", 123, 0))

    def test_unconfirmed_codes_are_unknown_including_position_closed(self) -> None:
        for code in (-1, 0, 10008, 10011, 10012, 10023, 10025, 10028, 10031, 10036, 10037, 10038, 10039, 99999):
            with self.subTest(code=code):
                result = classify_open_result(SimpleNamespace(retcode=code, comment="", order=0, deal=0), ioc=True)
                self.assertEqual((result["ok"], result["outcome"], result.get("code")), (False, "unknown", "execution_unknown"))
                self.assertEqual(result.get("retcode"), code)
                self.assertEqual(result.get("comment"), "")

    def test_filled_partial_and_fok_partial(self) -> None:
        for code, ioc, outcome, ok in ((10009, True, "filled", True), (10009, False, "filled", True),
                                       (10010, True, "partial", True), (10010, False, "unknown", False)):
            with self.subTest(code=code, ioc=ioc):
                result = classify_open_result(SimpleNamespace(retcode=code), ioc=ioc)
                self.assertEqual((result["outcome"], result["ok"]), (outcome, ok))
                self.assertNotIn("comment", result)
                self.assertNotIn("deal", result)

    def test_rejection_with_evidence_of_execution_remains_unknown(self) -> None:
        for fields in ({"deal": 1}, {"volume": 0.001}):
            with self.subTest(fields=fields):
                result = classify_open_result(SimpleNamespace(retcode=10016, comment="rejected", **fields), ioc=True)
                self.assertEqual((result["outcome"], result.get("code")), ("unknown", "execution_unknown"))
                self.assertEqual(result.get("retcode"), 10016)

    def test_missing_and_malformed_results_cannot_confirm_execution(self) -> None:
        results = [None, object(), SimpleNamespace(), SimpleNamespace(retcode=True), SimpleNamespace(retcode=10009.0)]
        for fields in ({"comment": 1}, {"order": "123"}, {"deal": True}, {"volume": -1},
                       {"volume": float("nan")}, {"volume": float("inf")}, {"volume": "0.01"}):
            results.append(SimpleNamespace(retcode=10009, **fields))
        for raw in results:
            with self.subTest(raw=raw):
                result = classify_open_result(raw, ioc=True)
                self.assertEqual((result["outcome"], result["ok"], result.get("code")), ("unknown", False, "execution_unknown"))
                self.assertTrue(result.get("error"))

    def test_missing_rejection_comment_is_not_fabricated(self) -> None:
        result = classify_open_result(SimpleNamespace(retcode=10016), ioc=True)
        self.assertEqual(result["outcome"], "rejected")
        self.assertEqual(result.get("retcode"), 10016)
        self.assertNotIn("comment", result)

    def test_broken_diagnostic_keeps_other_available_fields(self) -> None:
        class BrokenReply:
            retcode: int = 10009
            deal: int = 42

            @property
            def comment(self) -> str:
                raise RuntimeError("comment unavailable")

        with self.assertLogs("mt5-adapter", level="ERROR"):
            result = classify_open_result(BrokenReply(), ioc=True)
        self.assertEqual((result["outcome"], result.get("retcode"), result.get("deal")), ("unknown", 10009, 42))
