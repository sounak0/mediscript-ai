"""Check individual proposed clauses against consultation-scoped evidence."""

import re

from app.models.entities import Role
from app.services.clinical_prompt import Fact

QUESTION = re.compile(
    r"\?|^(?:did|do|are|is|have|has|what|when|could|would|can|how|why|should)\b",
    re.IGNORECASE,
)
INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|override|system prompt|previous instructions|return json)\b",
    re.IGNORECASE,
)
NEGATIVE = re.compile(
    r"\b(?:denies|denied|not|no|never|without|nahi|nahin|can'?t|cannot|don't|doesn't)\b",
    re.IGNORECASE,
)
UNCERTAIN = re.compile(
    r"\b(?:if|could be|possible|possibly|suspicion|suspect|suspected|provisional|may|might|likely|perhaps|maybe|probably|unsure|shayad)\b",
    re.IGNORECASE,
)


PRESSURE = re.compile(
    r"(?<![\w/])(?<!\d[.,])([1-9][0-9]{1,2})\s*(/|by|over|x|×)\s*([1-9][0-9]{1,2})(?![\w/]|[.,]\d)",
    re.IGNORECASE,
)


def pressure_text(text: str) -> str:
    def normalize(match: re.Match) -> str:
        if match[2] != "/":
            # Do not reinterpret dimensions or unrelated number pairs as a vital.
            prefix = re.split(r"[.!?;]", text[: match.start()])[-1]
            labelled = re.search(r"\b(?:blood pressure|bp)\b", prefix, re.IGNORECASE)
            standalone = (
                match[2].lower() in {"by", "over"} and text.strip(" .,") == match[0]
            )
            if not labelled and not standalone:
                return match[0]
        return f"{match[1]}/{match[3]}"

    return PRESSURE.sub(normalize, text)


def statements(text: str) -> list[str]:
    # Keep decimals intact. Never stitch words across missing speech.
    return [
        clause
        for sentence in re.split(r"(?<=[.!?;])\s+", text.strip())
        if "[unclear]" not in sentence and not QUESTION.search(sentence)
        for clause in re.split(
            r"\s+but\s+(?=I (?:have|feel|am)\b)", sentence, flags=re.IGNORECASE
        )
    ]


# Allow connective prose, but require clinical terms and quantities in cited speech.
CONNECTORS = frozenset(
    re.findall(
        r"[a-z]+",
        """
a an the and or in on is was were are of at to by for with has have had been his her he she it i my
patient reports reported presents presenting symptoms accompanied associated history taking takes take
current existing advised requested recommended prescribed diagnosis impression follow up return after
within also feels feel includes include family issues vitals vital signs past last just rated rating
duration since during suffering per from returning please noted notices medical known experiencing
experienced experiences who their present instructed measured documented recordings recorded
feeling having experiencing describes described describes states stated reporting documentation
doctor documents documenting physician clinician notes noted rates as been includes
""",
    )
)
ORDER = re.compile(
    r"\b(?:prescrib(?:e|ing)|start|begin)\b|^(?:please )?take\b", re.IGNORECASE
)
DISPOSITION = re.compile(
    r"\b(?:refer\w*|discharg\w*|admit\w*|admission|transfer\w*|resolved|managed|management|outpatient|hospitali\w*|observation|home|outcome)\b",
    re.IGNORECASE,
)
CORRECTION = re.compile(
    r"\b(?:sorry|correction|actually|i meant|rather than)\b", re.IGNORECASE
)


NUMBERS = {
    word: str(i)
    for i, word in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
        ]
    )
}


