# MediScribe AI architecture

## Running foundation

The /status page fetches readiness on mount and manual refresh. Liveness checks only the API process. Readiness probes both dependencies concurrently with two-second timeouts. A dependency failure returns HTTP 503 with individual results. If the API is unreachable the UI leaves dependency states unknown.

```mermaid
flowchart LR
  Browser -->|localhost 5173| Vite[React portal]
  Browser -->|localhost 8000| API[FastAPI]
  API -->|SELECT 1| PG[(PostgreSQL)]
  API -->|PING| Redis[(Redis)]
  Alembic --> PG
```

Alembic runs before API startup. PostgreSQL and the speech model cache use separate named volumes. Redis persistence is disabled. Host ports bind to loopback. The app emits JSON request events with generated IDs, route names, status codes and durations.

## Consultation state

```mermaid
stateDiagram-v2
    [*] --> Scheduled
    Scheduled --> Waiting: Patient joins
    Waiting --> Waiting: Repeat join, same room
    Waiting --> Scheduled: Patient leaves
    Waiting --> InProgress: Assigned doctor starts
    InProgress --> UnderReview: Assigned doctor ends
    UnderReview --> Completed: Assigned doctor approves
```

These are appointment states. Each appointment has at most one consultation UUID. A room in WAITING is unoccupied while its appointment is SCHEDULED. Leaving retains the room for re-entry and appends a withdrawal if the patient had granted consent. The doctor can start only when both records are WAITING. An appointment row lock serializes transitions and consent writes. The doctor-only end transaction records ended_at, sets the consultation to ENDED and places the appointment under review. The assigned doctor completes the visit by approving the saved notes.

PostgreSQL stores an event per decision. The API reads the most recent decision for each assigned user, returns the caller's choice and computes joint permission. Neither an absent decision nor a decline blocks starting. Clients poll for status. Before start, local devices feed only the preview and level meter. The call reuses the same tracks, preserving mute and camera settings.

## Phase 5 media and signaling

```mermaid
sequenceDiagram
    participant D as Doctor
    participant A as FastAPI
    participant P as Patient
    D->>A: Start assigned consultation
    D->>A: Authenticated WebSocket
    P->>A: Authenticated WebSocket
    A->>D: Peer joined with pairing ID
    A->>P: Peer joined with pairing ID
    D->>A: SDP offer
    A->>P: SDP offer
    P->>A: SDP answer
    A->>D: SDP answer
    D->>A: Local ICE candidates
    A->>P: Doctor candidates
    P->>A: Local ICE candidates
    A->>D: Patient candidates
    D->>P: WebRTC media
    P->>D: WebRTC media
    D->>A: End consultation
    A->>D: Ended and close
    A->>P: Ended and close
```

The single-process registry accepts one connection per role and room. Authenticated identity, origin, membership and active state gate entry. The server rechecks session and access every 30 seconds. A replacement connection closes the earlier socket and rotates the pairing ID so stale candidates are ignored. The browser buffers candidates until the remote description is set. Reconnection rebuilds the peer connection using the current local tracks. The local microphone track remains distinct from remote playback. No signaling payload or media is persisted.

## Phase 6 microphone ingestion

Each browser attaches its existing local microphone track to a 16 kHz AudioContext after the authenticated audio socket reports ready. The browser resamples and the worklet downmixes and quantizes. Remote playback is outside this graph. Server elapsed time since consultation start anchors the first sample to the same timeline on both devices. Network latency introduces some clock skew.

Each binary message has a 20-byte little-endian header (`<4sHBBIQ`) containing MS01, 16000 Hz, one channel, 16 bits, sequence and first-sample milliseconds. It carries exactly 3,200 signed little-endian samples. The server rejects malformed or stale packets and counts gaps and duplicates. The sender skips frames when three packets are already buffered.

Redis Streams use `ms:audio:{<room UUID>}:DOCTOR` and `ms:audio:{<room UUID>}:PATIENT` with fields `epoch`, `user_id`, `role`, `seq`, `capture_ms` and binary `pcm`. Authentication and assigned membership determine identity. Each append checks the writer token atomically, caps the stream at 300 frames and renews a 60-second expiry. Reconnection resumes from the last retained sequence. A new signaling pair must report microphone state again.

Withdrawal closes both sockets and deletes streams and writer tokens under the appointment lock. If Redis is unreachable, expiry bounds residual data. The latest withdrawal ID identifies the consent epoch, falling back to the room UUID before any withdrawal. The worker checks `result_allowed` with the room, consent epoch and speaker in the same transaction as each result write, holding the appointment lock through commit. Regrant cannot authorize earlier work. A normal end permits draining accepted frames for up to 60 seconds.

## Phase 7 live transcription

```mermaid
flowchart LR
  R[(Volatile Redis streams)] -->|PCM per speaker| W[Worker with Silero VAD]
  W -->|Speech only| M[Faster-Whisper]
  M -->|Recheck consent and identity| DB[(PostgreSQL segments)]
  DB -->|After commit| P[Redis Pub/Sub]
  P --> A[FastAPI]
  DB -->|History| A
  A -->|Authenticated WebSocket and GET| D[Assigned doctor]
```

