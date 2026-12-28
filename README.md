# MediScribe AI

Phase 12 includes patient and doctor dashboards, a local waiting room, transcription consent and native one-to-one WebRTC calls with optional English-only local transcription and manual notes, progressive AI drafts, doctor approval, consultation history and downloadable patient summaries. Use synthetic data only. Only optional AI drafting needs a provider key.

## Linux and macOS

On Linux, install Docker Engine with Compose v2 or newer and start the daemon. On macOS, start Docker Desktop or a compatible local Docker runtime with Compose. Use a shell with OpenSSL installed. Run from the mediscribe-ai directory.

```sh
sh scripts/init-env.sh
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8000/health/ready
```

Run the script even for an existing Phase 1 checkout. It adds missing POSTGRES_PASSWORD, JWT_SECRET and DEMO_PASSWORD values to the ignored .env using OpenSSL and keeps existing values. Use a random JWT secret of at least 32 characters. Keep the same credentials for an existing PostgreSQL volume.

Open [the portal](http://localhost:5173) or [system status](http://localhost:5173/status) using localhost for the allowed browser origin. Refresh after startup if the API is still initializing. See [OpenAPI docs](http://localhost:8000/docs), [liveness](http://localhost:8000/health/live) and [readiness](http://localhost:8000/health/ready). Expect status ok and both checks true.

Change FRONTEND_PORT, BACKEND_PORT, POSTGRES_PORT or REDIS_PORT in .env to resolve collisions and rerun Compose. Defaults are 5173, 8000, 15432 and 16379. The browser API URL and explicit CORS origin follow these ports unless overridden by VITE_API_URL and FRONTEND_ORIGIN. Never put secrets in VITE_ variables. Database and cache ports are published on loopback for native development.

Use `docker compose logs --tail 50 backend` for startup diagnostics. Rebuild after source changes. Stop with `docker compose down` to preserve the database.

## Tests and build

Install Node.js 24 with npm and uv on the host. uv can provision Python 3.11. Leave Compose running for Alembic and Playwright. Seed the development database as described below before running the browser tests.

```sh
cd backend
uv sync --locked
uv run ruff check app tests alembic
uv run ruff format --check app tests alembic
uv run --group worker pytest -q
uv run alembic upgrade head
uv run alembic check
cd ../frontend
npm ci
npm test
npm run build
npx playwright install chromium --only-shell
npm run e2e
```

On Linux with missing browser libraries use `npx playwright install --with-deps chromium --only-shell`. The browser test requires all services healthy at the start.

## Native hot reload

After installing dependencies, stop the Compose application containers with `docker compose stop frontend backend`. Keep PostgreSQL and Redis running. In one terminal from the project root run

```sh
. ./.env
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --no-access-log --port "$BACKEND_PORT"
```

In another terminal run `cd frontend && npm run dev`. Use only trusted shell-compatible values when sourcing .env. The API container applies migrations on startup. Native runs require the Alembic command above.

See [architecture](docs/architecture.md), [milestones](docs/progress.md) and [contributor guidance](AGENTS.md).

## Development demo

Wait for readiness to return HTTP 200 before seeding or running Playwright. From the project root, with uv installed, run

```sh
(cd backend && uv sync --locked && uv run alembic upgrade head && uv run python -m app.seed)
```

For Docker-only setup, pass the demo password just to the seed process using the generated .env file.

```sh
export DEMO_PASSWORD="$(sed -n 's/^DEMO_PASSWORD=//p' .env)"
docker compose exec -T -e DEMO_PASSWORD backend python -m app.seed
unset DEMO_PASSWORD
```

The seed requires APP_ENV=development. Rerunning it updates the same synthetic schedule relative to today in APP_TIMEZONE (default Asia/Kolkata). It preserves existing account passwords. The primary doctor gets 15 visits today and 3 upcoming. The second gets 2 today. The backend tests require a running development PostgreSQL instance with permission to create a temporary schema. Test data rolls back.

### Demo credentials

| Role | Email | Password |
| --- | --- | --- |
| Admin reviewer (development only) | admin@example.test | Local DEMO_PASSWORD |
| Primary doctor | doctor1@example.test | Local DEMO_PASSWORD |
| Second doctor | doctor2@example.test | Local DEMO_PASSWORD |
| Waiting room demo | patient09@example.test | Local DEMO_PASSWORD |
| Second doctor's patient | patient20@example.test | Local DEMO_PASSWORD |

Read DEMO_PASSWORD from your local .env in a private editor. All 20 patient aliases run from patient01 through patient20. Keep .env private. In development, choose Doctor, Patient or Admin at /login to fill the demo email and enter the local password. To try the API with the generated password without printing tokens, run this in a shell from the project root.

```sh
(
  set -eu
  jar=$(mktemp)
  trap 'rm -f "$jar"' EXIT
  api=http://localhost:8000/api
  sed -n 's/^DEMO_PASSWORD=\(.*\)$/{"email":"doctor1@example.test","password":"\1"}/p' .env |
    curl -fsS -c "$jar" -H 'Content-Type: application/json' -H 'X-CSRF-Protection: 1' --data-binary @- "$api/auth/login"
  curl -fsS -b "$jar" "$api/auth/me"
  curl -fsS -b "$jar" "$api/appointments?status=WAITING&page=1&page_size=5"
  curl -fsS -b "$jar" -X POST -H 'X-CSRF-Protection: 1' "$api/auth/logout"
)
```

### API contract

- POST /api/auth/login accepts JSON email and password. GET /api/auth/me returns the active account. POST /api/auth/logout clears the browser cookie and returns 204. JWTs expire after ACCESS_TOKEN_MINUTES (default 60). Logout does not revoke a separately copied token.
- All POSTs require X-CSRF-Protection: 1. Browser clients must use the configured frontend origin and credentials: include. The cookie is HttpOnly, SameSite=Strict and scoped to /api. Set COOKIE_SECURE=true behind HTTPS. Local HTTP uses false. The Swagger page is for reference, use the example above for authenticated calls.
- GET /api/appointments accepts date (YYYY-MM-DD in APP_TIMEZONE), status (SCHEDULED, WAITING, IN_PROGRESS, UNDER_REVIEW, COMPLETED or CANCELLED), search (doctor-only patient name substring), page (starts at 1) and page_size (1–100, default 20). Returns items, total, page and page_size. Appointment timestamps are UTC.
- GET /api/appointments/{appointment_id} uses the item's id. GET /api/patients/{patient_id} uses its nested patient.id, a profile UUID. The current account id is a user UUID. Doctors see assigned visits and patients only. Patients see their own records. Inaccessible records return 404, unauthenticated reads 401 and patient name searches by patients 403.

## Doctor dashboard

After login, /doctor filters appointments to today and /doctor/appointments opens all dates. Search and status filters apply to the table. Click View details to fetch the authorized patient profile. Times use APP_TIMEZONE. GET /api/appointments/summary returns the doctor's local date, timezone, specialization, today's total, waiting and completed counts, and scheduled visits after today. Cards stay independent of table filters and pagination. GET /api/appointments accepts demographics=true for doctors to include age in years and gender with each row. The default response remains unchanged.

The status page is at /status. Patients use /patient to see their appointments. Demo shortcuts are limited to Vite development mode with APP_ENV=development. They never include the password in the frontend.

## Phase 5 localhost call walkthrough

After migration and seeding, open [the portal](http://localhost:5173/login) in two separate browser profiles, for example a normal window and a private window. Two tabs in one profile share a session cookie.

1. Sign in as doctor1@example.test. Search for Mira Kapoor on the dashboard or Appointments page.
2. In the second profile choose the Patient shortcut (patient09@example.test). Both accounts use the local DEMO_PASSWORD. Choose Join consultation. Use localhost or HTTPS for device access. Camera and microphone are local previews until the doctor starts. Use headphones to avoid feedback. You may deny either permission and still continue.
3. Each participant can accept, decline or withdraw independently. The doctor can open the linked Waiting status to decide before starting. The Start consultation button is also available directly on the doctor table after check-in. A pre-seeded WAITING label alone has no room to start.
4. To try leaving, use Leave waiting room. This returns the appointment to SCHEDULED, withdraws an active patient grant and preserves previous events. Joining again reuses the same UUID. Closing a tab stops local media but does not check the patient out.
5. The doctor can start regardless of consent. Both browser profiles open /consultation/{uuid}. The patient sees the change on the next room poll (three seconds). Doctor lists poll every five seconds. Enabled tracks are shared with the assigned participant. If the browser blocks playback, click Play call audio and video. Consent controls remain available. Joint consent enables temporary microphone queues. The doctor can follow finalized speech under Live Transcript.
6. Use Leave call as the patient and Open workspace to reconnect. Patient departure releases local devices and leaves the doctor in the workspace. The doctor can also reopen a disconnected call.
7. Choose End consultation to open the doctor's review screen and return the patient to their dashboard. Ending is final for this appointment. The consultation becomes ENDED and the appointment moves to UNDER_REVIEW. Only doctor approval completes the appointment. For a second demo use a different scheduled patient such as patient10@example.test.

The patient list uses GET /api/appointments?active_only=true for scheduled appointments from the current clinic day onward and all waiting or in-progress visits. It displays browser-local times. Reseeding preserves appointments with consultation records.

| Method | Path | Who can use it |
| --- | --- | --- |
| POST | /api/appointments/{appointment_id}/join | Assigned patient, scheduled or waiting |
| GET | /api/consultations/{uuid} | Either assigned participant |
| POST | /api/consultations/{uuid}/leave | Waiting patient |
| POST | /api/consultations/{uuid}/consent | Either participant during waiting or in progress, JSON `{"granted":true}` or `{"granted":false}` |
| POST | /api/consultations/{uuid}/start | Assigned doctor with a waiting patient |
| POST | /api/consultations/{uuid}/end | Assigned doctor during an active call |
| WebSocket | /api/consultations/{uuid}/signal | Assigned participants during an active call |
| WebSocket | /api/consultations/{uuid}/audio | Paired, unmuted participant with joint consent |

The assigned doctor can use both GET and WebSocket on `/api/consultations/{uuid}/transcript`. GET returns all finalized segments ordered by capture time. The socket sends `ready`, `status` and `segment` events. The portal refreshes history after each subscription and merges by segment ID.

Use the standard session cookie and CSRF header for HTTP writes. The server derives identity from authentication. Room responses include the appointment, room status, my_consent and both_consented. Joint permission alone does not start audio processing.

The room browser test starts and ends a consultation, so it is opt-in. Against a disposable, freshly seeded development stack, run `RUN_ROOM_TEST=1 npx playwright test e2e/room.spec.ts` in frontend. It uses separate browser contexts and Chromium synthetic media devices. The regular Pytest suite uses a rolled-back schema.

### Phase 6 microphone check

Run `docker compose up -d --build` to apply the Redis and WebSocket settings. Use synthetic voices only. During a connected call, grant consent in both windows and unmute. Development builds show the authenticated role, local activity, accepted frames, queue depth and drops for each sender. Expect about five frames per second. A full queue replaces its oldest frame after 60 seconds if the worker falls behind.

Mute one participant to stop just that feed. Withdraw either grant to close both feeds and clear both queues. The video call remains available. Regrant to start fresh. Ending normally leaves pending frames available until their inactivity timeout (60 seconds from the last write). Use a private Redis with snapshots, append-only persistence and slow logging disabled as in Compose. Do not use Redis MONITOR or capture WebSocket payloads.

Run `npx playwright test e2e/pcm.spec.ts` in frontend for synthetic conversion checks. The opt-in room test also exercises live capture and teardown. Backend audio tests require the running development Redis and PostgreSQL services.

### Phase 8.1 English transcription

Compose starts one transcription worker. The first launch downloads the public English-specific Faster-Whisper medium.en model into the whisper-cache volume. Allow time for this before testing. Confirm readiness with `docker compose exec redis redis-cli GET ms:transcription:worker`. The API readiness probe covers PostgreSQL and Redis independently. Use `docker compose logs --tail 30 worker` for timing and startup diagnostics.

With both participants connected and consenting, open **Live Transcript** as the doctor. Speak synthetic phrases, then pause. Each speaker has a separate buffer. The status shows loading, readiness, delayed processing, an unavailable model, a disconnected worker or a processing failure. Calls remain usable independently. Withdrawal drops queued audio and prevents pending writes. Previously saved transcript text stays in PostgreSQL. Normal end drains the remaining speech after the input goes idle. A prolonged outage can lose speech when the 60-second queue fills or the 60-second expiry passes.

| Variable | Default | Meaning |
| --- | --- | --- |
| WHISPER_MEDICAL_PROMPT | true | Neutral English doctor–patient context without example symptoms or drugs. |
| WHISPER_MODEL_SIZE | medium.en | English model. The old small default resolves to small.en. |
| WHISPER_DEVICE | cpu | Set cuda for a supported NVIDIA runtime |
| WHISPER_COMPUTE_TYPE | int8 | Use a supported GPU type such as float16 when appropriate |
| WHISPER_LANGUAGE | en | English only, including when an older environment still specifies auto |
| WHISPER_CPU_THREADS | 6 | CPU threads per inference worker |
| WHISPER_NUM_WORKERS | 1 | CTranslate2 workers in one model instance |
| WHISPER_TEMPERATURE | 0.0 | Decoding temperature |
| WHISPER_BEAM_SIZE | 5 | Decoder beam width |
| WHISPER_NO_SPEECH_THRESHOLD | 0.6 | High no-speech probability |
| WHISPER_LOG_PROB_THRESHOLD | -1.0 | Low average log probability |
| WHISPER_COMPRESSION_RATIO_THRESHOLD | 2.4 | Highly compressible text |
| WHISPER_MAX_TOKENS_PER_SECOND | 8 | Additional signal of unreliable decoding, assessed over at least one second |
| WHISPER_REPETITION_PENALTY | 1.1 | Discourage repetitive outputs |
| WHISPER_NO_REPEAT_NGRAM_SIZE | 3 | Block repeated three-token sequences |
| VAD_THRESHOLD | 0.50 | Minimum Silero speech probability |
| VAD_MIN_SPEECH_MS | 250 | Required voiced time for normal speech |
| VAD_SHORT_THRESHOLD | 0.9 | Higher probability for brief responses |
| VAD_SHORT_SPEECH_MS | 160 | Minimum strongly voiced time for brief responses |
| VAD_MIN_SILENCE_MS | 1200 | Pause before finalization, checked on 200 ms frames |
| MAX_SEGMENT_DURATION_SECONDS | 25 | Upper bound on audio per inference, including padding |
| VAD_SPEECH_PAD_MS | 400 | Leading context rounded to whole frames |
| VAD_MIN_RMS | 0.0005 | Minimum normalized frame energy after subtracting the mean |

Use the names above in .env. They replace the previous SPEECH_SILENCE_MS, SPEECH_MAX_SECONDS and SPEECH_PADDING_MS options. When the other services are running, apply speech changes between calls from the project root.

```sh
docker compose config -q
docker compose up -d --build --no-deps backend worker
docker compose exec -T redis redis-cli GET ms:transcription:worker
docker compose exec -T worker python -c 'from app.core.settings import settings as s; print({k:v for k,v in s.model_dump().items() if k.startswith(("whisper_", "vad_", "max_segment_"))})'
docker compose logs --tail 30 worker
```

Wait for the heartbeat to read `ready` after model loading. The named volume retains the downloaded weights across container recreation. Removing volumes with `docker compose down -v` would delete the model cache and database. Native tests use the host's separate Hugging Face cache. No database reset is needed.

Browser microphone processing is best effort. In development, inspect the browser console entry **Microphone processing** for applied echo cancellation, noise suppression, gain control, input channel count and input sample rate. Web Audio resamples to 16 kHz independently of the native input rate. Never record or log raw media for troubleshooting.

The default image runs on CPU. For GPU use a host or worker image with compatible CTranslate2, CUDA and cuDNN libraries and expose the NVIDIA device to that process. Changing the device alone cannot install the runtime. For native execution stop the Compose worker first with `docker compose stop worker`, then run `cd backend && uv run --group worker python -m app.workers.transcription`. Use a single consumer per Redis instance.

Automatic language detection and translation are disabled. The English model may hear English words in other languages or background sounds. Short utterances have significant fixed decoding overhead on CPU. A second speaker can wait for the first speaker’s inference. Check the final transcript for missing or incorrect words before approval. The browser buffers up to two seconds of outgoing audio during congestion. Unreliable speech triggers **Unclear speech**. A wholly rejected utterance saves no text. For mixed utterances, reliable parts remain visible with [unclear] marking gaps. Verify recognized speech manually. See [measured timings and limitations](docs/progress.md#mediumen-cpu-verification).

For full synthetic tests install espeak-ng on the host (Linux package espeak-ng or Homebrew espeak-ng). Use the default medium.en model. The backend exercise uses a rolled-back test schema and Redis database 15. Run the browser test only against a disposable freshly seeded stack with a ready worker as it ends a consultation.

```sh
(cd backend && RUN_SPEECH_TEST=1 uv run --group worker pytest -q -s)
(cd frontend && RUN_ROOM_TEST=1 RUN_SPEECH_TEST=1 npx playwright test e2e --workers=1)
```

### Phase 8 manual clinical notes

As the assigned doctor, start a consultation and open **Clinical Notes** beside **Live Transcript**. No transcription consent, model or AI service is required for manual entry. Use synthetic data only. The continuous editor has seven auto-expanding textareas. Write denials, uncertainty and corrections explicitly. Leave unavailable information blank.

| Field | Content |
| --- | --- |
| Complaint | Symptoms, duration, symptom-specific severity, associated symptoms and negatives |
| Diagnosis | Doctor-stated impressions with their stated level of certainty |
| Prescription | New orders only, one medicine per line |
| Follow Up | Doctor's return timing and instructions |
| Other Rx | Investigations, precautions and non-drug care |
| Comments | History, existing medications, allergies, examination and vitals |
| Outcome | Explicit disposition, referral or outcome only |

All seven fields are patient-facing after approval. Older records open with the original doctor-only notes available for reference. Previous private notes remain excluded from shared content. No database migration is required for this editor. Rebuild the backend and frontend together and refresh existing tabs.

Valid changes autosave after 650 ms of inactivity. The first save creates the draft. Switching tabs keeps the editor mounted. Wait for **All changes saved** before refreshing or ending the consultation. Invalid fields pause saving across the form. If the connection fails, retry while the editor stays open. If another session changes the document, copy any local edits before choosing **Reload latest version**. Unsaved edits live in memory and are lost if you discard them. The active consultation workspace closes on call end.

All three operations use `/api/consultations/{uuid}/document`. The assigned doctor can retrieve a draft with GET (JSON null before creation), POST `{"content":{...}}` to create it, and PUT `{"version":1,"content":{...}}` to update the supplied fields. Use a manual field with an empty value and state MISSING to clear it. Writes require the CSRF header and a started consultation. HTTP 409 indicates a conflict or invalid lifecycle state. Drafts and notes under review are editable. Only the assigned doctor can approve them.

For the manual browser test, run `RUN_ROOM_TEST=1 npx playwright test e2e/notes.spec.ts` in frontend on a disposable, freshly seeded stack. It uses the patient10 appointment, without transcription consent.

### Remote devices and ICE

The default configuration uses localhost and one Uvicorn process. For two devices, use a trusted HTTPS origin reachable from both devices. Plain HTTP on a LAN address does not provide the secure context required for camera and microphone access. An HTTPS reverse proxy can serve the frontend and route /api/ to FastAPI, including WebSocket upgrade headers. Route /health/ to the API for the status page. Keep the database and Redis private.

Set FRONTEND_ORIGIN and VITE_API_URL to the exact external HTTPS origin without a trailing slash for a same-origin deployment. Set COOKIE_SECURE=true. Rebuild the frontend for production configuration. The client derives wss from https. For localhost development retain the existing HTTP defaults. Use a single backend worker because the room registry is in memory.

ICE defaults to host candidates for local testing. Set STUN_URLS to comma-separated stun: URLs for address discovery. Networks blocking direct connectivity may require a self-hosted TURN relay. Set TURN_URL to its turn: or turns: URL and supply TURN_USERNAME and TURN_CREDENTIAL through the backend environment. The server sends these to authorized participants, so use limited-lifetime relay credentials and never a TURN server signing secret. Restart with `docker compose up -d --build` after changes. No external video SDK or paid service is required.


### Resume or start a separate consultation

On **Doctor → Appointments**, select **In progress** and clear the date filter to locate older sessions. **Resume consultation** retains the current timer, transcript, draft and generation history. A patient using **Open workspace** rejoins the same call.

For a separate session with the same patient, choose **New consultation** and confirm. This ends the previous consultation with the normal finalization and review workflow. The doctor-only request `POST /api/consultations/{id}/end?new_appointment=true` also schedules a new appointment for the same participants. The patient joins **New consultation** from their dashboard. Once the patient is waiting, the doctor selects **Start consultation**. Both participants must grant consent again for transcription. The fresh room has its own clock, transcript, document and drafting counters. Account-wide API limits remain shared.

### Phase 9 assisted documentation

For the optional free-tier Groq setup, set `GROQ_API_KEY` in the ignored root `.env` and run `docker compose up -d --build backend frontend`. The default provider is `groq` with `https://api.groq.com/openai/v1` and `openai/gpt-oss-120b`. Use a free account and observe its rate limits. For another compatible provider change `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL` and set `LLM_API_KEY`. The alternative endpoint must support chat completions with JSON object output. `LLM_TIMEOUT_SECONDS=45` caps the entire request including up to `LLM_MAX_RETRIES=2` SDK retries.

In an active synthetic consultation, both participants must consent. Wait for finalized speech and saved manual changes. As the doctor, open **Clinical Notes** and select **Generate AI Draft**. This sends the finalized transcript to the configured provider. Never speak real identifying details. Redaction is best effort. Withdrawing consent blocks new requests and discards pending results. It cannot recall text already sent.

The doctor-only CSRF-protected endpoint is `POST /api/consultations/{uuid}/document/generate?version=0`. Supply the last saved version for existing drafts. The manual button is available alongside automatic drafting. Verify every AI badge and warning against Live Transcript. Editing a generated field locks it. A request during processing or for an already drafted revision returns 425. If generation fails, retry or continue manually. Reload on a version conflict after preserving local edits.

The model receives the ordered transcript, protected field names and prior evidence mappings. It returns independently cited clauses for each changed field in a single response. The service checks speaker, quantities, polarity and context before combining supported clauses. Skipped details trigger a review notice even when other facts in that field survive. Explicit temperature readings can be recovered with a warning. Other missing measurements, doses or durations are flagged for manual review. A conflicting update retains the earlier text and adds a warning. The checks can miss errors or reject valid paraphrases. Always compare the text with the evidence.

Run `cd backend && uv run --group worker pytest tests/test_drafting.py tests/test_api.py::test_ai_draft` with PostgreSQL and Redis running. These use mocked outputs. Evaluate real model accuracy separately with fictional consultations only.

#### Optional NVIDIA fallback

With Groq as primary, setting `NVIDIA_API_KEY` in the root `.env` enables a second provider. A Groq HTTP 429 or a full local Groq rolling budget triggers an immediate consent and access check before sending the same filtered synthetic transcript to NVIDIA (`NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b`). Each new draft starts with Groq. Other errors do not trigger fallback. Leave the key empty to disable this behavior.

Each provider has its own rolling 60-second budget across consultations. Before sending, the app reserves a conservative estimate for input and maximum output. The provider's reported total token count replaces the estimate when available, preserving the original request timestamp and count. Missing usage and failed requests retain their reservation. A single oversized prompt still returns 413. If both budgets are full, wait at least one minute before retrying. Provider quotas may take longer to reset.

Both providers share the generation deadline. When fallback is enabled, the primary makes one attempt and the SDK retry budget applies to NVIDIA. The same clinical validation applies to either response. Run `docker compose up -d --build backend` after configuration changes.

### Phase 10 progressive drafting

Start or upgrade with `docker compose up -d --build backend worker frontend`. The API runs Alembic on startup. Use one API process. Open http://localhost:5173 in two separate browser sessions and follow the call instructions above. Use fictional speech only. Both participants must consent to transcription and external AI drafting.

Open **Clinical Notes** as the doctor. Drafting starts after 50 finalized words excluding simple fillers. Each subsequent automatic draft needs 50 new words and a two-minute interval. The manual button remains available for new revisions. A field count, last update time and highlights show progress. **View Evidence** opens highlighted transcript entries with speaker and capture time. Manual edits lock the field. Resolve local save errors and version conflicts before ending the call.

| Root .env setting | Default | Purpose |
| --- | --- | --- |
| DRAFT_MIN_WORDS | 50 | First and incremental finalized word threshold |
| DRAFT_INTERVAL_SECONDS | 120 | Minimum interval for subsequent automatic attempts |
| DRAFT_MAX_INTERMEDIATE | 4 | Intermediate attempt cap per consultation, including stale or failed attempts |
| DRAFT_DEMO_MODE | false | Enable shorter presentation settings |
| DRAFT_DEMO_MIN_WORDS | 10 | Demo speech threshold |
| DRAFT_DEMO_INTERVAL_SECONDS | 15 | Demo interval |
| DRAFT_FLUSH_SECONDS | 35 | Maximum wait for worker audio checkpoints |
| LLM_REQUESTS_PER_MINUTE | 6 | Shared per-provider rolling request limit |
| LLM_TOKENS_PER_MINUTE | 30000 | Shared rolling token reservation limit |
| LLM_MAX_OUTPUT_TOKENS | 4096 | Output cap per request |

To demonstrate, set `DRAFT_DEMO_MODE=true` in the root `.env` and run `docker compose up -d backend`. Set limits to match the provider accounts. The Redis guard reserves UTF-8 request bytes plus output allowance and overhead before each attempt. This conservative estimate can reject a long transcript. Quota consumed by other applications is invisible here. Redis restarts clear the local window.

**End consultation** requests the last partial audio frame from both browsers, stops capture, and queues one final attempt outside the intermediate cap. The doctor sees progress, then editable review notes at /review/{consultation UUID}. Verify flagged items and incomplete speech manually. Withdrawal or missing consent prevents final inference. If AI fails, saved notes remain available. No document is automatically approved.

For tests, use a fresh disposable stack with vendor keys cleared. The optional `RUN_DRAFT_TEST=1` room test also needs `RUN_SPEECH_TEST=1`, `RUN_ROOM_TEST=1`, a demo threshold of two words and a local OpenAI-compatible mock returning the synthetic advice “rest” with the matching doctor segment ID. Keep production credentials out of tests.

### Phase 11 review and approval

Run `docker compose up -d --build backend worker frontend` to upgrade. Alembic migration `3effd38024ab` adds revision storage and moves previously ended appointments with no approved document to **Under review**. Seeded completed appointments without a consultation stay unchanged.

1. End the call as the assigned doctor. On `/review/{consultation_id}`, search the transcript or use **View Evidence** to highlight supporting segments. The review timer counts time with this page visible during the current session.
2. Edit, add or reject text. Check evidence with the book icon and use **Resolve warning** for flagged fields. Missing information can stay blank. Editing a field resets its verification and protects the whole narrative from AI changes.
3. Wait for autosave. Choose **Save and continue later** for a review snapshot. Reopen from **Appointments → Under review → Review notes**.
4. Verify the listed safety-critical fields together, check the confirmation box and choose **Review and Confirm**. Approval is final. The appointment becomes completed, and the patient can open the approved summary from their dashboard.

All routes below are relative to `/api/consultations/{consultation_id}`. Writes require the existing session and CSRF header.

| Method and path | Access and request |
| --- | --- |
| POST `/document/review` | Assigned doctor. Send the saved version and action `verify`, `resolve`, `reject` or `snapshot`. Field actions require a path such as `comments`. |
| POST `/document/approve` | Assigned doctor. Send the saved version, `"confirmed":true` and `verified_fields` listing populated, unverified fields other than Complaint. Unverified priority fields or unresolved warnings return 422. Stale versions, pending generation and an already approved document return 409. |
| GET `/summary` | Assigned patient after approval. Excludes private notes, warning text, evidence IDs and internal metadata. |

The API stores significant document revisions for AI drafts, explicit review saves and approval. Revision history has no patient-facing endpoint.

### Phase 12 consultation history and PDFs

Run `docker compose up -d --build backend frontend` from the project directory. For local Python development run `uv sync --locked --group worker` in `backend`. No database migration is needed. Set `HOSPITAL_NAME` to a fictional facility name if desired. The default is MediScribe Demonstration Hospital.

- Doctors open [Consultation History](http://localhost:5173/doctor/history). Search by patient name, filter by consultation start date and select **View record** to resume review or inspect approved notes.
- Patients open [their dashboard](http://localhost:5173/patient) and select **View summary** to read approved details including any follow-up instructions.
- Both participants can choose **Download PDF** after approval. Complete and approve a synthetic consultation to try this. A seeded appointment alone has no approved document.

| Authenticated GET | Behavior |
| --- | --- |
| `/api/history` | Newest first. Supports `page`, `page_size` (1–50, default 10), `date` (YYYY-MM-DD in APP_TIMEZONE) and doctor-only `search`. Patients see their approved consultations only. |
| `/api/consultations/{consultation_id}/summary.pdf` | Assigned doctor or patient. Returns an attachment or 404 for inaccessible or unapproved records. |

PDFs are generated on request. Every page is watermarked for demonstration. Only populated public clinical fields are included. The server keeps no PDF copies. Browser downloads remain on the user's device.

### Test clinical auto-fill without speech recognition

With the seeded development database, Redis and the portal running, configure the ignored root .env for the LLM as above. From the project root run

```bash
cd backend
uv run --group worker python -m app.check_autofill
```

This opt-in test uses real provider quota. It inserts 11 synthetic turns for the seeded doctor and patient in a new ended consultation, records synthetic consent and runs the normal final draft service. It checks the saved values, evidence metadata and medication classification. Failed checks roll back the database fixture. Each success keeps a separate unapproved review record.

Sign in as doctor1@example.test using the configured demo password, then open the printed review URL. Inspect the five populated narratives. Check Comments for the current medication and Follow Up for the three-day interval. Prescription and Outcome should be empty. A browser is only needed to inspect the UI. The script does not use microphone capture, speech recognition or the automatic scheduling timer.

## Quality Assessment · A3

After migrating and seeding, sign in as an admin with clinical review permission. Open [Quality Assessment](http://localhost:5173/admin/quality). The default view includes real evaluation jobs for ended consultations. Only current transcript revisions and the current live prompt (quality-v2) contribute. Earlier live ratings remain stored. Evaluations require both consenting participants and matching speaker identities. A missing side produces an unrated result without a model call. No automatic historical backfill is performed.

For optional synthetic examples, run `(cd backend && uv run python -m app.seed_quality)` once in development after the normal seed. Select **Simulated demo** in the dashboard. This creates 16 separate synthetic visits with fixed IDs, simulated transcripts and ratings, including one unrated example. Repeated runs skip existing visits. These records are excluded from the LLM dashboard, A2 doctor averages and the general admin overview and directories. Simulations retain the quality-v1 fixture version. They do not appear in participant appointments or history and cannot authorize access to a patient profile. The script does not call an LLM.

- Select a doctor score, then a parameter and a consultation score. The evidence drawer highlights the exact stored statements with adjacent turns. Select **View Full Conversation** to focus the transcript or **Open evaluation & review** to inspect the rating and record a decision.
- Dashboard coverage is the percentage of ended visits with an eligible overall score. Individual parameter coverage follows A2. Doctor filters apply to average scores. Consultation filters apply to each contributing score. The dashboard uses clinic-local dates.
- Review flags count open consultations. An AI flag, score below 6 or manual flag opens review. Confirmation and dispute record decisions. **Complete review** closes the review until another non-comment decision. Comments alone do not change status. History is append-only and original ratings remain unchanged.
- Recurring feedback requires matching wording on at least two distinct rated visits. A sample below five is marked insufficient. All AI-assisted judgments require human oversight.

For the browser check, run `(cd frontend && RUN_QUALITY_DEMO=1 npx playwright test e2e/quality.spec.ts)` against the seeded local stack. It appends a synthetic review comment.

The optional live quality check runs seven synthetic conversations against the configured provider. It uses provider quota and spaces calls by 35 seconds. It checks evidence references, coverage, weighted scores and selected behaviour changes. Model ratings can vary across runs.

```bash
cd backend
RUN_EVALUATION_LIVE=1 uv run python -m pytest -q -s tests/test_evaluation.py::test_live_evaluation
```

## Langfuse Cloud observability

Create a project on the [Langfuse Cloud free tier](https://langfuse.com/docs/get-started) and create project API keys in Settings. Use the project region's dashboard and API host, for example [EU Cloud](https://cloud.langfuse.com) or [US Cloud](https://us.cloud.langfuse.com). Enter the following in the ignored root `.env`. Keep both keys out of source control, browser configuration and chat.

```dotenv
LANGFUSE_ENABLED=true
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_CAPTURE_CONTENT=false
```

Only the backend service receives the Langfuse settings. Missing keys, disabled tracing or an unsupported host turn off export. The official SDK batches exports in the background. The API flushes pending observations on graceful shutdown. Export is best effort and an outage can lose observations.

By default only operational data is included, such as the consultation UUID, model, provider, token counts when reported, latency, retry index, status and rejected field names. Tracing does not send provider exception bodies. Treat session IDs as sensitive. Set `LANGFUSE_ENABLED=false` to disable all export.

### Verify with fictional data

1. Use a synthetic-only development environment with `APP_ENV=development` and a seeded database. For a temporary content test set `LANGFUSE_CAPTURE_CONTENT=true`. This sends the full messages, raw assistant text, parsed facts and validated results to the selected project. The switch applies to all development calls. It cannot determine whether someone spoke real patient information. Never use real data.
2. From the project root, rebuild the API between calls and run the existing synthetic test. The test consumes configured LLM quota and keeps an unapproved appointment on success.

```bash
docker compose up -d --build --no-deps backend
docker compose exec backend python -m app.check_autofill
```

3. In Langfuse open **Sessions** and find the consultation UUID from the printed review URL. The synthetic test exercises final drafting. For progressive drafting and doctor evaluation, use a consented fictional call with sufficient speech and end it normally. See [session grouping](https://langfuse.com/docs/observability/features/sessions).
4. Open `clinical-draft-manual`, `clinical-draft-intermediate`, `clinical-draft-final` or `doctor-quality-evaluation`. Each provider attempt has a `clinical_facts` or `consultation_quality` generation. Retry counts start at zero per provider. The generation shows what was sent and the raw assistant reply when content capture is enabled. The validation observation shows the parsed input and validated output. Invalid JSON has no parsed value. Partial validation lists rejected fields. No additional LLM calls are made for tracing.
5. Restore `LANGFUSE_CAPTURE_CONTENT=false` and run `docker compose up -d --no-deps backend`. This stops future content collection. Delete captured test records in Langfuse if required.
