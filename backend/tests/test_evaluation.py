import asyncio
import json
import os
from time import perf_counter
from uuid import uuid4

import pytest

from app.core.settings import settings
from app.models.entities import TranscriptSegment
from app.services import evaluation
from app.services.evaluation_prompt import Assessment
from app.services.health import Dependencies
from app.services.llm import OpenAIProvider

GOOD = [
    "Hello, I'm your doctor today. What brings you in?",
    "My throat hurts and I'm worried because I need to work.",
    "I understand why that's worrying. How long, how severe, and any trouble breathing or swallowing?",
    "Two days, mild. Breathing and swallowing are fine.",
    "Any other symptoms, medical conditions, regular medicines or allergies?",
    "Runny nose. No conditions, medicines or allergies.",
    "This sounds like a viral cold given the runny nose and short duration. We cannot be certain on a call.",
    "What can I do?",
    "Drink fluids and rest to stay comfortable. No new medicine is planned.",
    "When should I check back?",
    "Review in two days if not improving. Seek urgent help for trouble breathing or swallowing. Could you repeat the plan?",
    "Fluids and rest, review in two days, urgent help for breathing or swallowing problems.",
    "Exactly. Any other questions before we finish?",
    "No, thank you.",
    "Thanks for speaking with me. Goodbye.",
]
CASES = {
    "good": GOOD,
    "average": [
        GOOD[0],
        GOOD[1],
        "How long have you had this?",
        GOOD[3],
        "Any allergies?",
        GOOD[5],
        "It could be a cold.",
        GOOD[7],
        GOOD[8],
        GOOD[9],
        "Check back if it persists.",
        "Okay.",
        "Goodbye.",
    ],
    "poor": [
        GOOD[0],
        GOOD[1],
        "Stop worrying and just answer me. How long?",
        GOOD[3],
        "I do not have time for any more questions.",
        GOOD[7],
        "Just follow the instructions.",
        GOOD[9],
        "We are done. Goodbye.",
    ],
    "dismissive": GOOD[:2]
    + ["That's a silly concern. Stop wasting my time. How long has it hurt?"]
    + GOOD[3:],
    "missing_follow_up": GOOD[:10] + ["We are done. Goodbye."],
    "incomplete_medication": GOOD[:8]
    + [
        "Take the tablets I prescribed.",
        "How many and for how long?",
        "I won't explain that. Goodbye.",
    ],
    "no_medication": [
        "Hello, this is the administrative callback. What do you need?",
        "Just confirmation that my form arrived. No health questions today.",
        "It arrived. Is there anything else?",
        "No, thank you.",
        "Thank you, goodbye.",
    ],
}


@pytest.mark.skipif(
    os.getenv("RUN_EVALUATION_LIVE") != "1", reason="Uses configured LLM quota"
)
def test_live_evaluation():
    async def run():
        deps = Dependencies(settings)
        results = {}
        try:
            for index, name in enumerate(CASES):
                if index:
                    await asyncio.sleep(35)
                rows = turns_for(name)
                start = perf_counter()
                try:
                    raw = await OpenAIProvider(deps.redis).evaluate(
                        evaluation.conversation(rows)
                    )
                    elapsed = perf_counter() - start
                    result = Assessment.model_validate_json(raw)
                    overall, details = evaluation.score(raw, rows)
                except Exception as exc:  # noqa: BLE001 - sanitize provider errors
                    pytest.fail(
                        f"{name} {type(exc).__name__} {getattr(exc, 'status_code', None)} after {perf_counter() - start:.2f}s",
                        pytrace=False,
                    )
                print(
                    name,
                    round(elapsed, 2),
                    overall,
                    details["coverage"],
                    [
                        (
                            p["name"],
                            p["score"] if p["score"] is not None else p["status"],
                        )
                        for p in details["parameters"]
                    ],
                    flush=True,
                )
                results[name] = {p["name"]: p["score"] for p in details["parameters"]}
                supported = [p for p in details["parameters"] if p["score"] is not None]
                weights = evaluation.WEIGHTS
                assert len(result.parameters) == 9
                assert supported
                expected = round(
                    sum(weights[p["name"]] * p["score"] for p in supported)
                    / sum(weights[p["name"]] for p in supported),
                    2,
                )
                potential = sum(
                    p["status"] != "NOT_APPLICABLE" for p in details["parameters"]
                )
                assert details["coverage"] == len(supported) / potential
                assert overall == (expected if details["coverage"] >= 0.7 else None)
                indices = {str(row.id): i for i, row in enumerate(rows)}
                refs = {
                    p["name"]: [
                        [indices[key] for key in item["segment_ids"]]
                        for item in p["evidence"]
                    ]
                    for p in supported
                }
                assert all(refs.values())
                print("Verified references", name, refs, flush=True)
                if name == "good":
                    assert overall is not None
                if name == "poor":
                    assert any(p["score"] < 6 for p in supported)
            assert results["good"]["empathy"] > results["dismissive"]["empathy"]
            assert (
                results["good"]["follow_up"] > results["missing_follow_up"]["follow_up"]
            )
            assert (
                results["good"]["treatment"]
                > results["incomplete_medication"]["treatment"]
            )
            assert results["no_medication"]["treatment"] is None
            assert results["poor"]["follow_up"] is not None
            assert results["poor"]["follow_up"] < 6
        finally:
            await deps.close()

    asyncio.run(run())