One worker scans bounded streams, keeps independent VAD context per speaker and resets on consent changes or capture gaps. Silero runs on a rolling window. A pause, duration limit or idle input finalizes pending speech. Inference runs serially off the worker event loop while a six-second heartbeat signals availability. Trimming retains the last acknowledged frame for producer reconnection. A Redis checkpoint skips acknowledged frames.

The worker verifies membership and consent before inference and again in the write transaction. Two unique indexes prevent duplicate per-speaker sequences and replay at the same speaker start time. Overlaps across participants are valid. The doctor subscribes before fetching saved history and merges events by ID in capture order. Pub/Sub is transient. Recovery uses PostgreSQL. Neither audio nor recognized text belongs in logs.

## Phase 8.1 English speech filtering

The browser requests echo cancellation, noise suppression and automatic gain control on the same local WebRTC microphone. Frames remain 16 kHz mono signed little-endian PCM. Both Silero and Whisper use the same float32 conversion. The worker tracks a bounded noise estimate per speaker and counts only the newly covered portion of Silero windows. Sustained speech or strongly voiced short answers pass. Quiet segments receive limited gain only after this gate.

Each worker loads one medium.en model with CPU int8 computation, six threads and one CTranslate2 worker by default. Silero uses a 0.50 threshold, 250 ms of ordinary speech, 400 ms of leading context and a 1,200 ms pause. High-confidence short replies keep their existing 160 ms exception. A segment including its padding is bounded at 25 seconds. Faster-Whisper uses English transcription, beam size five, temperature zero and no previous text. Its internal VAD is disabled. Two or more warning signs among low log probability, likely silence, high compression and high token rate reject the utterance. The worker also rejects meaningless, repetitive and predominantly non-Latin text. A weak decode below −0.8 mean log probability is flagged as unclear when it spans at least five words, averages three or more tokens per word and has no digits. This heuristic can miss transliterations and reject unfamiliar terminology. It does not identify spoken language. Rejected speech is rechecked against consent and only a five-second status is sent through the existing Redis and doctor socket path. No placeholder text or rejected audio is added to the database.

## Phase 8 manual drafts

ClinicalDocument has a unique consultation foreign key. The assigned doctor can write a full Pydantic-validated JSONB draft. The content object contains seven optional narratives named complaint, diagnosis, prescription, follow_up, other_rx, comments and outcome. Each supplied field carries a value, information state, source, review status, lock, transcript evidence IDs and an optional verification warning. Absent fields are unknown. A deliberate clear retains a locked MISSING field. New notes express denials and uncertainty in the narrative. Legacy state labels remain readable.

The server restricts manual writes to protected MANUAL fields and verifies referenced segments belong to the same consultation. Original legacy notes remain doctor-only. All seven new fields are shared on approval. PostgreSQL enforces unique creation. Updates match consultation, editable status and expected version in one statement, then increment the version. An unmatched update returns 409. Approval freezes the document.

The portal loads the React Hook Form and Zod editor on first use and serializes saves. Each request uses the latest acknowledged version. A change during a write schedules the next save after that write succeeds. The client never stores draft content in browser storage.

## Phase 9 doctor-triggered drafting

The assigned doctor requests one draft for a saved version. The backend checks consent and reads finalized segments in capture order. It sends segment UUIDs, roles and filtered text. No profile, document, audio or private notes accompany the request. A temporary Redis key suppresses repeated submissions. The provider runs outside the database transaction.

The adapter requests a list of independently cited clauses per narrative. Each clause includes a value, transcript segment IDs and a review flag. The service checks evidence and speaker roles before applying a changed narrative. It locks the appointment, verifies consent continuity and uses the same versioned write as manual saves.

## Phase 10 progressive drafting

```mermaid
sequenceDiagram
  participant D as Doctor
  participant API as FastAPI
  participant W as Speech worker
  participant DB as PostgreSQL
  participant L as Configured LLM
  W->>DB: Append finalized speech
  API->>DB: Check active rooms and draft schedule
  opt Enough new words and budget
    API->>D: ai_started
    API->>L: Ordered transcript snapshot
    L-->>API: Structured facts
    API->>DB: Recheck assignment, consent, revision and version
    API-->>D: draft_updated, optional review_warning, ai_completed or ai_failed
  end
  D->>API: End consultation
  API->>W: Close producers after flush and wait for Redis checkpoints
  W->>DB: Commit last usable utterance
  API->>DB: Record incomplete status if necessary
  API->>L: Final available transcript with consent
  API-->>D: Review draft or continue manually
```

A single scheduler inside the API checks eligible consultations every three seconds. A room has at most one active provider request. Pending speech stays in the append-only transcript until the next eligible snapshot. End creates a queued final run in the same transaction as the consultation status change. The scheduler picks it up after in-flight work exits. A worker checkpoint identifies the last fully processed Redis stream entry, including speech buffered by VAD. The API waits outside the database transaction.

