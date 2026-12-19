"""Tests for the emission step: the standard enforced in code —
MISSING on absence, schema refusals surface, transport failure
spools (never loses), the meter-row token rule holds."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ledger_emit.emit import emit, read_result, MISSING  # noqa: E402
from ledger_emit import transport  # noqa: E402


def ok_transport(row):
    return None


def down_transport(row):
    raise RuntimeError("network down")


class EmitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.spool = os.path.join(self.tmp.name, "spool.jsonl")
        self.ledger = os.path.join(self.tmp.name, "events.jsonl")
        os.environ["LEDGER_SPOOL"] = self.spool
        os.environ["LEDGER_FILE"] = self.ledger
        os.environ.pop("LEDGER_ENDPOINT", None)
        os.environ.pop("LEDGER_TOKEN", None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_status_emission(self):
        outcome, row = emit("example-team", "nightly-job", "completed",
                            "27 of 28 reviewed", transport_fn=ok_transport)
        self.assertEqual(outcome, "emitted")
        self.assertEqual(row["source"], "example-team")
        self.assertEqual(row["state"], "completed")
        self.assertEqual(row["event_function"], "record")

    def test_failure_escalates(self):
        outcome, row = emit("example-team", "nightly-job", "failed",
                            "died at step 2", transport_fn=ok_transport)
        self.assertEqual(outcome, "emitted")
        self.assertEqual(row["event_function"], "escalate")

    def test_missing_discipline(self):
        self.assertEqual(read_result(None), MISSING)
        self.assertEqual(read_result("/nonexistent/path"), MISSING)
        empty = os.path.join(self.tmp.name, "empty.txt")
        open(empty, "w").close()
        self.assertEqual(read_result(empty), MISSING)
        one = os.path.join(self.tmp.name, "one.txt")
        with open(one, "w") as f:
            f.write("done: 3 items\nsecond line\n")
        self.assertEqual(read_result(one), "done: 3 items")

    def test_transport_failure_spools(self):
        outcome, row = emit("example-team", "nightly-job", "failed",
                            "job died at step 2",
                            transport_fn=down_transport)
        self.assertEqual(outcome, "spooled")
        with open(self.spool) as f:
            spooled = f.read()
        self.assertIn(row["event_id"], spooled)
        # A spooled row honestly carries no ingest stamp yet.
        self.assertIsNone(json.loads(spooled)["ingest_ts"])

    def test_flush_spool_replays_to_file(self):
        emit("example-team", "nightly-job", "failed", "down",
             transport_fn=down_transport)
        self.assertEqual(transport.flush_spool(), 1)
        self.assertFalse(os.path.exists(self.spool))
        rows = transport.read_rows(self.ledger)
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0]["ingest_ts"])

    def test_meter_token_rule(self):
        outcome, _ = emit("example-team", "meter-job", "completed",
                          "cycle done", purpose="meter")
        self.assertEqual(outcome, "refused")
        outcome, _ = emit("example-team", "meter-job", "completed",
                          "cycle done", purpose="meter",
                          tokens_in=0, tokens_out=0,
                          transport_fn=ok_transport)
        self.assertEqual(outcome, "emitted")  # 0 is valid and meaningful

    def test_malformed_state_refused(self):
        outcome, _ = emit("example-team", "nightly-job", "exploded", "x",
                          transport_fn=ok_transport)
        self.assertEqual(outcome, "refused")


if __name__ == "__main__":
    unittest.main()
