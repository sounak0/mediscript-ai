# Decision log

See [progress](progress.md) for delivery and verification status. Entries are grouped by phase and step. Preserve earlier decisions when a later entry supersedes them.

## Phase 1 — Foundation · 2026-12-23

Recorded retrospectively from the implementation and verification run.

| ID | Step | Decision | Reason and impact |
| --- | --- | --- | --- |
| P1-01 | Scope | Keep the requested modular monolith and define six Python service protocols. Defer the transcription worker and clinical implementations. | Establish replaceable boundaries without starting later phases. |
| P1-02 | Dependencies | Use Python 3.11 with uv.lock and Node 24 with package-lock.json. Install feature-specific packages as their phases arrive. | Make installs reproducible and limit unused dependencies. |
| P1-03 | Data | Use async SQLAlchemy with asyncpg, Redis async clients and Alembic at API startup. Leave domain metadata empty. | Verify connectivity before introducing clinical schemas. Startup migrations assume a single API instance. |
| P1-04 | Infrastructure | Run four Compose services on configurable loopback ports. Keep PostgreSQL in a named volume and disable Redis persistence. | Support native development and retain database state across restarts. Redis data is disposable. |
| P1-05 | Configuration | Generate a local password once in an ignored .env. Derive the allowed browser origin from the frontend port unless overridden. | Avoid committed credentials and keep CORS restricted when ports change. |
| P1-06 | Health | Separate liveness from readiness. Probe PostgreSQL and Redis concurrently with two-second timeouts and return 503 with individual results on failure. | Distinguish API availability from dependency outages. |
| P1-07 | Logging | Emit JSON with generated request IDs, route names, duration and status. Disable access logs and return generic internal errors. | Support troubleshooting while keeping request content and tokens out of application logs. |
| P1-08 | UI | Use React, Tailwind and shadcn/ui conventions. Fetch on load and manual refresh. Show unknown dependency states when the API is unreachable. | Avoid unnecessary polling and misleading outage reports. |
| P1-09 | Verification | Combine Pytest and Vitest with Chromium Playwright against the running stack. Simulate API loss in the browser. | Verify recovery without stopping shared services. |
| P1-10 | Dependency fixes | Upgrade Vite, its React plugin and Vitest together, regenerate the npm lockfile and use httpx2 with TestClient. | Resolve npm advisories, peer conflicts and a test client deprecation warning. |
| P1-11 | Project records | Keep decisions and progress together in docs and require updates in AGENTS.md. | Preserve context across separate phase prompts and maintain a single progress tracker. |

## Phase 2 — Authentication and appointment APIs · 2026-12-23

| ID | Step | Decision | Reason and impact |
| --- | --- | --- | --- |
| P2-01 | Schema | Use unique user references on role profiles and link each appointment to both profiles. Index each profile with start time. | Profile UUIDs identify participants. Time-range queries use UTC bounds computed from local calendar days. |
| P2-02 | Authentication | Verify Argon2 off the event loop. Store a short-lived signed user ID in an HttpOnly Strict cookie and reload active account and role per request. | Avoid stale role claims. Logout clears the cookie. Copied tokens expire independently. |
| P2-03 | Request protection | Require a custom header for both POSTs and restrict browser origins to the configured frontend. Omit input values from validation errors. | Browser cross-origin requests require a successful preflight. Credentials stay out of error responses. |
| P2-04 | Authorization | Apply assignment conditions in SQL and eager-load both participants. Use a separate count and ordered page query. | No per-row queries. Inaccessible and missing records share a 404. Keep queries in services without a CRUD layer. |
| P2-05 | Fixtures and tests | Generate local demo credentials, use stable synthetic IDs and refresh relative dates. Exercise API tests in a rolled-back schema. | Repeatable demos without committed passwords or changes to demo records from tests. The requested scope ends at APIs. |

## Phase 1 and 2 review · 2026-12-23

