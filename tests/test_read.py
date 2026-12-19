"""Tests for ledger_emit.read.slice_from_rows (pure function)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ledger_emit.read import slice_from_rows  # noqa: E402

ROWS = [
    {"source": "example-team", "task": "sync-job", "state": "completed",
     "ts": "2026-01-03T04:00:00Z", "delta": "QUIET", "pointer": None},
    {"source": "example-team", "task": "sync-job", "state": "failed",
     "ts": "2026-01-03T03:00:00Z", "delta": "REFUSED purpose",
     "pointer": None},
    {"source": "example-team", "task": "capture-daily",
     "state": "completed", "ts": "2026-01-02T12:46:00Z",
     "delta": "13 ok / 0 unmeasured / 13", "pointer": "receipts/x.json"},
    {"source": "other-team", "task": "weekly-digest",
     "state": "completed", "ts": "2026-01-02T10:00:00Z",
     "delta": "digest sent", "pointer": None},
    {"source": "example-team", "task": "capture-daily",
     "state": "completed", "ts": "2026-01-01T12:46:00Z",
     "delta": None, "pointer": None},
]


class SliceTest(unittest.TestCase):
    def test_latest_per_task(self):
        text, stats = slice_from_rows(ROWS, "example-team")
        self.assertEqual(stats, {"events_matched": 4, "tasks": 2})
        self.assertIn("QUIET", text)
        self.assertNotIn("REFUSED", text)  # latest wins
        self.assertIn("13 ok", text)
        self.assertIn("receipts/x.json", text)

    def test_task_filter(self):
        _, stats = slice_from_rows(ROWS, "example-team",
                                   task="capture-daily")
        self.assertEqual(stats["tasks"], 1)

    def test_missing_delta_prints_missing(self):
        rows = [{"source": "s", "task": "t", "state": "note",
                 "ts": "2026-01-02T00:00:00Z", "delta": None,
                 "pointer": None}]
        text, _ = slice_from_rows(rows, "s")
        self.assertIn("MISSING", text)  # absence prints, never interpolated

    def test_other_source_excluded_and_empty(self):
        text, stats = slice_from_rows(ROWS, "nobody")
        self.assertEqual(text, "")
        self.assertEqual(stats, {"events_matched": 0, "tasks": 0})


if __name__ == "__main__":
    unittest.main()