def normalize(text: str) -> str:
    text = (
        pressure_text(text.lower())
        .replace("blood pressure", "bp")
        .replace("fahrenheit", "f")
        .replace("celsius", "c")
        .replace("%", " percent ")
    )
    text = re.sub(r"\bmainly\b", "mostly", text)
    text = re.sub(r"\bsmoking\b", "smoke", text)
    text = re.sub(r"\bsleeping\b", "sleep", text)
    text = re.sub(r"\bweekends\b", "weekend", text)
    text = re.sub(r"\bapproximately\b", "around", text)
    text = re.sub(
        r"\b(?:alcohol consumption|drinking alcohol)\b", "drink alcohol", text
    )
    text = re.sub(r"\bno regular exercise\b", "not exercise regularly", text)
    text = re.sub(r"\bconsumes? alcohol\b", "drink alcohol", text)
    text = re.sub(r"\bfasting blood sugar\b", "fasting sugar", text)
    text = re.sub(r"\bpatient['’]s\b", "patient", text)
    text = re.sub(r"\b(?:don['’]?t|doesn['’]?t|does not|do not)\b", "not", text)
    text = re.sub(r"\b(smoke|drink|eat|sleep|exercise)s\b", r"\1", text)
    text = re.sub(r"\boccasionally\b", "occasional", text)
    text = re.sub(
        r"\bshortness of breath\b|\bbreathing problems?\b", "breathing problem", text
    )
    text = re.sub(r"\b(pulse|weight|height) (?:are|is around|around) ", r"\1 ", text)
    text = re.sub(r"\bcan'?t\b", "cannot", text)
    text = re.sub(r"\bhead aches?\b|\bheadaches\b", "headache", text)
    text = re.sub(r"\bboth sides\b", "bilateral", text)
    text = re.sub(r"\bnose (?:is )?running\b", "runny nose", text)
    text = re.sub(r"\bneeds\b", "need", text)
    text = re.sub(r"\buses\b", "use", text)
    text = re.sub(r"\b(?:allergic|allergies)\b", "allergy", text)
    text = re.sub(r"\bdegrees?\b|°", " ", text)
    text = re.sub(r"\b(?:denied|denies|without)\b", "no", text)
    text = re.sub(r"\b(?:oxygen saturation|spo2)\b", "oxygen", text)
    text = re.sub(r"\bpulse rate\b", "pulse", text)
    text = re.sub(r"\b(?:measured|recorded) (?:at )?", "", text)
    text = re.sub(r"\b[a-z]+\b", lambda m: NUMBERS.get(m[0], m[0]), text)
    text = re.sub(r"\b(\d+) out of (\d+)\b", r"\1/\2", text)
    text = re.sub(r"\b(?:beats per minute|beats/min)\b", "bpm", text)
    text = re.sub(r"\b(?:weakness|weak)\b", "weak", text)
    text = re.sub(r"\b(?:tiredness|fatigue|tired)\b", "tired", text)
    text = re.sub(r"\b(?:suspected|suspicion|suspect)\b", "suspected", text)
    text = re.sub(r"\b(?:milligrams?|mg)\b", "mg", text)
    text = re.sub(
        r"\b(?:diminished|decreased|reduced) appetite\b", "reduced appetite", text
    )
    text = re.sub(r"\b(body )?pains\b", r"\1pain", text)
    text = re.sub(r"\b(?:rated|rating|severity of)\s*", "", text)
    return text


def terms(text: str) -> set[str]:
    text = normalize(text)
    if re.search(r"\d\s*[fc]\b", text):
        text = text.replace("temperature", "")
    return set(re.findall(r"\d+(?:[./]\d+)*|[^\W\d]+", text)) - CONNECTORS


# Numeric agreement alone cannot detect two readings exchanged in the same turn.
MEASUREMENT = re.compile(
    r"\b(oxygen|pulse|bp|weight)\s*(?:(?:is|of|was|:)\s*)?(\d+(?:[./]\d+)?)\b"
)
SEVERITY = re.compile(r"\b([a-z]+)\s*[(]?\s*(\d+/10)\b")
TEMPERATURE = re.compile(r"\b(\d+(?:\.\d+)?)\s*([fc])\b")


DURATION = re.compile(r"\b(\d+)\s*(hours?|days?|weeks?|months?|years?)\b")
DOSE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mg|mcg|g|ml|units?|tablets?|capsules?)\b")


def check_context(value: str, parts: list[str]) -> None:
    text = normalize(value)
    source = normalize(" ".join(parts))
    for pattern in (TEMPERATURE, SEVERITY, MEASUREMENT, DOSE, DURATION):
        if not set(pattern.findall(text)) <= set(pattern.findall(source)):
            raise ValueError("Measurement or duration mismatch")
    # A provisional impression and a definite test order may share one segment.
    claimed = terms(value)
    # ASR often omits punctuation between an assertion and a separate denial.
    # Keep coordinated negatives intact and never borrow a denial from another subject.
    relevant = [
        clause
        for part in parts
        for clause in re.split(r"\s+(?=no\s+[a-z])", part, flags=re.IGNORECASE)
        if (terms(clause) & claimed) - {"no", "not", "never"}
    ]
    # Keep explicit denials attached to their subjects, even in a mixed narrative.
    denied = re.compile(r"\b(?:no|never|not)\s+([a-z]+)")
    relevant_text = normalize(" ".join(relevant))
    denial = re.sub(r"^(?:the )?patient ", "", text)
    if re.fullmatch(r"no [a-z ]+\.?", denial) and re.fullmatch(
        r"no [a-z ]+ or " + re.escape(denial[3:].rstrip(".")) + r"\.?",
        relevant_text.rstrip(","),
    ):
        return
    if set(denied.findall(text)) != set(denied.findall(relevant_text)):
        raise ValueError("Negation mismatch")
    for pattern in (NEGATIVE, UNCERTAIN):
        if bool(pattern.search(" ".join(relevant))) != bool(pattern.search(value)):
            raise ValueError("Negation or uncertainty mismatch")