- R-01 — Reject null characters in email and search before PostgreSQL and reject blank name searches. Both null cases previously returned 500. Hide settings inputs in validation errors and enforce the login length limit on demo passwords.
- R-02 — Load only needed participant fields for visits and defer password hashes on authenticated reads. Preserve assignment filters, eager loading and response shapes.
- R-03 — Remove the static button variant wrapper and redundant placeholders. Retain the explicitly requested service contracts and directory structure. Test rollback and repeat seeding in disposable PostgreSQL to preserve local data.

## Phase 3 — Login and doctor dashboard · 2026-12-23

- P3-01 — The user assigned Phase 3 to the doctor portal and Phase 4 to the patient portal. This supersedes the original proposed sequence. Preserve the system status page at /status.
- P3-02 — Use the existing HttpOnly cookie, CSRF header and current-user API. Development shortcuts fill the email only to keep the password out of browser bundles. Route by the server-provided role and scope cached visits and patient records to the signed-in account.
- P3-03 — Calculate summary cards with a single doctor-scoped aggregate independent of table pagination. Count scheduled visits after today as upcoming. Use the configured clinic timezone for calendar days and times.
- P3-04 — Opt in to age and gender on doctor lists to avoid one request per patient. Preserve the existing default response. Load the selected patient's profile on demand.

## Phase 4 — Patient portal and waiting room · 2026-12-23

- P4-01 — Reuse paginated, owner-scoped visits with an active-only filter. Select patient09 for the shortcut because patient01 has a completed visit. Skip existing rooms when refreshing seed appointments.
- P4-02 — Lock the appointment on changes and reuse one unique consultation UUID. Explicit leave resets the appointment to scheduled and retains the room and its event history. Require actual check-in before enabling Start.
- P4-03 — Append strict boolean decisions under the authenticated account. A patient who explicitly leaves withdraws any grant. Resolve latest decisions on the server and keep Start independent of permission.
- P4-04 — Use separate browser device requests for partial permissions, a local Web Audio meter and track cleanup. Use three-second room and five-second doctor polling pending signaling. No media transport.
- P4-05 — Run the state-changing two-browser test against a disposable stack to keep local demo visits available. Use synthetic Chromium devices and simulate permission denial.

## Phase 5 — One-to-one calls · 2026-12-23

- P5-01 — Reuse the /api cookie path, exact configured origin and existing assignment query. Keep one WebSocket per role per room in one FastAPI process. A new pairing ID invalidates stale signals after reconnection.
- P5-02 — The doctor offers, the patient answers and browsers buffer early ICE candidates. Pass optional ICE server configuration at authenticated connection time. Keep media on WebRTC and keep the microphone track separate for later work.
- P5-03 — Preserve device settings from preview to call. Patient departure is reversible. Only doctor termination completes the appointment, ends the consultation and closes both participant connections. Clinical approval remains separate for Phase 11.
- P5-04 — Test browser media using synthetic devices and inbound RTP statistics in two isolated contexts against a disposable database. No calls are made to real users.

## Phase 1–5 quality review · 2026-12-23

- A-01 — Include the filtered count in each page query using a window function. Count separately only for an empty later page so existing pagination totals survive. Select the consultation ID alone for lists and reuse the consultation join for room status.
- A-02 — Use one authentication dependency and the existing assignment predicate for HTTP and signaling. Check active signaling membership without loading room details. Reuse the latest decisions query when a patient leaves.
- A-03 — Clear cached room data on 403/404 and unmount media. Keep temporary network failures recoverable. Invalidate dashboard data without immediately refetching views being left.

## Phase 6 · 2026-12-23

- P6-01 — Reuse the local WebRTC track. Let Web Audio resample and use an AudioWorklet for mono PCM framing. Anchor sample offsets to server consultation time.
- P6-02 — Keep binary ingestion separate from signaling. Require matching authenticated sessions, the current pair, an enabled microphone and joint consent. Audio failure leaves WebRTC independent.
- P6-03 — Bound each volatile Redis stream to 30 seconds of audio with a 60-second idle expiry. Use atomic writer checks and the existing withdrawal history to invalidate work across regrants without schema changes. Keep accepted frames briefly on normal end.

