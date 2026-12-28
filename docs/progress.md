# Delivery status

- [x] Phase 1 — Development foundation, locked dependencies, Compose, SQLAlchemy and Alembic setup, health probes, status UI, tests, service contracts and documentation.
- [x] Phase 2 — Database models, authentication, synthetic fixtures and read-only appointment and patient APIs.
- [x] Phase 3 — Login interface, protected routes, doctor dashboard, appointments and patient details drawer.
- [x] Phase 4 — Patient portal, waiting room, consent history and consultation workspace.
- [x] Phase 5 — Native WebRTC, authenticated signaling, call workspaces and termination.
- [x] Phase 6 — Independent, consent-gated local PCM capture and temporary Redis streams.
- [x] Phase 7 — Local transcription, doctor-only live events and history.
- [x] Phase 8 — Doctor-only structured manual clinical drafts, validation, autosave and optimistic version checks.
- [x] Phase 8.1 — English-only transcription, speech filtering and temporary unclear speech status.
- [x] Phase 9 — Doctor-triggered AI drafts, evidence validation, protected edits and retry UI.
- [x] Phase 10 — Progressive drafting, evidence navigation, transcript drain and final draft review.
- [x] Phase 11 — Doctor review, evidence search, explicit verification and approval, revision snapshots and patient-facing summaries.
- [x] Phase 12 — Consultation history and downloadable approved summaries.
- [ ] Later milestone — Productivity analytics.

## Phase 1 verification · 2026-12-23

- [x] Built and started all four Compose services on Linux. Confirmed API liveness and PostgreSQL and Redis readiness.
- [x] Ran Alembic upgrade and schema check. No pending changes.
- [x] Passed 3 Pytest, 2 Vitest and 1 Playwright test, including browser recovery after a simulated outage.
- [x] Passed TypeScript and Vite production build. npm reported zero vulnerabilities.
- [x] Added the [decision log](decision.md) and ongoing documentation instructions.

macOS setup is documented but unverified.

## Phase 2 verification · 2026-12-23

- [x] Applied Alembic 094ab590e905. Schema check passed. Seed ran twice, yielding 22 users, 2 doctors, 20 patients and 20 appointments.
- [x] Implemented six endpoints with cookie authentication, CSRF checks, role and assignment scoping, filtering and pagination. Verified all six live with both doctors and patient01.
- [x] Passed 11 backend tests, Ruff lint and format checks, 2 Vitest tests, TypeScript and production build. Playwright failed during API restart and passed on rerun after readiness.
- [x] Updated setup, credentials, API examples and [decisions P2-01 through P2-05](decision.md).

The Phase 2 request covers APIs only. The login and doctor dashboard were subsequently delivered in Phase 3. No consultation lifecycle or WebSockets implemented.

## Phase 1 and 2 review · 2026-12-23

- [x] Baseline passed 11 Pytest, 2 Vitest and 1 Playwright tests. After [review fixes](decision.md), 13 Pytest, 2 Vitest and 1 Playwright passed. Ruff lint and format, TypeScript and Vite build passed.
- [x] Rebuilt Compose, verified health and exercised all six live API routes with two doctors and two patients. Pytest also passed with secure cookies, an alternate frontend port and America/New_York.
- [x] Tested fresh upgrade, downgrade to base, re-upgrade and schema consistency in disposable PostgreSQL. Both seed runs produced identical appointment IDs and counts of 22 users, 2 doctors, 20 patients and 20 visits. Production-mode seeding refused.
- [x] Review completed before Phase 3 began.

## Phase 3 verification · 2026-12-23

- [x] Implemented role-aware login, logout, session restoration, doctor navigation and a minimal authenticated patient landing page. Preserved health UI at /status.
- [x] Connected summary, doctor list demographics, filters, search, pagination and patient details to authorized APIs. See [P3 decisions](decision.md).
- [x] Verified 14 Pytest, 2 Vitest and 3 Chromium Playwright tests. Ruff checks, TypeScript and Vite build passed. Browser checks covered invalid and successful sign-in, session reload, patient redirect, filtering, pagination, drawer, logout and tablet table width.
- [x] Rebuilt and started the local stack. Phase 4 has not started.

## Phase 4 verification · 2026-12-23

