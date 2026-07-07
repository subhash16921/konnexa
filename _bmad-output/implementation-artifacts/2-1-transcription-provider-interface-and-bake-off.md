---
baseline_commit: bdd9841
---
# Story 2.1: Transcription provider interface and bake-off

Status: done

## Story

As the builder,
I want STT behind a `TranscriptionProvider` interface with a decided default provider,
So that the pipeline is buildable now and the provider is swappable later (AD-5).

## Acceptance Criteria

1. **Given** the services layer, **when** the story completes, **then** a `TranscriptionProvider` interface exists (input: recording URL + org context; output: transcript text, language, duration, cost estimate) with two candidate implementations behind settings: **Sarvam AI** and **Deepgram** (providers decided with user 2026-07-07).
2. **Given** a directory of representative recordings (Hindi, Hinglish, English; phone-quality audio), **when** the bake-off script runs both providers, **then** it produces a comparison report (per file: transcript, latency, duration, ₹ estimate) feeding a decision record in the architecture memlog. **Scope split (user decision 2026-07-07):** the script + a provisional decision record (default `sarvam`, rationale: ₹/min + Hinglish focus) land NOW; the measured run with real recordings + API keys is DEFERRED until the user supplies assets — tracked in `deferred-work.md`. The provisional default must be trivially overturnable (one settings value + one memlog edit).
3. **Given** the chosen provider errors or times out, **when** transcription is attempted, **then** the provider raises a typed `TranscriptionError` after **at most 1 retry** (no retry storm), per NFR-2. (The `call_ai_notes` failed-status persistence is Story 2.2 — this story delivers the error contract and proves ≤2 attempts by test.)
4. pr-validate green: ruff, bandit, full pytest (no live provider calls in CI; keys absent must not break collection or unrelated tests), coverage floor holds.

## Tasks / Subtasks

- [x] Task 1: Settings + dependencies (AC: 1, 4)
  - [x] `app/core/config.py` additions (follow the existing nullable-secret pattern, e.g. `smtp_password`): `stt_provider: str = "sarvam"`, `sarvam_api_key: str | None = None`, `deepgram_api_key: str | None = None`, `stt_timeout_seconds: int = 120` (per-attempt deadline incl. Sarvam batch polling). Key Vault mapping (`sarvam-api-key` → `SARVAM_API_KEY` etc.) is deploy-time config — note it in the PR description, do NOT touch infra in this story.
  - [x] `pyproject.toml`: move `httpx` from `[dev]` to runtime dependencies (providers + recording download use it at runtime; it was dev-only for tests). Add `sarvamai` (official Sarvam SDK — verify current version on PyPI at implementation time and pin `>=` it). Do NOT add the Deepgram SDK — their prerecorded API is one httpx POST.
- [x] Task 2: Interface + module skeleton in `app/services/transcription.py` (AC: 1, 3)
  - [x] `@dataclass(frozen=True) TranscriptionResult`: `transcript: str`, `language: str` (BCP-47-ish or `"multi"`), `duration_seconds: float | None`, `cost_estimate_inr: Decimal | None` (money convention: INR, quantized to 2dp — matches `Numeric(10,2)` that `ai_usage` will use in 2.2).
  - [x] Exceptions: `TranscriptionError(Exception)` base; `TranscriptionTimeout(TranscriptionError)`. Nothing else — 2.2 maps these to failed status.
  - [x] `class TranscriptionProvider(Protocol)`: `transcribe(audio: bytes, content_type: str) -> TranscriptionResult`. Bytes-in (not URL-in) so the bake-off script can feed local files and tests can feed fixtures without HTTP mocking of downloads.
  - [x] `get_transcription_provider() -> TranscriptionProvider`: factory reading `settings.stt_provider` (`"sarvam" | "deepgram"`); unknown value or missing API key for the selected provider → raise `RuntimeError` loudly at construction (mirrors `master_client()` in `services/twilio.py:12` — config errors are programmer/ops errors, not policy answers; same philosophy as the `ValueError` in `check_entitlement`, `services/entitlements.py:90`).
  - [x] `transcribe_recording(recording_url: str, org: Organization) -> TranscriptionResult` — the AC-1 "recording URL + org context" entry point 2.2 will call: downloads the recording via httpx with HTTP basic auth `(org.twilio_subaccount_sid, keyvault.get_secret(subaccount_secret_name(sid)))` (creds pattern: `client_for_org`, `app/services/twilio.py:21`), appends `.mp3` to the Twilio RecordingUrl if it has no extension (Twilio default is WAV; mp3 is ~8× smaller for upload to STT), then delegates to `get_transcription_provider().transcribe(...)`. Download failures raise `TranscriptionError`.