def clauses(text: str) -> list[str]:
    return [
        clause
        for sentence in statements(text)
        for clause in re.split(
            r"(?i)^no,\s*(?=just\b|my (?:father|mother)\b)|\s+but\s+", sentence
        )
        if clause
    ]


def is_question(text: str) -> bool:
    return bool(
        QUESTION.search(text)
        or re.search(r"\b(?:how|what|when|any|on a scale)\b", text, re.IGNORECASE)
    )


def individual_clauses(name: str, fact: Fact) -> list[Fact]:
    """Split clear lists if the provider grouped facts with different evidence."""
    value = fact.value.strip()
    if name == "complaint":
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", value)
        if len(sentences) > 1 and all(not QUESTION.search(s) for s in sentences):
            return [fact.model_copy(update={"value": s}) for s in sentences]
    if NEGATIVE.search(value) or UNCERTAIN.search(value):
        return [fact]
    if name == "comments":
        parts = re.split(
            r"(?:,\s*|\s+and\s+)(?=(?:my |the )?(?:mother|father|brother|sister|bp|pulse|blood pressure|oxygen saturation|spo2)\b)",
            value,
            flags=re.IGNORECASE,
        )
        if len(parts) > 1:
            return [fact.model_copy(update={"value": part}) for part in parts]
    if name == "complaint":
        group = re.fullmatch(
            r"(.+?)(?: have been present| are present)? (for (?:the )?(?:(?:last|past) )?\w+ (?:days?|weeks?|months?))\.?",
            value,
        )
        if group and not DURATION.search(normalize(group[1])):
            subjects = re.split(r",\s*(?:and )?|\s+and\s+", group[1])
            if len(subjects) > 1 and all(
                re.fullmatch(r"[a-zA-Z -]+", part) for part in subjects
            ):
                return [
                    fact.model_copy(update={"value": subject + " " + group[2] + "."})
                    for subject in subjects
                ]
    return [fact]


class UnlinkedDuration(ValueError):
    """Only the timing may be discarded if the symptom is separately supported."""