- [x] Applied Alembic 3cfb5d2e5ff5. Verified downgrade, upgrade and schema consistency on disposable PostgreSQL.
- [x] Patient appointment list, local device preview, consent, check-in, checkout, doctor start and shared workspace are integrated. See [P4 decisions](decision.md).
- [x] Passed 16 Pytest, 2 Vitest and 4 Playwright tests, including the separate opt-in two-browser run. Ruff, TypeScript and Vite build passed.
- [x] Verified permission denial, simulated camera and microphone controls, camera cleanup, repeat room UUID, independent decisions, start without consent and withdrawal. Re-seeding preserved IN_PROGRESS and six consent events.
- [ ] Physical devices remain unverified. No media transmission, transcription, WebSocket signaling or consultation end flow in this phase.

## Phase 5 verification · 2026-12-23

- [x] Added the authenticated room WebSocket, doctor-only end action, configurable ICE servers, doctor and patient call layouts and local microphone access. See [Phase 5 decisions](decision.md).
- [x] Passed 17 Pytest, 2 Vitest and 4 Playwright tests including the isolated call test. Ruff lint and format, Alembic check, TypeScript, Vite production build and Compose readiness passed.
- [x] Two Chromium contexts with synthetic devices received nonzero audio energy and decoded remote frames in both directions. Verified waiting-room toggle continuity, forced signaling reconnect while muted, leave and rejoin, termination, and closed tracks, sockets and peer connections.
- [x] Disposable stack recorded COMPLETED and ENDED with all six consent events preserved. The local demo appointment for patient09 remains scheduled.
- [ ] Physical devices, cross-network HTTPS and external TURN relay behavior remain unverified. No recording, transcription or clinical approval implemented.

## Phase 1–5 quality review · 2026-12-23

- [x] Baseline passed 17 Pytest, 2 Vitest and 4 Chromium Playwright tests. After [audit changes](decision.md), 18 Pytest, 2 Vitest and 4 Playwright passed. The room test uses synthetic media and a disposable Compose stack.
- [x] Verified revoked room access releases devices, retry restores the preview, and media, reconnect and termination still work. Added SQL query budget and out-of-range pagination checks.
- [x] Measured populated appointment pages at two SQL reads including authentication, down from three. No production-scale latency benchmark. Ruff lint and formatting, strict TypeScript unused checks, Vite build and Alembic consistency passed.

## Phase 6 verification · 2026-12-23

- [x] Passed 21 Pytest, 2 Vitest and 5 Playwright tests. Verified separate synthetic PCM streams, malformed frames, duplicate and missing sequences, queue limits, expiry, consent withdrawal, stale result rejection and normal end retention.
- [x] Verified stereo conversion from 44.1 and 48 kHz and a two-context Chromium call with synthetic devices, mute, regrant, reconnect and cleanup on a disposable Compose stack.
- [x] Passed Ruff lint and format checks, Alembic schema check, TypeScript including unused symbols and Vite build. Verified Redis persistence and slow logging disabled and /data on tmpfs.
Speech recognition was deferred to Phase 7. Physical devices and remote networks were outside this test run.

## Phase 7 verification

2026-12-23 · Applied migration 425336effa26. PostgreSQL and Redis readiness, worker heartbeat, Compose validation, dependency lock check, Alembic check, Ruff, strict TypeScript and production build passed. Passed 25 Pytest, 2 Vitest and 5 Playwright tests including opt-in eSpeak NG synthesis. A two-context Chromium test verified that synthetic PCM delivered over the authenticated socket produced visible doctor transcript text with the Docker worker. That 3.6 s input took 3.416 s to decode.

The host benchmark used an Intel Core Ultra 7 255U, four inference threads, small multilingual INT8 and auto language. It streamed overlapping synthetic voices in real time. Latency below measures detected speech end to database insertion, including silence and queueing. Model startup and UI rendering are excluded.

| Speaker | Capture start | Input including padding | Decode | End to insert |
| --- | ---: | ---: | ---: | ---: |
| Doctor, English | 0 ms | 3.4 s | 3.267 s | 4.216 s |
| Patient, Hindi | 400 ms | 3.4 s | 3.227 s | 7.566 s |

Both speakers were correctly attributed and ordered. A separate test covered reverse arrival and tied timestamps. Combined decoding processed 6.8 s of audio in 6.494 s (1.05× real time). Overlapping speakers queue on this CPU. The English keyword matched. Auto mode missed Devanagari on the short Hindi sample and on a 4.605 s mixed sample (3.886 s inference, English keyword matched). Explicit hi produced Devanagari but missed the English keyword. These are smoke checks on synthetic samples, not an accuracy estimate. GPU execution and physical devices remain unverified.