- [x] Task 3: Deepgram provider (AC: 1, 3)
  - [x] Raw httpx: `POST https://api.deepgram.com/v1/listen?model=nova-3&language=multi&smart_format=true`, header `Authorization: Token {key}`, body = audio bytes with the audio content-type. Parse `results.channels[0].alternatives[0].transcript`, duration from `metadata.duration`. `language=multi` is the code-switching mode (Hindi/English mix) and doesn't return one language — report `"multi"` (or the detected dominant if present in the response).
  - [x] Cost: module constants `DEEPGRAM_USD_PER_MIN = 0.0092` (nova-3 multilingual, pay-as-you-go, verified 2026-07-07) × `USD_INR = 88.0` (estimate constant — display/metering estimate only, not billing) × minutes; `Decimal`, 2dp.
- [x] Task 4: Sarvam provider (AC: 1, 3)
  - [x] **Must use the Batch job API, not the sync REST endpoint** — sync `POST /speech-to-text` rejects audio >30s (`unprocessable_entity_error`) and calls are minutes long. Flow via `sarvamai` SDK: create job (`model="saaras:v3"`, `mode="transcribe"`, `language_code="unknown"` — auto-detect across hi-IN/en-IN; **do NOT use `saarika:v2.5`, it is deprecated**), upload the audio (SDK handles their storage handshake — write bytes to a `tempfile.NamedTemporaryFile` with the right suffix since the SDK uploads file paths), start, poll status until complete with `settings.stt_timeout_seconds` as the overall deadline → `TranscriptionTimeout` past it, download and parse the output JSON: `transcript`, `language_code`; duration ≈ last `timestamps` chunk `end_time_seconds` (batch output has chunk-level timestamps; fall back to `None` if absent — cost then also `None`).
  - [x] Cost: `SARVAM_INR_PER_MIN = Decimal("0.50")` (₹30/hour list price, verified 2026-07-07) × minutes.
  - [x] Auth: SDK client with `api_subscription_key=settings.sarvam_api_key`. Keep the SDK import inside the provider class/factory (local import, like `keyvault` in `services/twilio.py:27`) so a missing optional key or SDK issue can't break unrelated app startup paths or test collection.
- [x] Task 5: Retry semantics — shared, tested (AC: 3)
  - [x] One shared wrapper (decorator or small helper in `transcription.py`): retry **once** on transient failures only (connect/read timeouts, HTTP 5xx, 429); **no retry** on 4xx auth/validation (a bad key never self-heals; retrying doubles cost for nothing). Second failure raises `TranscriptionError` (or `TranscriptionTimeout`) with the underlying cause chained. No backoff library, no loops — `attempt, retry, raise` and done (NFR-2: max 1 retry).
- [x] Task 6: Bake-off script (AC: 2)
  - [x] `scripts/stt_bakeoff.py` following the repo's root-script pattern (`scripts/create_platform_admin.py`: shebang, docstring with "run from apps/api/", `sys.path.insert(0, ".")`, imports inside `main()`). Args: `--dir <recordings folder>` (+ optional `--out report.md`). For each audio file (wav/mp3), run BOTH providers directly (construct both, ignore `stt_provider`), wall-clock each, and emit a markdown table: file · provider · latency s · duration s · ₹ estimate · detected language · transcript. Missing key for a provider → skip that provider with a visible warning, don't crash (user may get keys at different times). Print the ≤20s/5-min-call target next to results for easy judgment.
  - [x] The script makes REAL paid API calls — it must refuse to run if no `--dir` given, and never be imported by app or test code.