## Phase 7 · 2026-12-23

- P7-01 — Install Faster-Whisper and NumPy in a locked worker dependency group. Use the bundled Silero ONNX model and a cached multilingual model. Keep inference outside the API process. Use one decoder with four CPU threads and a single greedy pass to bound retry latency.
- P7-02 — Segment each authenticated speaker separately, preserving leading context. A silence threshold, duration cap or idle input flushes speech. Recheck identity and consent under the appointment lock before every write.
- P7-03 — Use the assigned user ID for speaker identity, per-speaker sequences for uniqueness and capture time for display. Retain finalized text after withdrawal. Publish committed rows via Redis Pub/Sub and recover via a doctor-only history request.
- P7-04 — Isolate test streams on Redis database 15 and run real speech checks only when requested. Record timing, role and aggregate recognition checks without raw content.

## Phase 8 · 2026-12-23

- P8-01 — Store one JSONB document per consultation. Use typed rows for repeatable information, including prescriptions. Distinguish absent fields, deliberate clears, denials and uncertainty. Manual entries and clears are locked against future automation.
- P8-02 — Reuse the assigned-doctor access check and CSRF controls. Validate transcript references within the consultation. Keep approval metadata server-owned and expose only draft writes.
- P8-03 — Create on first valid edit and replace content with a version-checked update. Serialize saves after a 650 ms debounce. Conflicts preserve local work and require explicit reload instead of automatic merging.
- P8-04 — Load the editor on demand and keep it mounted across tabs. Avoid browser persistence of clinical content. Warn before discarding pending edits. Manual documentation works independently of audio consent.

## Phase 1–8 quality audit · 2026-12-23

- A-04 — Reuse the appointment ownership predicate and project only consultation status for doctor access checks. Count matching transcript evidence IDs in PostgreSQL using one UUID array parameter.
- A-05 — Check the existing consultation, speaker and start-time key before decoding replayed speech. Keep the consent and uniqueness checks at commit. Restrict Redis discovery to streams and ignore malformed stream names.
- A-06 — Isolate the clinical form subscription from its provider. Reuse the section rendering when validation stays clear and leave individual controls subscribed to their own values. Cancel pending transcript history requests on socket loss as well as unmount.

## Phase 8.1 · 2026-12-23

- P8.1-01 — Keep the verified worklet PCM format, Redis streams and speaker attribution. Request browser processing on the original local track. Inspect only non-identifying audio processing settings.
- P8.1-02 — Replace multilingual auto decoding with English small.en, beam width five, zero temperature, repetition controls and transcription mode. Use one Silero segmentation stage with a bounded adaptive energy floor, a 350 ms speech minimum and a 160 ms high-confidence exception for short answers.
- P8.1-03 — A quiet synthetic phrase lost a keyword at the original amplitude. Restrict gain to already gated quiet segments and cap amplification at four times. Include unusually high token rate as corroborating evidence after a non-English test produced low-confidence, fragmented English text.
- P8.1-04 — Reject bad text before storage and publication. Reuse the existing short-lived status channel for Unclear speech and preserve consent, manual notes and normal call behavior.

## Phase 9 · 2026-12-23

- P9-01 — Use the asynchronous OpenAI SDK with Groq structured output by default. Keep credentials backend-only and separate alternative provider keys. Limit retries and total time.
- P9-02 — Require active mutual consent. Release the database connection during inference. Check authorization, withdrawal events and version again before saving. Use a temporary Redis marker keyed by model and segment IDs to suppress rapid duplicates.
- P9-03 — Require exact textual support, speaker checks and medication linkage. Reject unverified responses atomically. Store the subject of a denial in its warning because DENIED values must be empty. Keep edited rows intact when generated rows change order.
- P9-04 — Reuse manual draft storage and concurrency checks. Accept unchanged generated fields on autosave and protect edits. Use explicit requests only. Keep live provider evaluation separate from mocked automated tests.