The doctor-only transcript WebSocket also carries draft notifications. Clients recover via GET /api/consultations/{uuid}/draft-status and the existing document and transcript endpoints. DraftRun stores no text. Its revision is the finalized segment count within one consultation, which increases even when a delayed utterance sorts earlier. AI changes and the resulting document version commit together. A rejected attempt leaves existing notes intact.

## Phase 11 review and approval

After termination the doctor moves to a dedicated two-column review route. It fetches the finalized transcript once the final drafting attempt settles, searches locally and follows segment IDs for evidence. Server-side review actions operate on one saved field and version. An ordinary manual write cannot grant verification or change a reviewed value while retaining its verification. A verified warning stays attached for the doctor. Rejection leaves a protected missing value.

Review and Confirm lists the populated safety-critical fields together for explicit verification. Unresolved warnings still require separate decisions. Approval locks the assigned appointment and clinical document in that order, checks end state, pending work, version, verification and explicit confirmation. One transaction records the approving user and UTC timestamp, increments the version, writes an approval snapshot and completes the appointment. The patient endpoint checks the patient assignment and approved status and returns only public clinical values, their information states and approval time.

## Phase 12 history and downloads

History queries scope appointments to the signed-in participant before filtering and pagination. The list selects document status without loading clinical content. Patients see only ended visits with completed appointments and timestamped approvals. Both roles use that same check for downloads. The summary projection drops missing and rejected fields, private notes and all internal metadata. The ReportLab renderer receives patient-facing values and display details, escapes text and returns an in-memory attachment with caching disabled.

## Planned system

```mermaid
flowchart TB
  D[Doctor dashboard and review] <-->|WebRTC media| P[Patient dashboard]
  D <-->|HTTPS and WSS| API
  P <-->|HTTPS and WSS| API
  subgraph API[FastAPI modular monolith]
    Auth[JWT and Argon2] --> Visits[Appointments and signaling]
    Visits --> Ingest[Audio ingestion]
    Transcript[Transcript processing] --> Docs[Clinical documentation]
    Docs --> LLM[LLM adapter]
    Docs --> Review[Doctor review and approval]
    Review --> History[Consultation history]
    History --> PDF[Approved PDF]
    Review --> Metrics[Productivity analytics]
  end
  Ingest --> R[(Ephemeral Redis channels)]
  R --> W[Silero VAD and Faster-Whisper worker]
  W --> R
  R --> Transcript
  LLM --> G[Groq or local compatible provider]
  Visits --> DB[(PostgreSQL)]
  Transcript --> DB
  Review --> DB
  Metrics --> DB
```

The six Python protocols define replaceable service boundaries. The worker is the only separate application process. Use free local infrastructure and optional free-tier inference with no automatic paid fallback. The default planned model is openai/gpt-oss-120b. Configure provider, model and server-side credentials via environment variables. A local TURN relay may be needed for restrictive networks.

## Planned consultation lifecycle

```mermaid
sequenceDiagram
  participant D as Doctor
  participant A as API
  participant P as Patient
  participant W as Speech worker
  participant L as LLM
  D->>A: Authenticate and join appointment
  P->>A: Authenticate and join appointment
  A->>A: Verify roles and membership before signaling
  D->>P: Establish bidirectional WebRTC video and audio
  par Independent local microphones
    D->>A: Sequenced audio over authenticated socket
  and
    P->>A: Sequenced audio over authenticated socket
  end
  loop During consultation
    A->>W: Short-lived chunks with server-bound participant IDs
    W->>A: Speech segments with timestamps and stream IDs
    A->>A: Deduplicate and order attributed segments
    A->>L: Extract explicit facts from synthetic transcript
    L->>A: Candidate structured fields
    A->>A: Validate schema and preserve manual edits
    A->>D: Live draft updates
  end
  D->>A: Edit and explicitly approve a specific revision
  A->>A: Verify treating doctor and freeze approved version
  A->>P: Authorized history and approved PDF
```

Use bounded buffers, drop consumed audio and signal gaps on disconnect. Keep raw audio out of disk storage and logs. Reject invalid model output and leave missing facts blank. Keep manual review available during inference outages. Never infer new diagnoses or prescriptions. Only a doctor action can approve a revision. Measure active review duration and approval time using event timestamps. Compare with the assumed 3–5 minute manual baseline per 10-minute visit and label savings as estimates. Aggregate metrics without transcript content.

### Session boundaries and partial extraction

The optional new appointment on doctor termination uses the existing assignment and row lock, normal audio flush and final draft for the old visit. A subsequent check-in creates a separate consultation. All stream keys, segments, drafts and consent events are scoped by consultation UUID. The provider budget remains account-wide.

The extraction service checks each clause against its own citations before composing the seven narratives. A question can supply context only with a corresponding answer. Evidence IDs and warnings are combined per field for review. Progressive updates must include prior evidence. The backend keeps protected fields unchanged and checks the document version before writing. Older JSONB is projected on read. The first edit retains a doctor-only copy of the original. Patient summaries and PDFs select only approved public narratives. The doctor-only draft status includes skipped section names from the most recent run via draft_runs.skipped_fields. These names are separate from clinical content and patient summaries.
