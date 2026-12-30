# ledger-emit

🎯 **TL;DR** — A deterministic emission step for scheduled jobs and agents: the job logs its own outcome as its last act, absence prints `MISSING` instead of being back-filled, transport failure spools instead of losing the event, and a bounded reader hands the next consumer the latest state per task. Zero dependencies, env-only config, no endpoint or credential ships in the code.

## 🧭 Why a mechanism, not a convention
- Logging that depends on a human or an agent session *remembering* decays. Logging wired into the job itself does not — the step fires because the job ran.
- The job's identity (`source · task`) is stamped from the call, the state comes from the run's own outcome, the delta is the job's own one-line result. No judgment in the loop.
- A run with no result line emits `delta=MISSING` — never interpolated, never back-filled. Silence becomes a measured fact, not a gap you guess across.

## 🏗️ Architecture

A job calls `ledger-emit` as its last step; the event is built and screened, then sent to an HTTPS endpoint or a local JSONL file, or spooled if delivery fails. `ledger-read` turns the file back into a bounded slice.

```mermaid
flowchart LR
  A[Scheduled job<br/>or agent run] --> B[ledger-emit<br/>final step]
  B --> C{Schema +<br/>content screen}
  C -->|refused · exit 2| D[stderr refusal<br/>nothing persisted]
  C -->|valid| E{Transport}
  E -->|LEDGER_ENDPOINT set| F[HTTPS POST<br/>JSON event]
  E -->|unset| G[Local JSONL<br/>ledger file]
  E -->|failure · exit 3| H[Spool file<br/>never silently lost]
  H -->|ledger-emit --flush-spool| E
  G --> I[ledger-read<br/>latest per task]
  I --> J[Bounded state slice<br/>for the next consumer]
```

Two commands, one contract: `ledger-emit` writes, `ledger-read` reads the latest event per `(source, task)` in a time window. The schema (`src/ledger_emit/schema.py`) is the single home for the field contract.

- `build_event()` and `screen_text()` — `src/ledger_emit/schema.py`
- `send()`, `spool()`, `flush_spool()` — `src/ledger_emit/transport.py`
- `emit()` / `ledger-emit` — `src/ledger_emit/emit.py`; `slice_from_rows()` / `ledger-read` — `src/ledger_emit/read.py`

## 🚀 Usage

```bash
pip install .            # or run from source: PYTHONPATH=src python -m ledger_emit.emit …
cp .env.example .env     # optional — unset everything for local-file mode

# Last line of a job body: emit the run's own outcome
ledger-emit --source example-team --task nightly-job --state completed \
    --result-file ./result.txt --purpose ops

# Meter rows must state their tokens (0 = deterministic run, valid)
ledger-emit --source example-team --task meter-job --state completed \
    --delta "cycle done" --purpose meter --tokens-in 1200 --tokens-out 340

# Replay anything parked by a transport failure
ledger-emit --flush-spool

# Read the bounded state slice (latest per task, last 72h by default)
ledger-read --source example-team --hours 72
```

Exit codes are the contract: `0` emitted/read · `3` spooled or read-failed (state is `UNMEASURED`, never invented) · `2` refused by schema. A refusal never masquerades as an emission.

Library use:

```python
from ledger_emit import emit, slice_from_rows

outcome, row = emit("example-team", "nightly-job", "completed", "27 of 28 reviewed")
# outcome: "emitted" | "spooled" | "refused"
```

## 📐 Event schema

Version `1.0`, metadata only — a one-line delta and an optional pointer, never payloads

| Field | Type | Rule |
|---|---|---|
| `event_id` | string (uuid4) | generated per event |
| `ts` | string (UTC, `…Z`) | event time |
| `ingest_ts` | string \| null | stamped by the transport at send; `null` while spooled |
| `source` / `task` | slug | `^[a-z0-9][a-z0-9-]{0,63}$` |
| `state` | enum | `started · completed · blocked · failed · note` |
| `delta` | string ≤ 200 | the job's one-line result, or `MISSING` |
| `pointer` | string ≤ 512 | path or id of the full record, optional |
| `purpose` | enum | `ops · build · meter · report · research · other` |
| `event_function` | enum | `record · escalate · notify · dispatch · heartbeat` (derived from state by the emitter) |
| `origin` | enum | `job · program · manual` |
| `data_class` | enum | `metadata_only · content_ref`, written on every row |
| `tokens_in` / `tokens_out` | int ≥ 0 \| null | **required on `purpose=meter`** (0 is meaningful); `null` elsewhere means "not a meter row" |
| `run_id` / `parent_event_id` / `model` / `outcome` | string \| null | optional attribution |
| `latency_ms` | int ≥ 0 \| null | optional |

## 🛡️ Safety model
- **Env-only config.** Endpoint, token, and file paths come from `LEDGER_ENDPOINT` / `LEDGER_TOKEN` / `LEDGER_FILE` / `LEDGER_SPOOL` (see `.env.example`). Nothing points anywhere by default; unset means a local JSONL file under `~/.local/state/ledger-emit/`.
- **Content screen at the edge.** Free-text fields are screened for secret-shaped patterns (private-key blocks, vendor tokens, credential assignments, connection strings, bearer tokens — including base64/hex-encoded forms) *before* any write, spool included. A refusal names the field and pattern class, never the value. It is an accidental-paste guard, not a DLP boundary.
- **Never silently lost, never invented.** Transport failure spools locally for `--flush-spool`; a missing result prints `MISSING`; an unreadable ledger exits `3` so consumers print `UNMEASURED`.
- **Bounded by construction.** Delta ≤ 200 chars, pointer ≤ 512, slugs only, unknown fields refused. The ledger stays metadata, not a payload store.

## 🧪 Tests

```bash
python -m unittest discover -s tests -v   # stdlib only, synthetic data
```

Covers the MISSING discipline, spool-on-failure + flush replay, the meter token rule, schema refusals, the content screen, and latest-per-task slicing.

## 📄 License

Apache-2.0. See [LICENSE](LICENSE).