- [x] Task 7: Decision record — provisional (AC: 2)
  - [x] Create `_bmad-output/planning-artifacts/architecture/architecture-konnexa-2026-07-07/MEMLOG.md` with a dated AD-5 provider-decision entry: default = `sarvam` **provisional** (rationale: ₹0.50/min vs ~₹0.81/min; India-focused Hinglish models; NFR-5 headroom — Deepgram STT alone on a 5-min call ≈ ₹4.05, already over the ≤₹3/call total AI target), status "pending measured bake-off"; list the three measurements the deferred run must fill in (Hinglish accuracy vs Deepgram, batch-job latency vs ≤20s target, measured ₹/call).
  - [x] Append to `_bmad-output/implementation-artifacts/deferred-work.md`: "Deferred from story 2.1 (user decision 2026-07-07): measured STT bake-off — needs ≥5 real phone-quality recordings (hi/Hinglish/en) + Sarvam & Deepgram API keys from user. Run `scripts/stt_bakeoff.py`, fill the MEMLOG entry, confirm or flip `stt_provider` default. **Latency risk to retire before 2.2 ships to real users:** Sarvam batch-job turnaround is unmeasured against the ≤20s pipeline budget."
- [x] Task 8: Tests + gate (AC: 3, 4)
  - [x] New `apps/api/tests/test_transcription.py` (mock at the httpx/SDK seam with `monkeypatch` — no `respx`, don't add test deps):
    - factory: returns Sarvam impl by default; `stt_provider="deepgram"` + key → Deepgram impl; unknown provider → `RuntimeError`; selected provider with missing key → `RuntimeError`.
    - Deepgram: canned success JSON → correct transcript/duration/`cost_estimate_inr` (assert exact `Decimal`); 500 then success → succeeds with exactly 2 calls; two 500s → `TranscriptionError` and exactly 2 calls (AC-3 proof); 401 → `TranscriptionError` with exactly 1 call (no retry on auth); timeout → `TranscriptionTimeout`.
    - Sarvam: mock the SDK client object (job create/upload/start/poll/download) → parsed result incl. duration-from-timestamps; poll exceeding deadline → `TranscriptionTimeout`; missing timestamps → `duration_seconds is None` and `cost_estimate_inr is None`.
    - `transcribe_recording`: monkeypatch keyvault + httpx download → bytes reach the provider, `.mp3` appended to extensionless URL; download 404 → `TranscriptionError`.
  - [x] Settings overrides via `monkeypatch.setattr(settings, ...)` on the imported `app.core.config.settings` object (lru_cached singleton — patch attributes, don't re-instantiate).
  - [x] Gate: `cd apps/api && python3 -m pytest -q` (260 green baseline + new), `ruff check`, `ruff format --check`, bandit clean (note: bandit flags `tempfile` misuse — use `NamedTemporaryFile`, not `mktemp`).

### Review Findings

- [x] [Review][Patch] [HIGH] Sarvam SDK errors never classified transient — the default provider gets zero retries on 429/5xx (`sarvamai` raises `ApiError` subclasses, not `httpx.HTTPStatusError`; contradicts Task 5 and the module docstring; fakes only raised `TimeoutError` so tests missed it) [apps/api/app/services/transcription.py:85]
- [x] [Review][Patch] [MED] Sarvam poll-deadline retry creates a duplicate paid batch job (first job keeps running and billing server-side; total wall time up to 2× budget) — poll timeout should raise `TranscriptionTimeout` immediately, not retry [apps/api/app/services/transcription.py:206]
- [x] [Review][Patch] [MED] Empty transcript (`""`) treated as success by both providers — silent/undecodable audio would flow into 2.2 as a blank completed AI note; should raise `TranscriptionError` [apps/api/app/services/transcription.py:153,226]
- [x] [Review][Patch] [MED] `audio/mp4` (.m4a) and `audio/flac` missing from `_SUFFIX_BY_CONTENT_TYPE` — bake-off advertises those formats but Sarvam would receive them in a `.mp3`-named tempfile [apps/api/app/services/transcription.py:45]
- [x] [Review][Patch] [MED] `transcribe_recording` leaks untyped exceptions (Azure Key Vault auth/throttle errors, `httpx.InvalidURL`) — breaks the typed-error contract 2.2 maps to failed status [apps/api/app/services/transcription.py:279]
- [x] [Review][Patch] [MED] `stt_timeout_seconds` only bounds the Sarvam poll, not the attempt (create/upload/download outside it) despite the config comment — enforce a whole-attempt deadline and document the sync/blocking constraint for the 2.2 worker [apps/api/app/services/transcription.py:192]
- [x] [Review][Patch] [LOW] `.mp3` appended to the full URL corrupts recording URLs that carry a query string — rebuild via `httpx.URL.copy_with` on the path [apps/api/app/services/transcription.py:284]
- [x] [Review][Patch] [LOW] `stt_timeout_seconds` accepts 0/negative from env — validate `ge=1` [apps/api/app/core/config.py:69]
- [x] [Review][Patch] [LOW] Multiple Sarvam output JSONs parsed silently (alphabetically first wins) — require exactly one [apps/api/app/services/transcription.py:222]
- [x] [Review][Patch] [LOW] Bake-off report: FAILED rows interpolate unescaped exception text (breaks the markdown table), transcript escape misses `\r`, and `duration_seconds == 0.0` renders as `?` (falsy check) [scripts/stt_bakeoff.py:91,95,96]
- [x] [Review][Patch] [LOW] Test/record trivia: `test_factory_default_is_sarvam` relies on the ambient settings default (pin `stt_provider`); story File List omits `sprint-status.yaml` [apps/api/tests/test_transcription.py:34]
- [x] [Review][Defer] [LOW] Deepgram 429 retried instantly with no backoff/Retry-After — deferred: the story deliberately ruled out backoff machinery ("attempt, retry, raise"); revisit if 2.2+ real volume shows 429s [apps/api/app/services/transcription.py:43]

Dismissed (2): Sarvam duration from last speech timestamp underestimates billed audio — by-design documented estimate; the deferred bake-off measures real ₹. Provider response shapes unvalidated against live APIs — inherent to the deferred bake-off (its first run doubles as shape validation; noted in deferred-work.md).

## Dev Notes

### Architecture guardrails (binding)

- **AD-5**: STT is called ONLY through `TranscriptionProvider`; nothing outside `app/services/transcription.py` may import a vendor SDK or hit a vendor endpoint. The LLM half of AD-5 (Anthropic SDK, `claude-haiku-4-5`) is Story 2.2 — do not add the `anthropic` dep here.
- **AD-4 boundary**: this story writes NO models, NO migrations, NO routes, NO worker. It is exactly one service module + one script + settings + tests. If you find yourself creating `call_ai_notes` or touching `webhooks.py`, you've drifted into 2.2 — stop.
- **AD-6 shape compatibility**: `TranscriptionResult` fields must map cleanly onto the 2.2 `ai_usage` row (`stt_seconds` ← `duration_seconds`, `cost_estimate` ← `cost_estimate_inr`); money = `Decimal` 2dp INR (spine conventions table).
- **NFR-2**: fail-safe degradation — errors are typed and quiet (log + raise once), never retried in a storm, never surfaced into any call flow.

### Provider API facts (web-verified 2026-07-07 — re-verify at implementation)

| | Sarvam AI | Deepgram |
|---|---|---|
| Endpoint | Batch job API via `sarvamai` SDK (`POST /speech-to-text/job/v1` flow) | `POST https://api.deepgram.com/v1/listen` |
| Model | `saaras:v3`, `mode="transcribe"` (`saarika:v2.5` deprecated) | `nova-3`, `language=multi`, `smart_format=true` |
| Auth | `api_subscription_key` (SDK) / `api-subscription-key` header | `Authorization: Token <key>` |
| Long audio | Batch: ≤2h/file, ≤20 files/job. **Sync REST endpoint rejects >30s** — that's why batch is mandatory | Binary body up to 2GB, sync response |
| Hindi/Hinglish | Core competency; `language_code="unknown"` auto-detects; codemix modes exist | nova-3 `language=multi` code-switches hi/en |
| Response | job output JSON: `transcript`, `language_code`, chunk `timestamps`, optional diarization | `results.channels[0].alternatives[0].transcript`, `metadata.duration` |
| Price | ₹30/hr = ₹0.50/min | $0.0092/min (nova-3 multilingual PAYG) ≈ ₹0.81/min @ ₹88/$ |
| 5-min call STT cost | ₹2.50 | ≈ ₹4.05 — **alone exceeds the ≤₹3/call total AI envelope (NFR-5)** |
| Free tier | ₹1,000 credits on signup | $200 credit on signup |
| Latency unknown | Batch turnaround unpublished — the #1 thing the deferred bake-off must measure vs ≤20s | Sync, historically fast; effectively known-good |

### Codebase facts (verified 2026-07-07)

- **Recording capture is NOT wired yet**: `Call.recording_url`/`recording_sid` columns exist (`app/models/calls.py:47-48`) but nothing populates them — no `record=True` on any `calls.create(...)` in `services/twilio.py`/`dialler.py`, no recording status callback among the 8 webhook routes in `api/routes/webhooks.py`. **Enabling recording + the recording callback is Story 2.2 scope** (it owns "call completes with a recording"). 2.1's `transcribe_recording` is exercised by tests and the bake-off only.
- Twilio recording download: RecordingUrl requires basic auth with the org's **subaccount** creds — SID from `Organization.twilio_subaccount_sid`, token from Key Vault via `keyvault.get_secret(subaccount_secret_name(sid))` (see `client_for_org`, `app/services/twilio.py:21-33`). Media formats: append `.mp3` or `.wav` to the URL.
- Settings: single `Settings` class in `app/core/config.py`, `lru_cache`d `get_settings()`, module-level `settings` singleton — add fields there; nullable-secret convention like `smtp_password` (`config.py:68`). Secrets flow Key Vault → container env at deploy; local dev via `apps/api/.env`.
- `httpx>=0.27.2` currently in `[project.optional-dependencies].dev` only (`pyproject.toml:31`) — promote to runtime.
- Service-module style to imitate: `app/services/entitlements.py` — module docstring naming the AD it implements, module constants, `log = logging.getLogger(__name__)`, plain functions/classes, narrow exceptions with loud `ValueError`/`RuntimeError` for programmer errors.
- Root-script pattern: `scripts/create_platform_admin.py` — run from `apps/api/`, `sys.path.insert(0, ".")`, imports inside `main()`.
- `disposition_codes` table exists per org (`app/models/dialler.py:25`) — 2.2's prompt input; not needed here, just don't invent a new one later.

### Semantics decided during analysis (do not re-litigate)

- Provisional default `stt_provider="sarvam"`: cheaper (fits NFR-5 with headroom), India/Hinglish-specialized; Deepgram kept as the latency-safe fallback. The deferred measured bake-off confirms or flips — one settings default + one MEMLOG edit.
- Interface is bytes-in (`transcribe(audio, content_type)`); `transcribe_recording(url, org)` is the URL+org adapter satisfying AC-1's wording. Rationale: bake-off feeds local files; tests feed fixtures; 2.2 feeds Twilio downloads — one seam, three callers.
- `language_code="unknown"` for Sarvam (auto-detect) rather than forcing `hi-IN` — calls are legitimately English sometimes.
- Cost estimates are metering estimates (constants in code, incl. `USD_INR = 88.0`), not billing truth — same honesty posture as 1.5's usage counters ("pass-through estimate, invoicing applies its own math").
- Retry policy: 1 retry on transient (timeout/5xx/429), 0 on 4xx. Total attempts ≤2, proven by test.
- No provider health-check/ping endpoint, no async variants, no streaming — 2.2's worker is sync-per-message; YAGNI.

### Previous-story intelligence (1.x)

- Adversarial review caught real bugs every story — expect the same; leave nothing "implied" (explicit `Decimal` quantization, explicit attempt-count assertions).
- conftest autouse fakeredis patches ONLY `app.services.entitlements.get_redis` — irrelevant here (no Redis in this story), but the `org` fixture grants all 7 services incl. `ai_assist`; denial tests use bare orgs (matters in 2.2, harmless here).
- Suite baseline: 260 green, coverage 71% (floor 65%). FK ordering: flush org before children (only if you seed orgs — `transcribe_recording` tests can use a stub org object with just `twilio_subaccount_sid`; no DB needed anywhere in this story's tests).
- 1.4/1.5 review lesson (UI): honest error states — applies to the bake-off script's "provider skipped: no key" warnings; never silently produce a half-report.
- e2e harness blanks Twilio creds by design; nothing in this story touches e2e.

### Project structure notes

- New: `app/services/transcription.py` · `apps/api/tests/test_transcription.py` · `scripts/stt_bakeoff.py` · `MEMLOG.md` (architecture folder).
- Modified: `app/core/config.py` · `apps/api/pyproject.toml` · `deferred-work.md`.
- No migration, no routes, no web changes, no worker. `workers/ai_notes_worker.py`, `models/ai.py`, `api/routes/ai_notes.py` are 2.2 files — do not create empty placeholders.

### References

- [Source: epics.md#Story 2.1] · [Source: prd.md#FR-5, #NFR-2, #NFR-5] · [Source: ARCHITECTURE-SPINE.md#AD-4, #AD-5, #AD-6, #Consistency Conventions]
- [Source: story 1-5 §Dev Notes (harness intelligence), §Senior Developer Review (honest-error + explicitness lessons)]
- [Source: docs.sarvam.ai — STT REST + Batch API, saaras:v3, pricing ₹30/hr (fetched 2026-07-07)]
- [Source: developers.deepgram.com — /v1/listen prerecorded, nova-3 language=multi, $0.0092/min (fetched 2026-07-07)]
- User decisions 2026-07-07: providers = Sarvam + Deepgram; build now, measured bake-off deferred until recordings + keys supplied.

## Senior Developer Review (AI)

**Date:** 2026-07-07 · **Outcome:** Changes Requested → all patch items resolved · **Layers:** Blind Hunter, Edge Case Hunter, Acceptance Auditor (parallel, fresh-context; Auditor's first run was interrupted and relaunched — all three completed). Auditor verdict: ACCEPT, all four ACs, gates independently re-run (279 passed pre-fix, coverage 72.39%).

### Action Items

- [x] [HIGH][blind+edge+auditor] The default provider had no working retry — `sarvamai` raises its own `ApiError` hierarchy (never `httpx.HTTPStatusError`), so Sarvam 429/5xx were classified non-transient and failed on the first attempt; the test fakes only raised `TimeoutError`, which is why 19 green tests missed it. Fix: `_sarvam_status_code` helper (local import, AD-5 preserved) + transient check on `ApiError.status_code`; tests with real `ApiError` (503 retried once, 403 not).
- [x] [MED][blind+edge] Poll-deadline retry created a duplicate paid batch job while the first kept running (and billing) server-side — the exact double-cost the retry comment claims to prevent, plus up to 2× wall time. Fix: `wait_until_complete` TimeoutError → `TranscriptionTimeout` raised immediately; `TranscriptionError` subclasses are never transient (classified where raised).
- [x] [MED][edge] Empty transcript (`""`, whitespace) flowed through both providers as success — 2.2 would store a blank completed AI note for silent audio. Fix: both parsers raise `TranscriptionError`.
- [x] [MED][blind+edge] `audio/mp4`/`audio/flac` (advertised by the bake-off script) missing from the suffix map — Sarvam would get m4a/flac bytes in a `.mp3`-named file and the decode failure would be misread as provider quality during the bake-off itself. Fix: map extended (+`audio/x-m4a`).
- [x] [MED][blind] `transcribe_recording` leaked untyped exceptions (Azure Key Vault errors, `httpx.InvalidURL`) past the typed contract 2.2 maps to failed status. Fix: both wrapped into `TranscriptionError`.
- [x] [MED][blind] `stt_timeout_seconds` bounded only the poll, not the attempt, despite the config comment. Fix: whole-attempt deadline (create/upload/start spend from the poll's budget); sync/blocking constraint for the 2.2 worker documented in the module docstring.
- [x] [LOW][blind+edge] `.mp3` was appended to the full URL, corrupting recording URLs with query strings. Fix: rebuilt via `httpx.URL.copy_with` on the path (+ test).
- [x] [LOW][edge] `stt_timeout_seconds` accepted 0/negative from env → instant-timeout loop doubling cost. Fix: `Field(ge=1)`.
- [x] [LOW][edge] Multiple Sarvam output JSONs were silently resolved to the alphabetically first. Fix: exactly-one required (+ test).
- [x] [LOW][blind+edge] Bake-off report: FAILED rows interpolated unescaped exception text (table injection), transcript escaping missed `\r`, `duration_seconds == 0.0` rendered `?`. Fix: shared `md_cell` escape + `is not None` check.
- [x] [LOW][auditor] `test_factory_default_is_sarvam` relied on ambient settings (env could flake it) — now asserts the field default AND pins the factory input; File List updated with `sprint-status.yaml`.

### Deferred (logged, owned)

- Deepgram 429 retried instantly with no backoff/Retry-After — story deliberately excluded backoff machinery; revisit only if 2.2+ volume shows 429s (deferred-work.md).

### Dismissed (false positives / by-design)

- Sarvam duration from last speech timestamp underestimates billed audio: documented metering estimate, not billing truth; the deferred bake-off measures real ₹.
- Provider response shapes unvalidated against live APIs: inherent to the deferred bake-off (its first run doubles as shape validation — sentence added to deferred-work.md).

## Dev Agent Record

### Agent Model Used

claude-fable-5

### Debug Log References

- RED: 19 new tests failed on missing module (collection error); GREEN after `app/services/transcription.py` landed — no implementation retries needed.
- `sarvamai` 0.1.28 installed and introspected before coding: the batch flow is `create_job → job.upload_files(file_paths) → job.start() → job.wait_until_complete(poll_interval, timeout)` (raises stdlib `TimeoutError` past the deadline; returns final status whose `job_state` can be `"Failed"`) `→ job.download_outputs(output_dir)`. `create_job` defaults to the deprecated `saarika:v2.5` — `model="saaras:v3"` must be passed explicitly, and `with_timestamps=True` is required or the output has no timestamps to derive duration from.
- Bake-off script smoke-tested: missing `--dir` → argparse error; empty dir → clean exit message; nonexistent dir → clean "Not a directory" (guard added after first traceback).
- Bandit findings in the repo are all pre-existing files; `transcription.py` contributes zero.

### Completion Notes List

- `app/services/transcription.py` (AD-5): frozen `TranscriptionResult` (transcript, language, duration_seconds, cost_estimate_inr `Decimal` 2dp), `TranscriptionProvider` Protocol (bytes-in), `TranscriptionError`/`TranscriptionTimeout`, shared `_run_with_one_retry` (transient = timeout/transport/5xx/429 → exactly one retry; other 4xx and failed batch jobs raise immediately), `get_transcription_provider()` factory (RuntimeError on unknown provider/missing key), `transcribe_recording(url, org)` adapter (subaccount basic-auth download via Key Vault token, `.mp3` appended to extensionless Twilio URLs, content-type from response header).
- Deepgram: raw httpx `POST /v1/listen?model=nova-3&language=multi&smart_format=true`; transcript/duration parsed from response; language reported `"multi"` unless the response names exactly one; cost = min × $0.0092 × ₹88.
- Sarvam: batch job API via `sarvamai` SDK (sync REST rejects >30s audio) — `saaras:v3`, `mode=transcribe`, `language_code=unknown`, `with_timestamps=True`; audio via `NamedTemporaryFile`; SDK `TimeoutError` → `TranscriptionTimeout` (retried once); `job_state != completed` → non-transient error; duration from last `end_time_seconds`; cost = min × ₹0.50.
- Settings: `stt_provider="sarvam"` (provisional), `sarvam_api_key`, `deepgram_api_key`, `stt_timeout_seconds=120`. Key Vault mapping (`sarvam-api-key`/`deepgram-api-key` → env) is deploy-time config, deliberately not in this story.
- Deps: `httpx` promoted dev → runtime; `sarvamai>=0.1.28` added; no Deepgram SDK.
- `scripts/stt_bakeoff.py`: runs BOTH providers over `--dir`, markdown report (file/provider/latency/duration/₹/language/transcript), per-provider skip warnings when keys missing, FR-6 ≤20s target printed with results.
- MEMLOG.md created with the provisional AD-5 decision (default sarvam: ₹2.50 vs ≈₹4.05 STT per 5-min call — Deepgram alone busts the ≤₹3 NFR-5 envelope; Deepgram kept as latency-safe fallback); deferred-work.md tracks the measured bake-off + the Sarvam batch-latency risk.
- Tests (19): factory selection/misconfig, Deepgram parse+pricing/500-retry/two-500s-stop/401-no-retry/timeout/malformed-shape, Sarvam parse+duration-from-timestamps/no-timestamps→no-cost/poll-timeout-retry/failed-job-no-retry, transcribe_recording auth+extension/404/unprovisioned-org. Attempt-count assertions prove AC-3 (≤2 attempts).
- Gate: 279 green (260 baseline + 19 new), ruff + format clean, bandit clean on new code.

### File List

- apps/api/app/services/transcription.py (new)
- apps/api/app/core/config.py (modified — STT settings block)
- apps/api/pyproject.toml (modified — httpx to runtime, sarvamai added)
- apps/api/tests/test_transcription.py (new — 19 tests)
- scripts/stt_bakeoff.py (new)
- _bmad-output/planning-artifacts/architecture/architecture-konnexa-2026-07-07/MEMLOG.md (new — provisional AD-5 decision record)
- _bmad-output/implementation-artifacts/deferred-work.md (modified — measured bake-off deferral + review deferral)
- _bmad-output/implementation-artifacts/sprint-status.yaml (modified — story/epic status transitions)

## Change Log

- 2026-07-07: Story 2.1 implemented — TranscriptionProvider interface with Sarvam (batch) + Deepgram (sync) implementations behind settings, one-retry failure contract, Twilio recording download adapter, bake-off script, provisional AD-5 decision record. 19 new tests; suite 279 green.
- 2026-07-07: Applied adversarial code-review findings — Sarvam ApiError transient classification (the HIGH: default provider had no working retry), poll-deadline no-retry (duplicate paid job), empty-transcript rejection, m4a/flac suffix map, typed Key Vault/URL errors, whole-attempt deadline + sync-worker constraint documented, query-string-safe URL suffixing, `ge=1` timeout validation, exactly-one output JSON, bake-off table escaping + duration falsy fix, test env-pinning. 8 new tests; suite 287 green.
