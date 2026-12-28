import asyncio
import json
import logging
import re
from collections.abc import Iterable
from contextlib import suppress
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    ClinicalDocument,
    ConsultationStatus,
    DocumentStatus,
    DraftRun,
    Role,
    TranscriptSegment,
    User,
)
from app.schemas.documents import ClinicalContent, ClinicalField, DocumentView
from app.services import clinical_evidence as checks
from app.services import documents, tracing, transcripts
from app.services.audio import consent_epoch
from app.services.clinical_prompt import Fact
from app.services.consultations import latest_decisions, room_visit
from app.services.interfaces import LLMInference
from app.services.legacy_notes import narrative


def protected(item: dict) -> bool:
    return (
        item["locked"]
        or item["source"] == "MANUAL"
        or item["review_status"] == "REVIEWED"
    )


def combine_symptoms(clauses: list[str]) -> list[str]:
    """Combine simple coordinated complaints only when each has the same timing."""
    grouped = {}
    for line in clauses:
        match = re.fullmatch(
            r"([A-Za-z]+(?: [a-z]+){0,2}) (for (?:the )?(?:(?:last|past) )?\w+ (?:days?|weeks?|months?))\.?",
            line,
        )
        if (
            match
            and not checks.NEGATIVE.search(line)
            and not checks.UNCERTAIN.search(line)
        ):
            grouped.setdefault(match[2], []).append((line, match[1]))
    for timing, items in grouped.items():
        if len(items) < 2:
            continue
        labels = [
            label if i == 0 or label.isupper() else label.lower()
            for i, (_, label) in enumerate(items)
        ]
        clauses[clauses.index(items[0][0])] = (
            ", ".join(labels[:-1]) + " and " + labels[-1] + " " + timing + "."
        )
        for line, _ in items[1:]:
            clauses.remove(line)
    return clauses


def model_evidence(evidence: dict) -> list[dict]:
    return [dict(row, id=f"seg{i}") for i, row in enumerate(evidence.values())]


def merge(
    raw: str, evidence: dict, existing: dict, *, skipped: set[str] | None = None
) -> dict:
    payload = json.loads(raw)
    tracing.parsed(payload)
    if (
        not isinstance(payload, dict)
        or payload.keys() - ClinicalContent.model_fields.keys()
    ):
        raise ValueError("Invalid extraction")
    data = existing.copy()
    if skipped is None:
        skipped = set()
    references = {f"seg{i}": ref for i, ref in enumerate(evidence)}
    previous = dict(zip(list(evidence)[1:], evidence))
    following = {v: k for k, v in previous.items()}
    values = {k: f["value"] for k, f in documents.fields(existing).items()}
    refs = {}
    warnings = {}
    for name, items in payload.items():
        old = existing.get(name)
        if not items or (old and protected(old)):
            continue
        # Also accept a single cited clause from older compatible providers.
        accepted = {}
        ids = []
        for item in items if isinstance(items, list) else [items]:
            try:
                fact = Fact.model_validate(item)
                fact.transcript_segment_ids = [
                    references.get(ref, ref) for ref in fact.transcript_segment_ids
                ]
            except ValueError:
                skipped.add(name)
                tracing.rejection(name, "invalid_schema")
                continue
            for clause in checks.individual_clauses(name, fact):
                try:
                    if name in {"complaint", "comments"}:
                        checks.link_answer(clause, evidence, following)
                    value, warning = checks.supported_clause(
                        name, clause, evidence, previous
                    )
                except ValueError as exc:
                    skipped.add(name)
                    tracing.rejection(name, str(exc) or "unsupported_evidence")
                    continue
                if warning:
                    warnings.setdefault(name, []).append(warning)
                key = checks.normalize(value).strip(" .")
                if name == "complaint":
                    key = re.sub(
                        r"^(?:the )?patient (?:reports |is )?(?:feeling )?", "", key
                    )
                if name == "other_rx":
                    key = re.sub(r"^(?:order |recommend |investigation: )", "", key)
                accepted.setdefault(key, value)
                ids.extend(clause.transcript_segment_ids)
        accepted = list(accepted.values())
        if not accepted:
            continue
        if name == "complaint":
            accepted = combine_symptoms(accepted)
        if name in {"prescription", "comments", "other_rx"}:
            value = "\n".join(accepted)
        elif len(accepted) == 1:
            value = accepted[0]
        else:
            value = (
                ". ".join(line[0].upper() + line[1:].rstrip(".") for line in accepted)
                + "."
            )
        if old:
            new = set(ids) - set(old["transcript_segment_ids"])
            if not new:
                continue
            corrected = any(
                checks.CORRECTION.search(evidence[key]["text"]) for key in new
            )
            if (
                not old.get("verification_warning")
                and not set(old["transcript_segment_ids"]) <= set(ids)
            ) or (
                not corrected and not checks.terms(old["value"]) <= checks.terms(value)
            ):
                skipped.add(name)
                tracing.rejection(name, "prior_evidence_conflict")
                continue
        if len(value) > 32000 or any(
            k != name and v.casefold() == value.casefold() for k, v in values.items()
        ):
            skipped.add(name)
            tracing.rejection(name, "duplicate_or_oversized")
            continue
        values[name] = value
        refs[name] = (old["transcript_segment_ids"] if old else []) + ids
    gaps = checks.completeness(evidence, previous, values)
    skipped.update(name for name in gaps if not values.get(name))
    for name, value in values.items():
        old = existing.get(name, {})
        if not value or (old and protected(old)):
            continue
        messages = warnings.get(name, [])
        ids = refs.get(name, old.get("transcript_segment_ids", [])).copy()
        for message, related in gaps.get(name, {}).items():
            messages.append(message)
            ids.extend(related)
        if name in skipped:
            messages.append(
                "Check excluded or conflicting details against the transcript."
            )
        if old.get("verification_warning"):
            messages = old["verification_warning"].split(" · ") + messages
        if name not in refs and not messages:
            continue
        data[name] = ClinicalField(
            value=value,
            transcript_segment_ids=list(dict.fromkeys(ids)),
            source="AI",
            locked=False,
            verification_warning=" · ".join(dict.fromkeys(messages))[:500] or None,
        ).model_dump(mode="json", exclude_none=True)
    if not documents.fields(data):
        raise HTTPException(422, "No supported facts")
    return data


