"""The reader: a bounded state slice from the ledger.

A consumer reads its state from the ledger instead of inheriting it:
this tool returns the latest event per (source, task) in the window,
rendered as plain text, with the slice size measured. Deterministic;
the only input is the local JSONL ledger file (``LEDGER_FILE`` or
``--file``) written by the file transport — or any JSONL export with
the same fields.

Exit codes: 0 read · 2 REFUSED (bad args) · 3 READ-FAILED (missing or
unreadable ledger) — on 3 a consumer prints its state UNMEASURED,
never invents it.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from . import transport


def slice_from_rows(rows: list[dict], source: str,
                    task: str | None = None, max_tasks: int = 50):
    """Pure: rows -> (slice_text, stats). Latest event per
    (source, task) within the given rows for the source (and task,
    if named)."""
    sel = [r for r in rows if r.get("source") == source
           and (task is None or r.get("task") == task)]
    latest = {}
    for r in sel:
        key = (r["source"], r["task"])
        if key not in latest or r["ts"] > latest[key]["ts"]:
            latest[key] = r
    keys = sorted(latest)[:max_tasks]
    lines = []
    for k in keys:
        r = latest[k]
        line = (f"{r['source']}/{r['task']} · {r['state']} · {r['ts']}"
                f" · {r.get('delta') or 'MISSING'}")
        if r.get("pointer"):
            line += f" · {r['pointer']}"
        lines.append(line)
    text = "\n".join(lines) + ("\n" if lines else "")
    return text, {"events_matched": len(sel), "tasks": len(keys)}


def _within_hours(rows: list[dict], hours: int) -> list[dict]:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)
              ).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [r for r in rows if r.get("ts", "") >= cutoff]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ledger-read")
    ap.add_argument("--source", required=True)
    ap.add_argument("--task")
    ap.add_argument("--hours", type=int, default=72)
    ap.add_argument("--max-tasks", type=int, default=50)
    ap.add_argument("--file", help="JSONL ledger path (default $LEDGER_FILE)")
    ap.add_argument("--out", help="write the slice text to this file")
    a = ap.parse_args(argv)
    if a.hours <= 0 or a.max_tasks <= 0:
        print("REFUSED: hours and max-tasks must be positive")
        return 2
    try:
        rows = _within_hours(transport.read_rows(a.file), a.hours)
    except Exception as e:  # unreadable ledger: print, never invent
        print(f"LEDGER-READ-FAILED {type(e).__name__}")
        return 3
    text, stats = slice_from_rows(rows, a.source, a.task, a.max_tasks)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text, end="")
    print(f"LEDGER-READ source={a.source} task={a.task or '*'} "
          f"events={stats['events_matched']} tasks={stats['tasks']} "
          f"slice_chars={len(text)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
