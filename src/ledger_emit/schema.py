"""Event schema for ledger-emit: the single home for the field contract.

Metadata only: events carry a one-line delta and an optional pointer,
never payloads. Validation here is the boundary's first enforcement —
a malformed, oversized, or secret-shaped event is refused before it
can reach any transport or file.

Rules enforced in code:
- ``purpose="meter"`` rows MUST carry stated ``tokens_in``/``tokens_out``
  (0 is valid and meaningful: a deterministic run). On non-meter rows,
  ``None`` tokens mean "not a meter row", never "unknown tokens".
- ``data_class`` is written on every row (default ``metadata_only``).
- ``ingest_ts`` is NOT set here — the transport stamps it at send time,
  so a spooled row honestly carries none until it is ingested.
- Free-text fields pass a narrow secret-pattern screen (see
  ``screen_text``). A refusal names the field and pattern class, never
  the value, and nothing is persisted anywhere, spool included.
"""
from __future__ import annotations

import base64
import binascii
import re
import uuid
from datetime import datetime, timezone

SCHEMA_VERSION = "1.0"

STATES = ("started", "completed", "blocked", "failed", "note")
PURPOSES = ("ops", "build", "meter", "report", "research", "other")
# Three axes: purpose is the work type; event_function is what the
# event does for its consumer; origin is who emitted it.
EVENT_FUNCTIONS = ("notify", "dispatch", "record", "escalate", "heartbeat")
ORIGINS = ("job", "program", "manual")
DATA_CLASSES = ("metadata_only", "content_ref")
DELTA_MAX = 200
POINTER_MAX = 512
_SLUG = re.compile(r"^[a-z0-9][a-z0-9\-]{0,63}$")

OPTIONAL_STRINGS = ("run_id", "parent_event_id", "model", "outcome")


class EventError(ValueError):
    """A schema violation. The event is refused, never emitted."""


class ScreenError(EventError):
    """A never-class content refusal at the emitter edge. Carries the
    field + pattern class — never the value."""

    def __init__(self, field: str, pattern_class: str):
        super().__init__(
            f"content screen refusal: field={field} class={pattern_class}")
        self.field = field
        self.pattern_class = pattern_class


# Narrow, deterministic pattern classes over the free-text fields.
# Hard refuse — no quarantine, because a quarantined row still stores
# the secret. This is an accidental-paste guard, not a DLP boundary.
_SCREEN_PATTERNS = (
    ("private-key-block",
     re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("vendor-token",
     re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|"
                r"gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
                r"AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|"
                r"AIza[A-Za-z0-9_-]{30,})\b")),
    ("credential-assignment",
     re.compile(r"(?i)\b(password|passwd|api[_-]?key|secret|"
                r"access[_-]?token|auth[_-]?token)\s*[:=]\s*\S+")),
    ("connection-string",
     re.compile(r"[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s/@]+@")),
    ("bearer-token",
     re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}")),
)
_B64_SHAPE = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
_HEX_SHAPE = re.compile(r"(?:[0-9a-fA-F]{2}){16,}")
_CF = re.compile("[​-‏‪-‮⁠﻿]")


def _screen_decoded(field: str, value: str) -> None:
    """Decode-then-screen for the accidental-encoding class: base64/hex
    substrings long enough to carry a secret are decoded and the
    decoded text screened. Adversarial encodings and cross-field
    splits stay outside the guarantee."""
    candidates = []
    for m in _B64_SHAPE.finditer(value):
        try:
            candidates.append(base64.b64decode(
                m.group(0), validate=False).decode("utf-8", "ignore"))
        except (binascii.Error, ValueError):
            continue
    for m in _HEX_SHAPE.finditer(value):
        try:
            candidates.append(bytes.fromhex(m.group(0)).decode(
                "utf-8", "ignore"))
        except ValueError:
            continue
    for text in candidates:
        for pattern_class, rx in _SCREEN_PATTERNS:
            if rx.search(text):
                raise ScreenError(field, pattern_class)


def screen_text(field: str, value: str) -> None:
    """Raise ScreenError on the first never-class pattern hit.
    Invisible formatting characters are stripped before screening, so
    an obfuscated assignment becomes visible to the screen."""
    value = _CF.sub("", value or "")
    for pattern_class, rx in _SCREEN_PATTERNS:
        if rx.search(value):
            raise ScreenError(field, pattern_class)
    _screen_decoded(field, value)


def build_event(source: str, task: str, state: str, delta: str = "",
                pointer: str = "", tokens_in: int | None = None,
                tokens_out: int | None = None, purpose: str = "ops",
                event_function: str = "record", origin: str = "job",
                data_class: str = "metadata_only",
                latency_ms: int | None = None,
                ts: datetime | None = None, **optional) -> dict:
    """Build one validated event row. Raises EventError on any violation."""
    if not _SLUG.match(source or ""):
        raise EventError(f"source must be a slug, got {source!r}")
    if not _SLUG.match(task or ""):
        raise EventError(f"task must be a slug, got {task!r}")
    if state not in STATES:
        raise EventError(f"state must be one of {STATES}, got {state!r}")
    if purpose not in PURPOSES:
        raise EventError(f"purpose must be one of {PURPOSES}, got {purpose!r}")
    if event_function not in EVENT_FUNCTIONS:
        raise EventError(f"event_function must be one of {EVENT_FUNCTIONS}")
    if origin not in ORIGINS:
        raise EventError(f"origin must be one of {ORIGINS}")
    if data_class not in DATA_CLASSES:
        raise EventError(f"data_class must be one of {DATA_CLASSES}")
    if len(delta) > DELTA_MAX:
        raise EventError(f"delta is {len(delta)} chars, max {DELTA_MAX}")
    if len(pointer) > POINTER_MAX:
        raise EventError(f"pointer is {len(pointer)} chars, max {POINTER_MAX}")
    # Every free-text field is screened, slugs included: a secret
    # placed in a slug would otherwise be stored unscreened.
    screen_text("delta", delta)
    screen_text("pointer", pointer)
    screen_text("source", source)
    screen_text("task", task)
    for name, val in (("tokens_in", tokens_in), ("tokens_out", tokens_out)):
        if val is not None and (not isinstance(val, int) or val < 0):
            raise EventError(f"{name} must be a non-negative int or None")
    if purpose == "meter" and (tokens_in is None or tokens_out is None):
        raise EventError(
            "meter rows must carry stated tokens_in and tokens_out "
            "(0 is valid: a deterministic run); a missing value would "
            "strand attribution")
    unknown = set(optional) - set(OPTIONAL_STRINGS)
    if unknown:
        raise EventError(f"unknown event fields: {sorted(unknown)}")
    if latency_ms is not None and (
            not isinstance(latency_ms, int) or latency_ms < 0):
        raise EventError("latency_ms must be a non-negative int or None")
    if ts is not None and not isinstance(ts, datetime):
        raise EventError(f"ts must be a datetime, got {type(ts).__name__}")
    when = ts or datetime.now(timezone.utc)
    row = {
        "schema_version": SCHEMA_VERSION,
        "event_id": str(uuid.uuid4()),
        "ts": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "task": task,
        "state": state,
        "delta": delta,
        "pointer": pointer,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "purpose": purpose,
        "event_function": event_function,
        "origin": origin,
        "data_class": data_class,
        "latency_ms": latency_ms,
        "ingest_ts": None,
    }
    for name in OPTIONAL_STRINGS:
        row[name] = optional.get(name)
    return row