### Phase 9 provider fallback

- Use a separate backend-only NVIDIA credential and the NVIDIA hosted endpoint. Switch once on Groq HTTP 429 with a shared deadline. Recheck consultation access and consent before disclosure. Apply the same Pydantic and evidence checks to both providers.

## Phase 10 · 2026-12-23

- P10-01 — Run a three-second scheduler in the existing single-process API. The append-only finalized segment count identifies a snapshot. Persist generation attempts, changed paths, version and final completeness in PostgreSQL. Coalesce work by reading the latest snapshot when the room is free.
- P10-02 — Use 50 new words and 120 seconds by default, with four intermediate attempts. Demonstrations use 10 words and 15 seconds. A Redis sliding window reserves requests and conservative token estimates across consultations per provider. Manual and final requests share the limits.
- P10-03 — Merge by field and normalized row subject. Retain omitted facts, combine evidence, keep protected values and flag disagreements. Reject changed transcript snapshots and stale versions. Use the existing authenticated transcript socket for notifications and recover from saved state on reconnect.
- P10-04 — Ask both worklets to finish their partial frame with zero padding. Wait up to one second for client acknowledgements and up to 15 seconds by default for worker checkpoints. Record gaps, unclear audio and missing acknowledgements. Keep final review editable and approval out of scope.

## Phase 11 · 2026-12-23

- P11-01 — Separate call termination from appointment completion using UNDER_REVIEW. Restore existing ended visits without approval to the review queue. Keep unrelated historical appointments unchanged.
- P11-02 — Reuse the clinical form and transcript in a dedicated split-screen route. Search the finalized transcript locally. Display actual consultation duration and a visible-page timer for the current review session.
- P11-03 — Require saved-version field actions. Treat all verification warnings as blocking until resolved. Require verification for populated priority fields only. Retain AI citations after verification and protect rejected fields against replacement.
- P11-04 — Store immutable snapshots for successful AI drafts, explicit doctor checkpoints and approval. AI snapshots have a null actor. Doctor checkpoints and approval record the authenticated doctor. Autosaves only advance the current version.
- P11-05 — Serialize approval with appointment and document locks. Complete the appointment and approve in one transaction. Expose a separate patient summary containing only public values, information states and the approval time.

## Focused audit after Phase 11 · 2026-12-23

- Reuse the existing pre-fallback authorization check for retries after backoff. Check the document version before resending synthetic transcript data. Keep the version guard at commit for edits made during inference.
- Remember only the finalized segment count of active rooms below the next drafting threshold. The transcript is append-only. A new revision or queued final job bypasses this skip. Recover interrupted jobs inside the scheduler retry loop.
- Read the latest successful and latest other generation for status. Avoid loading the full run history for this response. Share clinical field traversal in the document service so doctor review does not depend on inference.
- Match each saved row at most once when validating protected autosave metadata. Keep the authenticated review actions and explicit confirmation requirement.
- Stabilize the clinical editor and review controls across unrelated transcript updates. Remove repeated microphone diagnostic output and clear the processor error handler during teardown.
- Keep the project’s required service contracts and installed dependencies. Starlette’s test client imports httpx2 and the OpenAI SDK uses httpx.

## Phase 12 · 2026-12-23

- Use actual consultation timestamps for ordering, duration and date filters. Include unfinished documentation in the assigned doctor's history so review can resume. Limit patient history to completed, approved visits.
- Share the approved public summary between JSON and PDF. Generate PDFs in memory off the event loop with ReportLab. Use current profile information and the configured fictional hospital name. No new storage or schema changes.
- Use pypdf only in development to inspect PDF pages, including text exclusion and watermarks.

## Draft rate-limit follow-up · 2026-12-23