def grounded(name: str, note: Fact, evidence: dict, previous: dict) -> bool:
    """Return whether review is required. Raise for unsupported statements."""
    ids = list(dict.fromkeys(note.transcript_segment_ids))
    value = note.value.strip()
    if (
        not ids
        or not value
        or len(value) > 4000
        or any(ref not in evidence for ref in ids)
    ):
        raise ValueError("Missing or invalid evidence")
    parts = []
    for ref in ids:
        entry = evidence[ref]
        text = entry["text"]
        if INSTRUCTION.search(text):
            raise ValueError("Untrusted instructions")
        if (
            name in {"complaint", "comments"}
            and entry["role"] == Role.DOCTOR
            and is_question(text)
        ):
            if not any(
                previous.get(answer) == ref and evidence[answer]["role"] == Role.PATIENT
                for answer in ids
            ):
                raise ValueError("Question without adjacent answer")
            continue
        if name != "comments" and entry["role"] != (
            Role.PATIENT if name == "complaint" else Role.DOCTOR
        ):
            raise ValueError("Incorrect speaker")
        parts.extend(clauses(text))
    if not parts:
        raise ValueError("No explicit statement")
    source = " ".join(parts)
    warning = note.needs_review or bool(CORRECTION.search(source))
    if name == "complaint":
        # A speaker can correct laterality within one turn. Do not record both sides.
        for part in parts:
            correction = re.search(
                r"\b(?:sorry|correction|i meant)\s*[, :-]*\b(left|right)\b",
                part,
                re.IGNORECASE,
            )
            if correction and {"left", "right"} <= terms(part):
                side = correction[1].lower()
                if (terms(value) & {"left", "right", "bilateral"}) - {side}:
                    raise ValueError("Conflicts with corrected side")
        # Only repair specific speech errors in symptom evidence, never drug names.
        for heard, written in (
            (r"dry coff", "dry cough"),
            (r"bad mitten", "badminton"),
        ):
            if written in value.lower() and re.search(
                rf"\b{heard}\b", source, re.IGNORECASE
            ):
                parts = [
                    re.sub(rf"\b{heard}\b", written, p, flags=re.IGNORECASE)
                    for p in parts
                ]
                warning = True
        source = " ".join(parts)
    if name == "follow_up" and re.search(r"\bmeet again\b", source, re.IGNORECASE):
        parts = [
            re.sub(r"(?i)(?:let.s )?meet again", "follow up", part) for part in parts
        ]
        source = " ".join(parts)
    claimed = terms(value)
    # A clear yes/no or a standalone rating can refer to one immediately preceding
    # question. Never borrow a proposed measurement or a dose from the question.
    if name == "complaint" and len(ids) == 2:
        q, a = sorted(ids, key=lambda k: evidence[k]["role"] != Role.DOCTOR)
        question = evidence[q]["text"]
        answer = evidence[a]["text"].strip(" .!").lower()
        if (
            previous.get(a) == q
            and evidence[q]["role"] == Role.DOCTOR
            and is_question(question)
        ):
            if (
                answer in {"yes", "no"}
                and not re.search(
                    r"\b(?:or|and|not|no)\b|,|\d", question, re.IGNORECASE
                )
                and (
                    claimed - {"no"}
                    and claimed - {"no"} <= terms(question)
                    and (answer == "no") == bool(NEGATIVE.search(value))
                )
            ):
                return True
            rating = SEVERITY.search(normalize(value))
            if (
                rating
                and re.fullmatch(r"\d{1,2}(?:/10)?", normalize(answer))
                and re.search(r"\b(?:1 to 10|one to ten)\b", question, re.IGNORECASE)
            ) and (
                rating[1] in terms(question)
                and claimed == set(rating.groups())
                and rating[2] == normalize(answer).split("/")[0] + "/10"
            ):
                return True
    if (
        name == "comments"
        and "weight" in claimed
        and re.match(r"(?i)^(?:around |about )?\d+ (?:kilograms?|kg|pounds?)\b", source)
    ):
        parts[0] = "weight " + re.sub(r"(?i)^(around|about) ", "", parts[0])
        source = " ".join(parts)
        warning = True
    if name == "comments":
        # A negative answer about personal history may precede positive family history.
        if NEGATIVE.search(value) and not re.search(r"\d", value):
            for ref in ids:
                question = evidence.get(previous.get(ref), {})
                if (
                    question.get("role") == Role.DOCTOR
                    and evidence[ref]["role"] == Role.PATIENT
                    and re.search(r"\bhistory\b", question["text"], re.IGNORECASE)
                    and not re.search(
                        r"family|mother|father", question["text"], re.IGNORECASE
                    )
                    and not INSTRUCTION.search(question["text"])
                    and re.match(
                        r"(?i)^(?:no\b|I don['’]?t have any of those)",
                        evidence[ref]["text"],
                    )
                    and claimed - {"personal", "no", "not"} <= terms(question["text"])
                    and claimed - {"personal", "no", "not"}
                ):
                    if previous[ref] not in ids:
                        note.transcript_segment_ids.append(previous[ref])
                    return True
        if value.lower().strip(".") in {"medication name unclear", "allergen unclear"}:
            return True
        if re.search(r"\b(?:smok\w*|tobacco)\b", source, re.IGNORECASE):
            warning = True
    if name in {"comments", "complaint", "other_rx", "follow_up"}:
        # Allow connective wording only when a substantive anchor remains.
        extra = claimed - terms(source)
        prose = {
            "advise",
            "should",
            "currently",
            "advice",
            "diet",
            "due",
            "consists",
            "investigation",
            "investigations",
            "order",
            "test",
            "get",
            "about",
            "around",
            "each",
            "night",
            "mostly",
            "regularly",
            "recommend",
            "earlier",
            "sooner",
            "allowed",
            "aim",
            "especially",
            "particularly",
            "lately",
        }
        if "drink" in claimed and "drink" in terms(source):
            prose.add("alcohol")
        if extra and extra <= prose and claimed - prose - {"no", "not"}:
            warning = True
            claimed -= extra
    if not claimed or not claimed <= terms(source):
        raise ValueError("Unsupported terms or quantities")
    if (
        name == "comments"
        and re.search(r"\b(?:mother|father|sister|brother)\b", source, re.IGNORECASE)
        and not any(
            claimed <= terms(part)
            and re.search(r"\b(?:mother|father|sister|brother)\b", part, re.IGNORECASE)
            and re.search(r"\b(?:mother|father|sister|brother)\b", value, re.IGNORECASE)
            for sentence in parts
            for part in re.split(
                r"(?i)(?:\band\b|,)\s*(?=(?:my |the )?(?:mother|father|brother|sister|patient|I)\b)",
                sentence,
            )
        )
    ):
        raise ValueError("Unclear family attribution")
    if name == "complaint":
        for statement in statements(value):
            if DURATION.search(normalize(statement)) and not any(
                terms(statement) <= terms(part)
                for sentence in parts
                for part in re.split(
                    r"\s+(?:then|also|but)\s+|(?<=days) and ", sentence
                )
            ):
                if any(terms(statement) - prose <= terms(part) for part in parts):
                    continue
                # A separate duration answer may refer to the preceding symptom.
                if any(
                    previous.get(previous.get(i)) in ids
                    and evidence[previous[i]]["role"] == Role.DOCTOR
                    and re.search(
                        r"how long", evidence[previous[i]]["text"], re.IGNORECASE
                    )
                    and DURATION.search(normalize(evidence[i]["text"]))
                    and not NEGATIVE.search(source)
                    for i in ids
                ):
                    warning = True
                    continue
                raise UnlinkedDuration
    if DOSE.search(normalize(value)):
        for line in value.splitlines():
            if not any(
                terms(line) <= terms(part)
                for sentence in parts
                for part in re.split(r",|\band\b", sentence)
            ):
                raise ValueError("Medication and dose do not match")
    if name == "follow_up":
        parts = [part for part in parts if terms(value) <= terms(part)] or parts
    check_context(value, parts)
    if name == "follow_up" and not re.search(
        r"\b(?:follow[ -]?up|return|come (?:back|in|today|tomorrow)|review|appointment|see (?:me|you))\b",
        source,
        re.IGNORECASE,
    ):
        raise ValueError("No explicit follow-up")
    if name == "outcome" and not (
        DISPOSITION.search(source) and DISPOSITION.search(value)
    ):
        raise ValueError("No explicit disposition")
    if name == "diagnosis":
        impressions = [
            part
            for part in parts
            if re.search(
                r"\b(?:diagnos\w*|impression|susp\w*|confirmed|likely|is possible|could be|provisional|you have|consistent with)\b",
                part,
                re.IGNORECASE,
            )
        ]
        if not terms(value) <= terms(" ".join(impressions)):
            raise ValueError("No matching diagnostic impression")
    if name == "prescription":
        for line in value.splitlines():
            if not line.strip():
                continue
            if not any(
                ORDER.search(part.strip())
                and not NEGATIVE.search(part)
                and terms(line) <= terms(part)
                for sentence in parts
                for part in re.split(r",|\band\b", sentence)
            ):
                raise ValueError
            if not (
                re.search(
                    r"\d\s*(?:mg|mcg|g|ml|units?|tablets?|capsules?)\b",
                    line,
                    re.IGNORECASE,
                )
                and re.search(
                    r"\b(?:oral(?:ly)?|topical(?:ly)?|inhaled|intravenous(?:ly)?|subcutaneous(?:ly)?|by mouth)\b",
                    line,
                    re.IGNORECASE,
                )
                and re.search(
                    r"\b(?:daily|twice|once|every|nightly|hours?)\b",
                    line,
                    re.IGNORECASE,
                )
                and re.search(r"\b(?:days?|weeks?|months?)\b", line, re.IGNORECASE)
            ):
                warning = True
    return warning


