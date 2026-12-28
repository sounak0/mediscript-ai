# MediScribe AI — From video call to clinical form

## Architecture overview

Our application uses React for the frontend, FastAPI for the backend, PostgreSQL for persistent storage and Redis for real-time processing.

When the patient joins and the doctor starts the consultation, we establish a WebRTC connection for audio and video communication. Once both participants provide consent, we capture their microphone audio separately using AudioWorklet.

Audio is converted into 16 kHz PCM format and transmitted in 200-millisecond chunks through WebSockets to Redis Streams. A dedicated transcription worker reads these streams, performs voice activity detection and converts speech into text using faster-whisper medium.en.

Finalized transcript segments are stored in PostgreSQL with speaker information, timestamps and unique segment IDs. Redis Pub/Sub and WebSockets deliver the live transcript to the doctor's interface.

A background scheduler periodically checks whether sufficient new conversation is available. It retrieves the transcript, redacts selected personal identifiers and sends it to the Groq-hosted GPT-OSS 120B model along with a clinical extraction prompt.

The LLM returns structured JSON containing seven lists of clauses with individual transcript evidence references. Our backend validates these facts using Pydantic and custom evidence verification logic to reduce hallucinations.

Validated fields are merged into the existing clinical document and saved in PostgreSQL with version history. Redis publishes an update event, and the frontend fetches the latest document and automatically populates the clinical form while protecting unsaved doctor edits.

At the end of the consultation, we trigger a final generation process, after which the doctor reviews, corrects and approves the documentation.

The consultation ID links the call, consent decisions, transcript segments, AI draft runs and document versions.

## How the form fills

1. **Join the call.** The patient joins the waiting room and the doctor starts the consultation. FastAPI checks appointment access. WebSocket signaling connects the browsers for a WebRTC audio and video call.
2. **Capture audio.** Once both participants consent, each browser sends its own microphone audio through a separate WebSocket. AudioWorklet produces 200 ms chunks of 16 kHz, 16-bit mono PCM. The authenticated participant identifies the speaker.
3. **Transcribe speech.** Redis Streams buffers each speaker’s audio. A local worker detects speech and runs faster-whisper `medium.en` on CPU with INT8, beam size 5 and temperature 0. Its initial prompt is “An English conversation between a doctor and a patient.”
4. **Show the live transcript.** The worker saves finalized text with segment IDs, speaker roles and timestamps in PostgreSQL. Redis Pub/Sub and WebSockets deliver updates to the doctor.
5. **Generate a draft.** The first automatic draft becomes eligible at 50 words. Later automatic attempts require 50 new words and 120 seconds since the last attempt. The limit is four intermediate attempts. The doctor can also trigger generation manually.
6. **Extract clinical facts.** The backend masks known participant names, email addresses and phone-like strings. It sends the transcript, speaker roles, segment IDs and clinical instructions to Groq’s `openai/gpt-oss-120b`. Redaction is partial. Each changed field contains clauses with their own evidence IDs and review flags.
7. **Validate and merge.** Pydantic checks the structure. The backend checks cited text, speaker, negation and uncertainty. It skips unsupported fields, flags conflicts and preserves protected edits. Complaint combines symptoms and duration. Comments includes existing medications. Prescription is reserved for new orders.
8. **Update the form.** PostgreSQL stores the versioned draft. Redis and WebSocket events notify React. When a newer version is available and the doctor has no unsaved edits, React fetches the document and refreshes the clinical form.
9. **Review and approve.** Ending the call queues a final draft. The backend checks consent and waits up to 35 seconds for pending audio processing. A successful final draft enters `UNDER_REVIEW` for the doctor to correct and approve.

## Where to verify the flow

| Tool | What to inspect |
|---|---|
| Redis Insight — localhost port 16379 | `ms:audio:*` streams and checkpoints, worker heartbeat, gap flags and AI usage limits. Audio streams expire after 60 seconds of inactivity. |
| pgAdmin — localhost port 15432, database `mediscribe` | `consultations`, `consultation_consents`, `transcript_segments`, `draft_runs`, `clinical_documents` and `clinical_document_revisions` |

## Key implementation files

- **Call and capture** — [useCall.ts](../frontend/src/hooks/useCall.ts), [useAudioFeed.ts](../frontend/src/hooks/useAudioFeed.ts)
- **Transcription** — [transcription.py](../backend/app/workers/transcription.py), [speech.py](../backend/app/workers/speech.py)
- **AI drafting** — [progressive.py](../backend/app/services/progressive.py), [clinical_prompt.py](../backend/app/services/clinical_prompt.py), [llm.py](../backend/app/services/llm.py)
- **Validation, storage and form updates** — [drafting.py](../backend/app/services/drafting.py), [documents.py](../backend/app/services/documents.py), [ClinicalNotes.tsx](../frontend/src/components/ClinicalNotes.tsx)