## Phase 8 verification · 2026-12-23

- Applied migration 98c2f547fa21 and confirmed Alembic detected no pending changes. All five Compose services running. API readiness, worker heartbeat and frontend response verified.
- Passed 26 Pytest, 2 Vitest and 6 Playwright tests, including real synthetic speech. Ruff lint and format, strict TypeScript with unused checks and the Vite production build passed.
- Verified all 13 sections render without transcription consent, repeated complaints, uncertainty state, debouncing, tab switching, refresh recovery, inline validation, failed-save retry and stale-version recovery. API tests covered ownership, CSRF, private notes, field protection, duplicate creation, invalid references and disallowed approval changes.
- Only saved drafts survive refresh. Version conflicts require manual reconciliation. No LLM or approval workflow was added.

## Phase 1–8 quality audit · 2026-12-23

- Baseline passed 26 Pytest, 2 Vitest and 6 Playwright tests. Final full run passed 29 Pytest, 2 Vitest and 6 Playwright tests with synthetic speech. Ruff, strict TypeScript, production build, Alembic schema and Compose checks passed.
- Compared compiled doctor access queries before and after. Selected columns fell from 21 to 1 and joins from 5 to 1. The access check still uses the same assignment predicate. No endpoint latency benchmark was performed.
- Added regression coverage for cross-consultation transcript evidence, replayed audio, invalid Redis stream keys and edits arriving during a draft save. Removed obsolete placeholders from the populated workers and features directories. Retained required service protocols and dependency lockfiles.
- An intermediate alternate-port browser run timed out on patient login and status. Both passed in the clean full run. The prototype still uses one signaling process and a serial speech worker. No LLM calls are implemented.

## Phase 8.1 verification

2026-12-23 · Verified Faster-Whisper 1.2.1 accepted all requested options. Rebuilt the backend, worker and frontend. Confirmed the running worker uses small.en, en, beam 5, VAD threshold 0.65 and log probability threshold −1.0. API readiness, worker heartbeat, Compose validation, Alembic, Ruff, TypeScript and Vite build passed. Final results were 55 Pytest, 2 Vitest and 6 Playwright tests.

- Baseline and updated pipelines both rejected the synthetic silence, fan, typing and 80 ms noise burst fixtures. The live microphone problem was not reproduced on these inputs. No PCM corruption or duplicated frames were observed. Chromium verified stereo resampling at 44.1 and 48 kHz, signed PCM amplitude and sequence timing. Both synthetic microphone tracks reported all three processing options active.
- With real small.en inference, short response checks passed for Yes, No, Okay, Three days and No allergies. The quiet phrase at 4% amplitude recovered the headache keyword after bounded gain. The medication sample included metformin, 500, milligrams and twice daily in a keyword check. A Hindi-voice phonetic English proxy preserved the duration but missed the fever keyword. The Hindi-language sample was rejected by the combined quality gate. Synthetic checks do not establish accuracy for real accents or general language identification.
- Invalid repeat, script and uncertainty tests verified rejection, temporary doctor status and empty finalized history. Video calling, independent speaker attribution, consent and manual notes passed. No physical microphone, GPU or real patient testing was performed.

Intel Core Ultra 7 255U, CPU INT8, four inference threads. In a paired single-phrase run, decoding the same 3.6 s English clip took 3.093 s before and 1.740 s after tuning. The Docker browser run took 1.726 s to decode that clip. The final overlapping stream run measured the following times, excluding startup and UI rendering.

| Speaker | Audio with padding | Inference | Detected speech end to database insert |
| --- | ---: | ---: | ---: |
| Patient | 3.0 s | 2.191 s | 3.097 s |
| Doctor | 3.4 s | 3.591 s | 6.427 s |

Both speakers were correctly identified and restored in capture order despite reversed completion. One serial decoder can still delay overlapping speech. These individual samples illustrate variability and are not latency guarantees.

## Phase 9 verification · 2026-12-23

- Passed 75 backend tests including local synthetic speech and mocked drafting. After tightening same-row validation on autosave, reran 22 drafting and document tests successfully.
- Passed 2 Vitest and 6 Playwright tests including mocked generation failure, retry, AI labels and warnings. TypeScript, Vite build, Ruff checks and formatting passed.
- Alembic reported no schema changes. Rebuilt and started backend and frontend. Confirmed PostgreSQL, Redis and local speech worker readiness.
- No live LLM calls. Model accuracy, latency and real provider limits remain unevaluated. Quote matching can reject paraphrases and cannot prove clinical meaning. Human verification remains required.