def turns_for(case):
    return [
        TranscriptSegment(
            id=uuid4(), speaker_role="PATIENT" if i % 2 else "DOCTOR", text=text
        )
        for i, text in enumerate(CASES[case])
    ]


def response():
    return {
        "parameters": [
            {
                "name": name,
                "score": 8,
                "status": "APPLICABLE",
                "reason": "Clear discussion.",
                "evidence": [
                    {
                        "segment_ids": ["seg0", "seg1", "seg2"],
                        "explanation": "The doctor asked about the concern.",
                        "omission": False,
                        "missing": "",
                        "relevance": "",
                    }
                ],
                "improvement": "Continue inviting questions.",
            }
            for name in evaluation.WEIGHTS
        ],
        "strengths": ["Clear introduction"],
        "improvement_areas": [],
        "review_flags": [],
        "summary": "Synthetic review.",
    }


def test_good_and_dismissive():
    data = response()
    assert evaluation.score(json.dumps(data), turns_for("good"))[0] == 8
    empathy = data["parameters"][1]
    empathy.update(
        score=2,
        reason="The doctor dismisses the stated concern.",
        improvement="Acknowledge the concern.",
    )
    empathy["evidence"][0]["explanation"] = (
        "The patient worries about work and the doctor calls the concern silly."
    )
    rows = turns_for("dismissive")
    overall, details = evaluation.score(json.dumps(data), rows)
    assert overall == 7.4
    assert details["parameters"][1]["evidence"][0]["segment_ids"] == [
        str(row.id) for row in rows[:3]
    ]


@pytest.mark.parametrize(
    ("case", "index", "missing"),
    [
        ("missing_follow_up", 7, "Return instructions"),
        ("incomplete_medication", 6, "Dose and duration"),
    ],
)
def test_omission(case, index, missing):
    data = response()
    p = data["parameters"][index]
    p.update(
        score=3,
        reason="The question was unanswered.",
        improvement="Address the question before closing.",
    )
    evidence = p["evidence"][0]
    evidence.update(
        segment_ids=["seg9", "seg10"],
        explanation="The patient asks and the doctor ends the call.",
        omission=True,
        missing=missing,
        relevance="The patient explicitly requests guidance.",
    )
    rows = turns_for(case)
    assert (
        evaluation.score(json.dumps(data), rows)[1]["parameters"][index]["score"] == 3
    )
    evidence["relevance"] = ""
    assert (
        evaluation.score(json.dumps(data), rows)[1]["parameters"][index]["status"]
        == "INSUFFICIENT_EVIDENCE"
    )


def test_coverage_and_invalid_evidence():
    data = response()
    rows = turns_for("no_medication")
    params = data["parameters"]
    params[6].update(
        status="NOT_APPLICABLE", score=None, reason="No treatment proposed."
    )
    params[0]["score"] = 0
    overall, details = evaluation.score(json.dumps(data), rows)
    assert overall == round(8 * 70 / 85, 2)
    assert details["coverage"] == 1 and details["potentially_applicable"] == 8
    params[1]["evidence"][0]["segment_ids"] = ["seg0", str(uuid4())]
    params[2]["evidence"] = []
    overall, details = evaluation.score(json.dumps(data), rows)
    assert details["coverage"] == 0.75 and overall is not None
    assert details["parameters"][1]["score"] is None
    assert details["parameters"][1]["evidence"] == []
    params[3].update(status="INSUFFICIENT_EVIDENCE", score=None)
    assert evaluation.score(json.dumps(data), rows)[0] is None
    params[3]["name"] = "empathy"
    with pytest.raises(ValueError):
        evaluation.score(json.dumps(data), rows)


def test_two_participant_drain_and_missing_audio():
    from unittest.mock import AsyncMock

    from app.services.progressive import drained

    redis = AsyncMock()
    redis.xrevrange.return_value = [(b"1-0", {})]
    redis.mget.return_value = [b"1-0", b"1-0"]
    redis.exists.return_value = False
    room = uuid4()
    assert asyncio.run(drained(redis, room))
    assert redis.xrevrange.await_count == 2
    redis.exists.return_value = True
    assert not asyncio.run(drained(redis, room))


def test_unsupported_low_scores_are_withheld():
    data = response()
    params = data["parameters"]
    params[0].update(score=1, reason=" ")
    params[1]["evidence"][0].update(segment_ids=["seg1"])
    params[2]["evidence"][0].update(
        segment_ids=["seg2", "seg2"],
        omission=True,
        missing="Missing question",
        relevance="Relevant context",
    )
    overall, details = evaluation.score(json.dumps(data), turns_for("good"))
    assert overall is None
    assert details["assessed"] == 6
    assert all(
        p["score"] is None and not p["evidence"] for p in details["parameters"][:3]
    )


@pytest.mark.parametrize(("missing", "rated"), [(0, True), (2, True), (3, False)])
def test_audio_gap_preserves_coverage_threshold(missing, rated):
    data = response()
    for item in data["parameters"][:missing]:
        item.update(status="INSUFFICIENT_EVIDENCE", score=None)
    score, details = evaluation.score(
        json.dumps(data), turns_for("good"), incomplete=True
    )
    assert (score is not None) == rated
    assert evaluation.GAP_WARNING in details["review_flags"]
    assert evaluation.GAP_WARNING in details["summary"]
    assert details["coverage"] == (9 - missing) / 9
