"""Transport for ledger-emit: env-only configuration, no defaults that
point anywhere. With no endpoint configured, events append to a local
JSONL ledger file. With ``LEDGER_ENDPOINT`` set, each event is POSTed
as JSON (``Authorization: Bearer $LEDGER_TOKEN`` when a token is set).
On transport failure the caller spools the event to a local JSONL
spool file — an event is never silently lost, and ``flush_spool``
replays it later.

Environment:
  LEDGER_ENDPOINT  optional HTTPS URL to POST events to (unset = file)
  LEDGER_TOKEN     optional bearer token for the endpoint
  LEDGER_FILE      local JSONL ledger path
                   (default ~/.local/state/ledger-emit/events.jsonl)
  LEDGER_SPOOL     local JSONL spool path for failed sends
                   (default ~/.local/state/ledger-emit/spool.jsonl)
  LEDGER_TIMEOUT   HTTP timeout in seconds (default 10)
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime, timezone

_STATE_DIR = os.path.join("~", ".local", "state", "ledger-emit")


def ledger_file() -> str:
    return os.path.expanduser(
        os.environ.get("LEDGER_FILE")
        or os.path.join(_STATE_DIR, "events.jsonl"))


def spool_file() -> str:
    return os.path.expanduser(
        os.environ.get("LEDGER_SPOOL")
        or os.path.join(_STATE_DIR, "spool.jsonl"))


def stamp_ingest(row: dict) -> dict:
    """Return a copy stamped with ingest time. A spooled row carries
    ``ingest_ts=None`` until it is actually ingested — honest absence."""
    stamped = dict(row)
    stamped["ingest_ts"] = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    return stamped


def _append_jsonl(path: str, row: dict) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")


def spool(row: dict) -> None:
    """Park an event locally after a transport failure."""
    _append_jsonl(spool_file(), row)


def send(row: dict) -> None:
    """Deliver one event. Raises on any failure; the caller spools."""
    endpoint = os.environ.get("LEDGER_ENDPOINT", "").strip()
    stamped = stamp_ingest(row)
    if not endpoint:
        _append_jsonl(ledger_file(), stamped)
        return
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("LEDGER_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    timeout = float(os.environ.get("LEDGER_TIMEOUT", "10"))
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(stamped).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status >= 300:
            raise RuntimeError(f"endpoint returned HTTP {resp.status}")


def flush_spool() -> int:
    """Replay spooled events through ``send``. Returns the count sent.
    Events that fail again stay spooled; the spool file is rewritten
    with only the survivors."""
    path = spool_file()
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    sent, survivors = 0, []
    for row in rows:
        try:
            send(row)
            sent += 1
        except Exception:
            survivors.append(row)
    if survivors:
        with open(path, "w", encoding="utf-8") as f:
            for row in survivors:
                f.write(json.dumps(row, sort_keys=True) + "\n")
    else:
        os.remove(path)
    return sent


def read_rows(path: str | None = None) -> list[dict]:
    """Read events from a local JSONL ledger file."""
    target = os.path.expanduser(path) if path else ledger_file()
    with open(target, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