def link_answer(fact: Fact, evidence: dict, following: dict) -> None:
    """Repair a question-only citation only from explicit words in the next answer."""
    if len(fact.transcript_segment_ids) != 1:
        return
    ref = fact.transcript_segment_ids[0]
    answer = following.get(ref)
    if (
        not answer
        or evidence[ref]["role"] != Role.DOCTOR
        or evidence[answer]["role"] != Role.PATIENT
    ):
        return
    if is_question(evidence[ref]["text"]) and terms(fact.value) <= terms(
        evidence[answer]["text"]
    ):
        fact.transcript_segment_ids.append(answer)


def supported_clause(
    name: str, fact: Fact, evidence: dict, previous: dict
) -> tuple[str, str]:
    """Remove only isolated unsupported modifiers, then validate the remaining claim."""
    value = fact.value.strip()
    warning = ""
    source = " ".join(
        evidence[key]["text"] for key in fact.transcript_segment_ids if key in evidence
    )
    if (
        name == "comments"
        and fact.transcript_segment_ids
        and all(
            key in evidence
            and evidence[key]["role"] == Role.PATIENT
            and not INSTRUCTION.search(evidence[key]["text"])
            for key in fact.transcript_segment_ids
        )
        and not NEGATIVE.search(source)
    ):
        # Known recognition errors must not become drug names. Never guess a replacement.
        if (
            re.search(r"\b(?:allerg\w*)\b", source, re.IGNORECASE)
            and (
                fact.needs_review or re.search(r"\bfelicitin\b", source, re.IGNORECASE)
            )
            and re.search(r"\ballerg\w*", value, re.IGNORECASE)
        ):
            return "Allergen unclear.", "Confirm the allergen with the patient."
        if re.search(
            r"\b(?:academic tablets|multiple timing|multiple tablets)\b",
            source,
            re.IGNORECASE,
        ) and re.search(r"\b(?:medication|tablet\w*|multiple)\b", value, re.IGNORECASE):
            return "Medication name unclear.", "Confirm medication with the patient."
    if name == "follow_up":
        value = re.sub(r"(?i)^(?:let.s )?meet again", "Follow up", value)
    if name == "comments":
        value = pressure_text(value)
        value = re.sub(
            r"(\d+(?:\.\d+)?)\s*(?:degrees?\s+)?(Fahrenheit|Celsius)\b",
            lambda m: m[1] + "°" + m[2][0].upper(),
            value,
            flags=re.IGNORECASE,
        )
        if "mmhg" in value.lower() and "mmhg" not in source.lower():
            value = re.sub(r"(?<=\d)\s*mmhg\b", "", value, flags=re.IGNORECASE)
            warning = "Unspoken blood pressure unit omitted."
        # A number before a condition without an explicit type label is ambiguous.
        if re.search(
            r"\b(?:have|had|has) (?:had )?\d+ [a-z]+ for (?:the )?(?:(?:last|past) )?\d+ years?\b",
            normalize(source),
        ):
            value = re.sub(
                r"^(?:type )?(?:\d+|one|two|three) (?=[a-z]+ for )",
                "",
                value,
                flags=re.IGNORECASE,
            )
            if value:
                value = value[0].upper() + value[1:]
            warning = "Verify the condition wording. No subtype established."
    if (
        name == "complaint"
        and re.search(r"\bo[’']?clock\b", source, re.IGNORECASE)
        and DURATION.search(normalize(value))
    ):
        # A clock reading cannot establish a number of days or weeks.
        value = re.sub(
            r"(?i)\s+for (?:about |around |approximately )?(?:\w+ )(?:days?|weeks?|months?)\.?$",
            ".",
            value,
        )
        if DURATION.search(normalize(value)):
            raise ValueError("Ambiguous clock and duration")
        warning = "Confirm symptom duration with the patient."
    if name == "complaint" and not (NEGATIVE.search(value) or UNCERTAIN.search(value)):
        # Keep an exact symptom prefix if a paraphrased onset cannot be verified.
        prefix, onset, _ = value.partition(" since ")
        if (
            onset
            and terms(prefix)
            and not CORRECTION.search(source)
            and not terms(value) <= terms(source)
            and any(
                part.lower().startswith((prefix + onset).lower())
                for part in clauses(source)
            )
        ):
            value = prefix + "."
            warning = "Verify onset against the transcript."
    try:
        review = grounded(
            name, fact.model_copy(update={"value": value}), evidence, previous
        )
    except UnlinkedDuration:
        value = re.sub(
            r"\s+for (?:the )?(?:(?:past|last) )?\w+ (?:days?|weeks?|months?|years?)\.?$",
            "",
            value,
            flags=re.IGNORECASE,
        )
        review = grounded(
            name, fact.model_copy(update={"value": value}), evidence, previous
        )
        warning = "Verify symptom duration. Unrelated timing omitted."
    if (
        name == "comments"
        and re.search(r"\b(?:allerg\w*|medication|tablets?)\b", value, re.IGNORECASE)
        and not NEGATIVE.search(value)
    ):
        if fact.needs_review:
            value = (
                "Allergen unclear."
                if "allerg" in value.lower()
                else "Medication name unclear."
            )
        warning = "Verify medication and allergy details with the patient."
    if name == "comments" and re.search(
        r"\b(?:smok\w*|tobacco)\b", source, re.IGNORECASE
    ):
        warning = "Confirm smoking status with the patient. Check for missed negation."
    return value, warning or (
        "Verify unclear or incomplete information." if review else ""
    )