- Implemented Groq HTTP 429 fallback to NVIDIA Nemotron. All 25 focused drafting and API tests passed with mocked inference, including withdrawal before fallback. Live provider acceptance remains untested.

## Phase 10 verification · 2026-12-23

- Alembic revision 4c15f7046547 applied. Schema check, Ruff, TypeScript and production build passed.
- 84 backend tests passed, including local Faster-Whisper with synthetic speech, late utterance flush, consent, account budgets, stale generation, field protection, conflicts and request coalescing.
- 2 Vitest tests and 6 Playwright tests passed. Two independent browser contexts exercised video, microphone controls, evidence navigation and end-of-call review. The disposable demo used a loopback OpenAI-compatible mock and generated version 1 during the visit and version 2 at the end. The no-consent case skipped inference.
- Rebuilt and started the application. PostgreSQL, Redis and the transcription worker reported ready. Real LLM output quality and provider quotas were not tested.

## Phase 11 verification · 2026-12-23

- Applied migration 3effd38024ab and verified Alembic head, schema parity, Ruff checks and formatting. Rebuilt all application containers. PostgreSQL, Redis and the local worker reported ready.
- 85 backend tests passed, including ownership, explicit confirmation, pending and stale versions, unresolved warnings, verification after edits, significant revisions, approved immutability and summary privacy.
- 2 Vitest and 6 Playwright tests passed. TypeScript and the production build passed. A disposable two-browser session with synthetic speech and a loopback mock LLM exercised evidence search, acceptance, verification, save and resume, approval, read-only notes and patient access.
- The session timer resets when review is reopened. No live LLM evaluation was performed.

## Focused audit after Phase 11 · 2026-12-23

- Baseline passed 85 Pytest, 2 Vitest and 6 Playwright tests. After the changes, 87 Pytest, 2 Vitest and 6 Playwright tests passed. An additional targeted rerun passed after extending the concurrent-edit and status assertions.
- Ruff, formatting, TypeScript with unused checks, Vite build, Alembic schema comparison and Compose validation passed. Browser tests used independent contexts, synthetic audio, local Faster-Whisper and a loopback mock provider.
- Covered retry authorization, duplicate protected rows, scheduler startup recovery and unchanged short revisions. No API, schema or dependency changes. Live provider behavior, physical devices and production-scale performance were outside these checks.

## Phase 12 verification · 2026-12-23

- Added consultation history, assigned record access, patient follow-up display and approved ReportLab PDF downloads. No schema changes.
- All 87 backend tests passed, including expanded approval coverage for both roles, cross-account denials, unapproved documents, history filters, pagination, multi-page PDF extraction, watermarking and exclusion of private, rejected and internal content. Ruff passed.
- Both Vitest tests, TypeScript checks, production build and all six Playwright tests passed. Browser checks used a disposable database, simulated media, local speech recognition and a mock drafting provider. Both roles downloaded an approved PDF and the doctor reopened the read-only record.
- Rebuilt and restarted the backend and frontend. PostgreSQL and Redis readiness passed. An anonymous history request returned 401.

## Draft rate-limit verification · 2026-12-23

- Local Groq budget exhaustion now triggers guarded NVIDIA fallback. Reconciled token usage and clarified retry messages. The earlier 502 responses could not be attributed retrospectively.
- 90 backend tests and 2 frontend tests passed. Ruff and frontend production build passed. Provider tests used mocks. Rebuilt and restarted both services and verified API readiness and portal availability.

## Synthetic auto-fill check · 2026-12-23

- Reproduced a live-provider 502 when a temperature unit abbreviation failed literal evidence matching. Fixed unit normalization and clarified the duration and vital extraction instructions.
- Two successful development runs produced separate unapproved records. Verified 11 synthetic turns and 20 AI fields against the database and rendered Chromium controls with no discrepancies. Current medication was separate from the empty prescription. No speech capture or scheduler was used.
- 97 backend tests passed, including 38 drafting tests. Ruff checks and the backend image build passed. The running API was left intact while a consultation was marked in progress.

## Medium.en CPU verification

2026-12-24 · Intel Core Ultra 7 255U · 30 GB RAM · six CPU threads · one CTranslate2 worker · int8 weights with float32 computation. Offline initialization took 4.38 s. The Docker worker reused the named cache and reached ready.