- Reconcile successful responses against reported token usage in Redis. Preserve the original rolling window, count failed attempts and retain estimates when usage is unknown.
- Allow local Groq budget exhaustion to trigger the existing guarded NVIDIA fallback. Retain per-provider caps, the shared deadline, consent checks and clinical validation. Log failure categories without prompts, provider response bodies or credentials.

## Clinical auto-fill smoke test · 2026-12-23

- Keep real-provider testing opt-in and development-only. Use a fresh ended synthetic consultation and an outer transaction so failed checks roll back without touching existing visits. Keep successful records under review for inspection.
- Verify literal vital readings before stripping display suffixes. Map explicit temperature units to the form's F/C representation and reject conflicting units. Ask for durations and numeric-only vital fields in the extraction prompt. Preserve all evidence and speaker checks.

## English CPU transcription · 2026-12-24

- Use medium.en, CPU int8, six inference threads and one CTranslate2 worker. Expose decoding temperature and retain English-only transcription with previous-text conditioning disabled.
- Keep Silero as the single segmentation pass. Use the requested longer pause and leading context, retain the short-reply rule and keep the existing 200 ms PCM framing and authenticated per-speaker streams.
- Keep weights in the existing whisper-cache volume. Benchmark both models with identical settings and synthetic inputs, independently of the LLM.
- Raise the bounded Redis queue from 150 to 300 frames per participant. A 25-second segment and an observed 7–9 seconds of CPU decoding can exceed the old queue before acknowledgment. The 60-second expiry, consent purge and sequence checks stay in place.
- A Hindi-only control produced low-scoring, heavily fragmented transliteration with medium.en. Reject that combination for longer nonnumeric text while retaining short, numeric and high-scoring speech. This remains a heuristic.

## Isolated consultations and partial drafts · 2026-12-24

- Keep reconnects distinct from fresh visits. A doctor confirms ending the active room and scheduling a separate visit under the same appointment lock. The existing waiting-room path creates the new UUID. No transcript copying, timer reset on reconnect or counter reuse.
- Check each proposed fact against its schema and cited evidence. Keep linked temperature and medication data together. Save only allowlisted field or section identifiers for skipped information on the draft run. Do not persist rejected output or expose it in summaries.
- Normalize matching numeric blood pressure pairs in the comparison and document only. Keep the original evidence unchanged.
- Leave the fixed medical vocabulary prompt off by default. It improved one test name but also produced an incorrect medical term in a synthetic accent proxy. No automatic spelling corrections or new dependencies.

## Narrative clinical notes

- Reuse the document and revision JSONB columns. Read older content through a compatibility mapping and retain the original on write so private notes never enter patient-facing Comments.
- Keep one evidence list and review state per narrative. Ask for complete changed narratives with prior references. Protect the entire field after a manual edit to avoid overwriting a doctor's wording.
- Check evidence against relevant statements within a segment. One provisional diagnosis can share a turn with a definite test order. Reject unsupported details independently of the other fields.
- Use one confirmation listing all populated, unverified safety-critical fields. Comments can contain allergies or medications, so it is included. Resolve warnings separately.

## Independent evidence checks

- Each changed field now carries a list of independently cited facts in a single provider request. Validate each before building the existing narrative, combining references and warnings for the existing doctor interface.
- Treat question text as context. A question-only citation can be repaired with the immediate patient answer when the answer independently supports the claim. Flag unclear responses for review.
- Normalize equivalent quantities and terminology locally. Restore an unambiguous omitted temperature with timing and a review flag. Flag other numeric gaps without inventing values or units.
- Keep protected edits, existing version checks, storage and speech processing unchanged.

## LLM observability

- Use the official Langfuse Python SDK's background exporter and consultation UUID sessions. Instrument the shared provider once per outbound attempt and retain separate validation observations. Keep the existing provider, prompts, budgets and validation decisions.
- Limit Cloud configuration to the backend and gate content on explicit opt-in in synthetic development. Send safe error categories and field names. Close observations without attaching exception bodies.
- Tests use the SDK with an in-memory exporter. No local Langfuse services are required.