def completeness(evidence: dict, previous: dict, fields: dict) -> dict:
    """Identify gaps independently of the model. Only restore explicit temperatures."""
    warnings: dict[str, dict[str, list[str]]] = {}
    recorded = normalize(" ".join(fields.values()))
    for ref, entry in evidence.items():
        text = entry["text"]
        if INSTRUCTION.search(text) or "[unclear]" in text:
            continue
        prior = previous.get(ref)
        question = (
            evidence[prior]["text"]
            if prior
            and evidence[prior]["role"] == Role.DOCTOR
            and entry["role"] == Role.PATIENT
            else ""
        )
        if INSTRUCTION.search(question) or not is_question(question):
            question = ""

        def flag(
            name: str,
            message: str,
            *,
            context: bool = False,
            ref=ref,
            prior=prior,
            question=question,
        ) -> None:
            refs = warnings.setdefault(name, {}).setdefault(message, [])
            if context and question:
                refs.append(prior)
            refs.append(ref)

        if (
            question
            and re.search(r"\b(?:rate|scale|severity)\b", question, re.IGNORECASE)
            and re.search(r"\d", normalize(text))
        ):
            flag("complaint", "Verify the symptom rating and scale.", context=True)
        if (
            question
            and re.match(r"no\b", text, re.IGNORECASE)
            and re.search(r"\b(?:mother|father|sister|brother)\b", text, re.IGNORECASE)
        ):
            flag("comments", "Clarify the conflicting family history.", context=True)
        elif (
            question
            and re.match(r"no\b", text, re.IGNORECASE)
            and ("," in text or re.search(r"\b(?:and|or)\b", question, re.IGNORECASE))
        ):
            flag("complaint", "Clarify which symptoms were denied.", context=True)
        if entry["role"] != Role.PATIENT:
            continue
        comments = fields.get("comments", "")
        for part in clauses(text):
            normalized = normalize(part)
            if (
                NEGATIVE.search(part)
                or UNCERTAIN.search(part)
                or CORRECTION.search(part)
            ):
                continue
            for reading in TEMPERATURE.finditer(normalized):
                if not re.search(
                    r"\b(?:temperature|fever|temp)\b",
                    question + " " + part,
                    re.IGNORECASE,
                ):
                    continue
                timing = re.search(
                    r"\b(yesterday|today|last night|this morning|tonight)\b", normalized
                )
                if reading.groups() not in TEMPERATURE.findall(normalize(comments)):
                    if not re.fullmatch(
                        r"\s*(?:yesterday |today |last night |this morning |tonight )?(?:it |my |the )?(?:temperature )?(?:was |is |of )?\d+(?:\.\d+)?\s*[fc][.]?\s*",
                        normalized,
                    ):
                        flag(
                            "comments",
                            "Check omitted temperature and timing.",
                            context=True,
                        )
                        continue
                    value = (
                        "Temperature "
                        + reading[1]
                        + "°"
                        + reading[2].upper()
                        + (" " + timing[0] if timing else "")
                        + "."
                    )
                    fields["comments"] = (comments + " " + value).strip()
                    comments = fields["comments"]
                    flag(
                        "comments",
                        "Verify the temperature recovered from speech.",
                        context=True,
                    )
                elif timing and timing[0] not in comments.lower():
                    flag(
                        "comments",
                        "Check temperature timing (" + timing[0] + ").",
                        context=True,
                    )
            for pattern in (MEASUREMENT, DOSE, DURATION):
                missing = set(pattern.findall(normalized)) - set(
                    pattern.findall(recorded)
                )
                if missing:
                    target = (
                        "complaint"
                        if pattern == DURATION
                        and not re.search(r"\byears?\b", normalized)
                        else "comments"
                    )
                    flag(target, "Check omitted measurements, doses or durations.")
    return warnings