- Compared 12 identical synthetic clips with the same settings before the additional weak-decode filter. Including silence and context, the 40.8 s of decoder input took 34.12 s with small.en and 94.55 s with medium.en. Mean medium.en CPU use was 5.41 logical cores during decoding, peak process RSS about 2.12 GiB. Short clips took 7.33–8.86 s each.
- A separate 16.24 s synthetic medical passage stayed in one segment and decoded in 11.82 s (14.42 s on repeat). Checks found fever, headache, dry cough, diabetes, metformin, 500 mg, twice daily, penicillin and the pressure numbers 120 and 80. Short answers passed. Both models misheard fever in the Hindi-voice phonetic proxy. No real accent or physical microphone accuracy claim.
- During simultaneous speech the patient and doctor segments reached PostgreSQL 10.38 s and 18.09 s after their respective speech ends. Speech is serialized. The second delay can exceed the existing 15-second final drafting wait. Check for incomplete transcription during review. Sustained overload can still exhaust bounded queues.
- 100 backend tests passed with real local inference. Both frontend unit tests and Ruff passed. Frame tests covered stereo resampling, sequence order, a one-second pause, the 25-second boundary and tail flush.
- All six Playwright checks passed in an isolated stack with simulated media, the cached medium.en worker and a local mock drafting provider. Updated the stale rate-limit message assertion. Live transcription, evidence, auto-fill, review and downloads passed.

## Consultation isolation and partial drafting · 2026-12-24

- Added doctor-confirmed fresh visits, preserved reconnects and old records, and verified new consent, empty transcripts, idle drafting and independent document state. Migrated to 84eb6f131010 and restarted the backend, frontend and worker. Health and Alembic checks passed.
- Verified partial extraction, preserved evidence and normalized blood pressure. The full backend run passed 115 tests including local inference. After adding the dimensions safeguard, 114 passed and the two opt-in inference tests were skipped on the final fast run. Ruff, frontend build, two frontend tests and seven Playwright checks passed. The browser suite used real local speech recognition and a mock LLM.
- A/B tested nine synthetic clips on medium.en. The optional vocabulary hint fixed C-reactive protein, preserved numeric dose and blood pressure content, and changed an incorrect “gamer” to an incorrect “femur” in the phonetic accent proxy. Both configurations rejected the Hindi-only control. Left the prompt off. No physical microphone or real accent evaluation.

## Mixed-quality speech and form evidence · 2026-12-24

- Kept medium.en CPU INT8. Direct decoding of silence bypassing VAD produced a lab term with a vocabulary list and echoed a neutral hint. Switched to neutral consultation context, filtered prompt echoes and added a constant-signal guard. Preserved reliable decoded parts with visible gaps.
- Increased browser congestion tolerance to two seconds and the final worker wait to 35 seconds. Form checks now isolate statements and require linked temperature evidence. Doctor edits and prescription checks remain protected.
- Backend tests passed 121 with two opt-in speech tests skipped. Ruff, both frontend tests and the production build passed. Rebuilt and restarted the three app services. The worker reported ready. No live provider or microphone accuracy comparison was run.

## Seven-field clinical notes

- Replaced the section and row editor with seven expanding narratives, compact evidence controls and one Review and Confirm action. Preserved autosave, edit protection, version checks, explicit critical verification and warning resolution.
- Updated extraction, progressive merging, summaries and PDF generation. Read all five existing legacy documents and generated both approved PDFs without rewriting the records.
- Initial provider checks revealed omitted vitals, inferred units and qualification leaking across sentences. After prompt and validation changes, the real-provider synthetic test matched all five expected narratives with Prescription and Outcome empty. Verified database persistence inside a rolled-back transaction. Mocked tests covered all seven fields.
- Verified 114 backend tests including local speech inference, two frontend unit tests and seven Playwright tests with simulated media and a mocked provider. Ruff, TypeScript and the production build passed. Rebuilt and restarted the backend and frontend. Health checks passed.
- Doctor verification remains necessary. Evidence checks can reject valid paraphrases or miss semantic errors. Review-time savings have not been measured.

## Fact-level clinical validation

- Verified all 19 synthetic turns with the configured Groq model. Four expected fields populated, three remained empty and four unsupported claims were excluded. The transaction rolled back after the persistence check. See [synthetic comparison](clinical-validation.md).
- Backend tests passed 115 with two opt-in speech tests skipped. Ruff checks and formatting passed. No frontend or speech changes.

