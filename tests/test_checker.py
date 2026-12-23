import json
import os
import re
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from checker.__main__ import process
from checker.extract import ExtractionError, extract_offline, extract_with_gemini
from checker.rules import check

DATA = Path(__file__).parent.parent / "data"
CONTRACTS = json.loads((DATA / "contracts.json").read_text(encoding="utf-8"))
CLEAN = (DATA / "invoices" / "01_clean.txt").read_text(encoding="utf-8")


def codes(invoice, text=CLEAN, seen=None):
    return {code for code, _ in check(invoice, text, CONTRACTS, set() if seen is None else seen)}


def reply(data):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(data)}]}}]}


class RuleTests(unittest.TestCase):
    def test_samples(self):
        rows = process(DATA / "invoices", CONTRACTS, extract_offline)
        found = {r["file"][:2]: set(re.findall(r"\[(\w+)\]", r["reasons"])) for r in rows}
        self.assertEqual(found, {
            "01": set(),
            "02": {"rate_mismatch"},
            "03": {"total_math"},
            "04": {"outside_contract", "not_in_contract"},
            "05": {"duplicate"},
            "06": {"no_contract"},
        })

    def test_invented_value_is_flagged(self):
        invoice = extract_offline(CLEAN)
        invoice["invoice_number"] = "NW-9999"
        self.assertEqual(codes(invoice), {"not_in_document"})

    def test_missing_and_unreadable_values(self):
        invoice = extract_offline(CLEAN)
        invoice["total"] = ""
        self.assertEqual(codes(invoice), {"missing_field", "unreadable_number"})
        self.assertIn("missing_field", codes({}))

    def test_line_math_currency_and_limit(self):
        text = CLEAN.replace("960.00", "9600.00").replace("1210.00", "9850.00").replace("USD", "EUR")
        self.assertEqual(codes(extract_offline(text), text), {"line_math", "currency", "over_limit"})

    def test_failed_file_is_kept_for_review(self):
        def broken(_):
            raise ExtractionError("no answer")
        rows = process(DATA / "invoices", CONTRACTS, broken)
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["status"] for r in rows}, {"needs_review"})


@patch.dict(os.environ, {"GEMINI_API_KEY": "test", "GEMINI_MODEL": "main", "GEMINI_FALLBACK_MODEL": "backup"})
class GeminiTests(unittest.TestCase):
    def run_with(self, results):
        calls, waits = [], []
        results = iter(results)

        def post(model, body, key):
            calls.append(model)
            result = next(results)
            if isinstance(result, Exception):
                raise result
            return result
        try:
            value = extract_with_gemini("text", post=post, sleep=waits.append)
        except ExtractionError as error:
            value = error
        return value, calls, waits

    @staticmethod
    def http(code):
        return urllib.error.HTTPError("url", code, "error", None, None)

    def test_retry_then_success(self):
        value, calls, waits = self.run_with([self.http(503), reply({"vendor": "A"})])
        self.assertEqual((value, calls, waits), ({"vendor": "A"}, ["main", "main"], [1]))

    def test_fallback_model(self):
        value, calls, _ = self.run_with([self.http(429)] * 3 + [reply({"vendor": "B"})])
        self.assertEqual((value, calls), ({"vendor": "B"}, ["main"] * 3 + ["backup"]))

    def test_permanent_error_is_not_retried(self):
        value, calls, _ = self.run_with([self.http(400), self.http(400)])
        self.assertIsInstance(value, ExtractionError)
        self.assertEqual(calls, ["main", "backup"])

    def test_unusable_reply_fails_cleanly(self):
        value, calls, _ = self.run_with([{"candidates": []}] * 6)
        self.assertIsInstance(value, ExtractionError)
        self.assertEqual(len(calls), 6)


if __name__ == "__main__":
    unittest.main()