async def consent(db: AsyncSession, room: UUID) -> str:
    decisions = await latest_decisions(db, room)
    if len(decisions) != 2 or not all(decisions.values()):
        raise HTTPException(403, "Both participants must consent")
    return await consent_epoch(db, room)


# The API and its signalling registry run in a single process.
busy: set[UUID] = set()


async def publish(redis: Redis, room: UUID, event: str, **payload) -> None:
    with suppress(RedisError, TimeoutError):
        await redis.publish(
            transcripts.channel(room), json.dumps({"type": event, **payload})
        )


def word_count(texts: Iterable[str]) -> int:
    return sum(
        len(re.findall(r"\b(?!um\b|uh\b|hmm\b)\w+\b", text, re.IGNORECASE))
        for text in texts
    )


async def draft(
    db: AsyncSession,
    user: User,
    room: UUID,
    version: int | None,
    provider: LLMInference,
    redis: Redis,
    *,
    kind: str = "manual",
    final_id: UUID | None = None,
) -> DocumentView:
    if room in busy:
        raise HTTPException(425, "Generation already running")
    busy.add(room)
    try:
        return await generate(db, user, room, version, provider, redis, kind, final_id)
    finally:
        busy.discard(room)


async def generate(
    db: AsyncSession,
    user: User,
    room: UUID,
    version: int | None,
    provider: LLMInference,
    redis: Redis,
    kind: str,
    final_id: UUID | None,
) -> DocumentView:
    final = kind == "final"
    expected = ConsultationStatus.ENDED if final else ConsultationStatus.IN_PROGRESS
    segments = await transcripts.history(db, user, room)
    if not segments:
        raise HTTPException(422, "No finalized transcript")
    visit = await room_visit(db, user, room)
    if visit.consultation.status != expected or not user.is_active:
        raise HTTPException(409, "Consultation changed")
    epoch = await consent(db, room)
    names = [visit.patient.user.full_name, visit.doctor.user.full_name]
    identifiers = re.compile(
        "|".join(re.escape(n) for n in names if n) + r"|\S+@\S+|\+?\d[\d ()-]{8,}\d",
        re.IGNORECASE,
    )
    doc = await db.scalar(
        select(ClinicalDocument).where(ClinicalDocument.consultation_id == room)
    )
    current = doc.version if doc else 0
    if (version is not None and version != current) or (
        doc and doc.status != DocumentStatus.DRAFT
    ):
        raise HTTPException(409, "Document changed")
    revision = len(segments)
    if not final and await db.scalar(
        select(DraftRun.id).where(
            DraftRun.consultation_id == room,
            DraftRun.revision == revision,
            DraftRun.state == "completed",
        )
    ):
        raise HTTPException(425, "Already drafted this revision")
    existing = narrative(doc.content) if doc else {}
    evidence = {
        str(s.id): {
            "id": str(s.id),
            "role": s.speaker_role,
            "text": identifiers.sub("[redacted]", s.text),
        }
        for s in segments
    }
    locked = []
    for key, item in documents.fields(existing).items():
        if protected(item):
            locked.append(key)
            continue
        for ref in item["transcript_segment_ids"]:
            if ref in evidence:
                evidence[ref].setdefault("previously_used_for", []).append(key)
    if locked:
        next(iter(evidence.values()))["protected_fields"] = locked
    run_id = final_id or uuid4()
    meta = {
        "state": "processing",
        "revision": revision,
        "words": word_count(s.text for s in segments),
    }
    if final_id:
        await db.execute(update(DraftRun).where(DraftRun.id == run_id).values(**meta))
    else:
        db.add(DraftRun(id=run_id, consultation_id=room, kind=kind, **meta))
    await db.commit()
    await publish(redis, room, "ai_started", revision=revision, kind=kind)

    async def recheck() -> None:
        await db.refresh(user)
        visit = await room_visit(db, user, room, write=True, ended=final)
        if (
            visit.consultation.status != expected
            or user.role != Role.DOCTOR
            or not user.is_active
            or await consent(db, room) != epoch
        ):
            raise HTTPException(403, "Authorization changed")
        count = await db.scalar(
            select(func.count())
            .select_from(TranscriptSegment)
            .where(TranscriptSegment.consultation_id == room)
        )
        if count != revision:
            raise HTTPException(409, "Transcript advanced")

    async def before_fallback() -> None:
        await recheck()
        version_now = await db.scalar(
            select(ClinicalDocument.version).where(
                ClinicalDocument.consultation_id == room
            )
        )
        if (version_now or 0) != current:
            raise HTTPException(409, "Document changed")
        await db.commit()

    skipped: set[str] = set()
    try:
        with tracing.observe(
            f"clinical-draft-{kind}", room=room, rejected=skipped, revision=revision
        ):
            raw = await provider.extract(
                json.dumps(model_evidence(evidence), ensure_ascii=False),
                before_fallback=before_fallback,
            )
            try:
                with tracing.observe(
                    "validate-clinical-facts", rejected=skipped
                ) as validation:
                    data = merge(raw, evidence, existing, skipped=skipped)
                    tracing.validated(validation, documents.fields(data))
            except ValueError as exc:
                if skipped:
                    raise HTTPException(422, "No supported facts") from None
                logging.getLogger("mediscribe").warning(
                    "Draft rejected during clinical validation (%s)", type(exc).__name__
                )
                raise HTTPException(502, "Could not verify generated facts") from None
            await recheck()
            previous = documents.fields(existing)
            updated = documents.fields(data)
            changed = [
                path for path, item in updated.items() if item != previous.get(path)
            ]
            warning = any(item.get("verification_warning") for item in updated.values())
            await db.execute(
                update(DraftRun)
                .where(DraftRun.id == run_id)
                .values(
                    state="completed",
                    changes=changed,
                    skipped_fields=sorted(skipped),
                    document_version=current + 1,
                    finished_at=datetime.now(UTC),
                )
            )
            saved = await documents.persist(
                db, room, data, current or None, review=final, change_type="AI_DRAFT"
            )
    except (Exception, asyncio.CancelledError) as error:
        await db.rollback()
        code = error.status_code if isinstance(error, HTTPException) else 502
        await db.execute(
            update(DraftRun)
            .where(DraftRun.id == run_id)
            .values(
                state="stale" if code == 409 else "failed",
                skipped_fields=sorted(skipped) if code in (422, 502) else [],
                finished_at=datetime.now(UTC),
            )
        )
        await db.commit()
        await publish(redis, room, "ai_failed", code=code)
        raise
    await publish(redis, room, "draft_updated", version=saved.version, changes=changed)
    if warning or skipped:
        await publish(redis, room, "review_warning")
    await publish(redis, room, "ai_completed", version=saved.version, revision=revision)
    return saved
