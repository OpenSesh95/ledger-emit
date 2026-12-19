"""ledger-emit: a deterministic emission step + bounded ledger reader
for scheduled jobs and agents. See README.md for the pattern and
``ledger_emit.schema`` for the event contract."""

from .schema import build_event, EventError, ScreenError, SCHEMA_VERSION

__all__ = ["emit", "read_result", "MISSING", "slice_from_rows",
           "build_event", "EventError", "ScreenError", "SCHEMA_VERSION"]
__version__ = "0.1.0"


def __getattr__(name):
    # Lazy so `python -m ledger_emit.emit` / `.read` run warning-free.
    if name in ("emit", "read_result", "MISSING"):
        from . import emit as _emit
        return getattr(_emit, name)
    if name == "slice_from_rows":
        from .read import slice_from_rows
        return slice_from_rows
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