## A1 · Admin portal · 2026-12-24

- Migrated the development database to a151c89b3001 and seeded only the new reviewer account, preserving existing visits. Use Admin at /login with admin@example.test and the local DEMO_PASSWORD. Both login and session checks disable this account outside development.
- Added /admin/overview, /admin/consultations, /admin/doctors and /admin/patients. The existing session and CSRF checks protect the admin API. Searches use request bodies to keep sensitive terms out of URLs. SQL handles aggregation, filtering, ordering and pagination.
- ADMIN grants operational access. The separate users.can_review flag defaults to false. Only admin reviewers receive patient names, demographics, visit reasons, saved transcript segments and seven read-only note fields. The admin_access table records reviewer, action, record ID and time for sensitive result rows and clinical reviews. It stores no clinical text.
- Date filters include both days in APP_TIMEZONE. Visits use actual start or scheduled start when unstarted. Consultation counts include waiting rooms. Completed means the call ended, independent of document approval. Active doctors are enabled doctors with a matching consultation. Waiting patients and cancellations come from appointments. Peak hours use actual starts.
- Average duration uses ended calls. Documentation time measures elapsed time from call end to approval, including any delay before review. Missing intervals are excluded. The portal displays saved data on request and uses no new live connections.
- Quality Assessment remains disabled. No AI evaluation was added.
- Verification passed for Ruff, Alembic schema consistency, 116 backend tests (two opt-in speech tests skipped), two frontend tests and the production build. The Chromium admin test covered desktop and mobile layouts, search, filters, history, pagination, transcript search, seven read-only fields and logout. Confirmed the clinical_review audit entry in PostgreSQL.

## A2 · Evidence-backed consultation evaluation · 2026-12-24

- Applied b23c501fe013 and restarted the development API. Alembic consistency and readiness passed. New ended consultations with both consents use the existing final transcript drain and scheduler. Fixed drain checks to expect only doctor and patient audio. No historical backfill or UI changes.
- Final drafting has priority. Each evaluation attempt makes one request to the existing configured model. PostgreSQL enforces uniqueness by consultation, append-only segment count and prompt version. Interrupted processing becomes failed on restart. Empty or single-speaker transcripts remain unrated. Audio gaps allow assessment with a review warning and the same 70% verified parameter coverage threshold.
- Python checks the nine dimensions, scores, local evidence references and omission fields. It maps short references to stored segment UUIDs. Only database segments supply original quotations, speakers and timestamps. This verifies provenance. A human must still check that the explanation follows from the cited conversation.
- Coverage is assessed parameter count divided by the count excluding NOT_APPLICABLE. Below 70% there is no overall rating. The weighted mean uses only assessed weights. SQL averages include only rated, current-revision quality-v1 evaluations and omit unscored dimensions.
- POST with the existing session and CSRF header as an ADMIN with can_review. Use /api/admin/consultations/{room}/evaluation for the audited report, append /retry for a failed evaluation (202, otherwise 409), and use /api/admin/doctors/{doctor_profile_id}/evaluation for aggregates.
- Ruff and formatting passed. The default backend run passed 122 tests with 3 opt-in skips. Tests covered incomplete audio, unsupported references, context for omissions, thresholds, SQL aggregates, duplicate prevention, authorization, source retrieval and retry after failure.
- Separately ran RUN_EVALUATION_LIVE=1 .venv/bin/python -m pytest tests/test_evaluation.py -q -s from backend with synthetic text and Groq openai/gpt-oss-120b. An initial burst hit HTTP 429. A subsequent check exposed irrelevant omission fields on direct observations. After normalizing those fields, all five live cases passed with 100% coverage of potentially applicable dimensions. Mean request latency was 3.77 seconds, excluding 35-second spacing and queue time. These are individual observations, not calibrated clinical quality measurements.

| Synthetic case | Overall / 10 | LLM seconds | Selected observation |
| --- | ---: | ---: | --- |
| Good consultation | 8.40 | 4.03 | Follow-up 9 |
| Dismissive behaviour | 5.80 | 3.52 | Empathy and professionalism 2 |
| Missing follow-up | 7.40 | 3.94 | Follow-up 3 |
| Incomplete medication explanation | 4.90 | 4.31 | Treatment 3 |
| Administrative callback without treatment | 7.75 | 3.05 | Treatment excluded, 4 assessable dimensions |

