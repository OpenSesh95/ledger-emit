"""The shared emission step: a deterministic final step that a
scheduled job calls at the end of its run.

Why a mechanism, not a convention: emission that depends on a human
or an agent session remembering to log decays; emission wired into
the job itself does not. The job's identity (source · task) is
stamped from the call, the state comes from the run's own outcome,
and the delta is the job's own one-line result. No judgment is
involved — the step fires because the job ran.

Absence prints MISSING: a run that produced no result line emits its
state with the delta ``MISSING`` — never interpolated, never
back-filled.

Usage (the last line of a job body):
  ledger-emit --source <source> --task <job-slug> --state completed \
      --result-file <the job's one-line result> [--purpose ops] \
      [--tokens-in N --tokens-out N]
  ledger-emit --flush-spool   # replay events parked by transport failure

Exit codes: 0 emitted · 3 spooled (transport down; the event is in
the spool, the job's own exit state is unaffected) · 2 refused
(schema) — a refusal prints on stderr and never masquerades as an
emission.
"""
from __future__ import annotations

import argparse
import sys

from . import transport
from .schema import build_event, EventError, STATES

STATE_TO_FUNCTION = {"completed": "record", "failed": "escalate",
                     "blocked": "escalate", "started": "record",
                     "note": "record"}
MISSING = "MISSING"


def read_result(path: str | None) -> str:
    """The job's one-line result; absence prints MISSING."""
    if not path:
        return MISSING
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().strip().splitlines()
        return lines[0].strip()[:200] if lines and lines[0].strip() \
            else MISSING
    except OSError:
        return MISSING


def emit(source: str, task: str, state: str, delta: str,
         purpose: str = "ops", tokens_in: int | None = None,
         tokens_out: int | None = None, pointer: str = "",
         run_id: str | None = None, transport_fn=None):
    """Build, validate, and deliver one event; spool on transport
    failure. Returns (outcome, row) with outcome in
    emitted|spooled|refused."""
    if state not in STATES:
        return "refused", {"error": f"state {state!r} not in {STATES}"}
    try:
        row = build_event(
            source=source, task=task, state=state, delta=delta,
            pointer=pointer, purpose=purpose, tokens_in=tokens_in,
            tokens_out=tokens_out,
            event_function=STATE_TO_FUNCTION[state], origin="job",
            run_id=run_id)
    except EventError as e:
        return "refused", {"error": str(e)}
    send = transport_fn or transport.send
    try:
        send(row)
        return "emitted", row
    except Exception as e:  # transport down: spool, never lose it
        transport.spool(row)
        return "spooled", {"error": str(e), "event_id": row["event_id"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ledger-emit")
    ap.add_argument("--source")
    ap.add_argument("--task")
    ap.add_argument("--state", choices=list(STATE_TO_FUNCTION))
    ap.add_argument("--result-file")
    ap.add_argument("--delta")
    ap.add_argument("--pointer", default="")
    ap.add_argument("--purpose", default="ops")
    ap.add_argument("--tokens-in", type=int)
    ap.add_argument("--tokens-out", type=int)
    ap.add_argument("--run-id")
    ap.add_argument("--flush-spool", action="store_true",
                    help="replay spooled events and exit")
    a = ap.parse_args(argv)
    if a.flush_spool:
        print(f"FLUSHED {transport.flush_spool()} spooled event(s)")
        return 0
    if not (a.source and a.task and a.state):
        ap.error("--source, --task and --state are required")
    delta = a.delta if a.delta is not None else read_result(a.result_file)
    outcome, row = emit(a.source, a.task, a.state, delta, a.purpose,
                        a.tokens_in, a.tokens_out, pointer=a.pointer,
                        run_id=a.run_id)
    if outcome == "emitted":
        print(f"EMITTED {row['event_id']} {a.source}/{a.task} {a.state}")
        return 0
    if outcome == "spooled":
        print(f"SPOOLED {row['event_id']} (transport: {row['error']})",
              file=sys.stderr)
        return 3
    print(f"REFUSED {row['error']}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
