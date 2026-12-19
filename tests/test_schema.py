"""Tests for the schema contract and the content screen."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ledger_emit.schema import build_event, EventError, ScreenError  # noqa: E402


class SchemaTest(unittest.TestCase):
    def test_minimal_event(self):
        row = build_event(source="example-team", task="nightly-job",
                          state="completed", delta="done")
        self.assertEqual(row["data_class"], "metadata_only")
        self.assertIsNone(row["ingest_ts"])  # stamped at send time
        self.assertIsNone(row["tokens_in"])  # not a meter row

    def test_slug_enforced(self):
        with self.assertRaises(EventError):
            build_event(source="Not A Slug", task="job",
                        state="completed")

    def test_delta_cap(self):
        with self.assertRaises(EventError):
            build_event(source="s", task="t", state="note",
                        delta="x" * 201)

    def test_unknown_field_refused(self):
        with self.assertRaises(EventError):
            build_event(source="s", task="t", state="note",
                        payload="nope")

    def test_secret_shaped_delta_refused(self):
        # Synthetic credential-shaped strings only — never real secrets.
        for delta in ("api_key=synthetic-value-123",
                      "Bearer abcdefghijklmnopqrstuv",
                      "postgres://user:pass@host/db"):
            with self.assertRaises(ScreenError, msg=delta):
                build_event(source="s", task="t", state="note",
                            delta=delta)

    def test_screen_error_never_carries_value(self):
        try:
            build_event(source="s", task="t", state="note",
                        delta="password=synthetic-value-123")
            self.fail("expected ScreenError")
        except ScreenError as e:
            self.assertNotIn("synthetic-value-123", str(e))
            self.assertEqual(e.field, "delta")


if __name__ == "__main__":
    unittest.main()