## A3 · Quality Assessment dashboard · 2026-12-24

- Migrated to c3928b908fd1. Rebuilt and restarted the development API and frontend. Readiness, Alembic consistency, Ruff, formatting, TypeScript and production build passed. No new dependencies or AI calls.
- Added reviewer-only quality KPIs, trend, distribution, doctor comparisons, parameter averages and radar profiles. Server-side filters, sorting and pagination lead to source consultations. Coverage uses rated visits divided by ended visits. Recurring feedback uses repeated wording across visits.
- Added the consultation assessment tab, timestamped evidence with adjacent turns, omission context and full transcript navigation. Review events preserve actor, time, comment and decision without changing scores. Verified audit entries for dashboard drill-downs, evaluation reads and writes.
- Seeded the optional development simulation. PostgreSQL confirmed 16 simulated visits, 15 rated, 7.51/10 average and 94% rounded coverage. No local LLM evaluations existed. See the README for source selection and simulation setup.
- 123 backend tests passed with 3 opt-in tests skipped. All 11 frontend tests and both targeted Chromium tests passed. Checked scoring, review authorization, source separation, filtering, pagination, chart clicks, low-score ordering, exact excerpts and timestamps, comments, full transcript highlighting, empty and loading states, and mobile width. Live inference and speech were outside this dashboard check.

## A1–A3 review and regression checks · 2026-12-24

- Fixed a development fixture isolation defect. A doctor saw 30 appointments instead of 18 and simulation-only assignments could grant access to unrelated patient profiles. Regression checks verify unchanged appointment and history counts, denied profile access and denied transcript access.
- Unified SQL pagination and evaluation eligibility. Removed redundant roster and clinical-record requests. Average-score links now show only rated contributors. Drawers reject mismatched evaluation IDs. Added filter validation, chart/date checks and original segment comparisons.
- Live quality-v2 requires an ended visit, both participants' consent and matching speakers. One-sided transcripts are withheld without an LLM call. Omission evidence requires two distinct turns. A blank reason invalidates that rating. Kept fixed quality-v1 simulations independent of live versions. No live backfill.
- The model sometimes dropped underscores in temporary segment labels, invalidating every citation. Switched the wire labels to seg0, seg1 and so on. Each accepted ID still maps to an original consultation segment UUID. The prompt also clarifies that ignored explicit questions create applicable opportunities.
- Ruff checks and formatting passed for 61 files. Alembic fresh upgrade and schema check passed at c3928b908fd1. TypeScript, Vite and both Docker builds passed. Local API and UI restarted and returned healthy responses. No separate frontend lint script.
- Backend with local speech enabled passed 126 tests and skipped the separately invoked provider check. Vitest passed 11 and Chromium passed 9, including two-party WebRTC, reconnect, consent withdrawal, real local speech, mocked drafting, manual editing, persistence, approval and download. Synthetic media only. Live drafting was not tested.
- The separate final live evaluation test failed on provider HTTP 429 at case five. Final count across suites is 146 passed and one failed out of 147 unique tests. The earlier seven-case quality-v1 run passed. Missing follow-up, incomplete medication explanation and administrative callback were not completed against the final prompt.
- Four real Groq responses on synthetic text were replayed through the queue into disposable PostgreSQL without further provider calls. Verified four clinic-local dates, mean 5.2525, all nine parameter averages, sample sizes and low counts against individual reports. Chromium checked every parameter link, exact speakers, times, quotations and transcript highlighting on the good example. The API scheduler was paused for this replay. Queue timing and duplicate prevention were tested independently.

| Final synthetic case | Score / 10 | Coverage | Request seconds |
| --- | ---: | ---: | ---: |
| Good | 7.85 | 9/9 | 3.73 |
| Average | 6.75 | 7/9 | 4.62 |
| Poor | 0.76 | 8/9 | 3.84 |
| One dismissive reply | 5.65 | 9/9 | 4.28 |

The single changed reply reduced empathy and professionalism from 8 to 2. The poor example's follow-up scored zero with the unanswered question and closing turn cited. Evidence provenance passed. Interpretation still needs oversight. In the good example the generated communication rationale attributed repetition of the plan to the doctor when the patient repeated it. These cases do not establish clinical validity.

## Langfuse tracing

- Added backend-only configuration, manual, progressive and final draft tracing, quality evaluation, validation results and retry diagnostics.
- A real Groq run with 11 synthetic turns produced three correlated observations in the official SDK's in-memory exporter. Verified exact input, raw reply, parsed response and saved clinical fields. Partial validation produced five fields. Usage was 1,502 input and 1,728 output tokens with 5.84 seconds of inference. The synthetic transaction rolled back.
- Verified Cloud delivery via the observations API using an isolated synthetic test with content enabled. All three observations shared the consultation session. Exact prompt and 11 turns matched, the raw response matched parsed input, and replay matched validated output. Groq used 2,689 tokens in 6.629 seconds. Validation was partial for Comments and Other Rx. The running backend remains metadata-only.

### 2026-12-28 — Synthetic consultation trial

- Admin and quality date ranges use From and To. Quality charts use the same nine labels as the parameter breakdown.
- The local Compose stack uses `mediscribe_trials` in the existing PostgreSQL volume. The original `mediscribe` database still holds all 100 appointments. To switch back, set `POSTGRES_DB=mediscribe` in the root .env and run `docker compose up -d --no-deps backend worker`. Switching names preserves both databases. Removing the volume would remove both.
- The trial database started with the schema, migration version, user accounts and profiles only. The ten synthetic conversations live in `backend/app/trial_cases.txt`. Each starts with minutes and topic, followed by alternating turns beginning with the doctor. Speech recognition was excluded.
- `cd backend && uv run python -m app.run_trials` requires an empty development trial database and calls live providers. The backend scheduler processes the queued quality jobs. The runner now spaces requests because the initial burst hit rate limits. The NVIDIA fallback returned HTTP 404. Failed provider jobs were retried separately using the application services.
- All 94 segments were saved. Nine documents are under review. All 12 saved AI fields reference segments from the same consultation. The headache case had no supported facts. The fatigue form included a negative finding but missed the main symptom. The ear complaint reflected the corrected side. These checks measure pipeline behavior, not clinical accuracy.

| Synthetic visit | Minutes | Saved fields | Assessment | Score out of 10 |
|---|---:|---|---|---:|
| Cough | 8 | comments, other_rx | COMPLETED | 7.76 |
| Back pain | 3 | complaint, other_rx | COMPLETED | 1.12 |
| Blood pressure review | 6 | follow_up | COMPLETED | 6.05 |
| Itchy rash | 9 | follow_up | COMPLETED | 8.4 |
| Poor sleep | 2 | complaint | COMPLETED | 0.87 |
| Knee injury | 7 | follow_up | COMPLETED | 7.73 |
| Digestive symptoms | 4 | comments, complaint | COMPLETED | 4.47 |
| Fatigue | 10 | complaint | COMPLETED | 8 |
| Headache | 5 | No supported facts | COMPLETED | 7.79 |
| Ear discomfort | 3 | complaint | COMPLETED | 3.06 |

### 2026-12-28 — Clinical validation replay

The active development database is now `mediscribe_validated`. The earlier results remain in `mediscribe_trials`, the original appointments in `mediscribe`, and intermediate diagnostic runs in `mediscribe_replay` and `mediscribe_validation`. Switch via POSTGRES_DB and recreate backend and worker as described above. The active database retains the same ten consultation IDs, transcripts and quality assessments.

The extraction prompt now requests short evidence IDs and separate statements. The validator maps these IDs back to consultation-specific UUIDs. It handles selected spelling equivalents, isolated denials, uncertainty, explicit side corrections and review warnings for ambiguous onset. Check Langfuse clinical_facts for prompt and response, then validate-clinical-facts for accepted fields and rejection metadata. Local development capture is enabled for synthetic inputs only by operating convention. Do not enter actual patient data.

The live replay generated 72 candidate facts. After review of the initial results, the same responses were revalidated using exact input matching to test the corrected side and sleep negation rules without extra provider calls. Validation accepted 51 clauses. Original forms had 12 populated fields across nine visits. Updated forms have 30 across ten visits, all with same-visit evidence and 12 with warnings. All are under review. Quality scores were carried over. These counts measure coverage only. Unclear medicine names, timing, and partial symptom histories still need clinician review.

### Clinical drafting and speech review
- Draft complaints in third person and display Comments and Other Rx as separate lines per fact. Preserve evidence and warn on wording differences, uncertain medication or allergy names and smoking status.
- Whisper now receives English medical vocabulary. Validate with recorded synthetic audio, including positive and negative answers, before assuming recognition improved. A transcript alone cannot recover dropped negation.
