"""Read older JSONB records without rewriting an approved document."""

from app.schemas.documents import ClinicalContent, ClinicalField

GROUPS = {
    "complaint": (
        "complaints",
        "onset",
        "progression",
        "associated_symptoms",
        "relevant_negatives",
    ),
    "diagnosis": ("provisional_diagnosis", "confirmed_diagnosis"),
    "prescription": ("prescriptions",),
    "follow_up": ("follow_up",),
    "other_rx": ("investigations", "advice"),
    "comments": (
        "existing_conditions",
        "previous_surgeries",
        "family_history",
        "allergies",
        "medications",
        "temperature",
        "temperature_unit",
        "blood_pressure",
        "pulse",
        "spo2",
        "weight",
        "examination_findings",
    ),
}


def entries(content: dict, keys) -> list[tuple[str, dict]]:
    result = []
    for key in keys:
        section = content.get(key)
        if not section:
            continue
        label = key.replace("_", " ").capitalize()
        rows = section if isinstance(section, list) else [{"": section}]
        for i, row in enumerate(rows, 1):
            for sub, item in row.items():
                if not item or item.get("state") == "MISSING":
                    continue
                name = f"{label} {i} · {sub}" if sub else label
                value = item["value"]
                if item["state"] == "UNCERTAIN":
                    value = "Uncertain — " + value
                elif item["state"] == "DENIED":
                    value = "Denied"
                result.append((f"{name}: {value}", item))
    return result


def narrative(content: dict) -> dict:
    if set(content) <= set(ClinicalContent.model_fields) | {"_original"}:
        return content
    result = {"_original": content}
    for name, keys in GROUPS.items():
        parts = entries(content, keys)
        if not parts:
            continue
        items = [item for _, item in parts]
        text = "\n".join(line for line, _ in parts)
        ids = list(
            dict.fromkeys(
                ref for item in items for ref in item.get("transcript_segment_ids", [])
            )
        )
        warnings = list(
            dict.fromkeys(
                item["verification_warning"]
                for item in items
                if item.get("verification_warning")
            )
        )
        result[name] = ClinicalField(
            value=text,
            source="AI" if all(item["source"] == "AI" for item in items) else "MANUAL",
            locked=True,
            transcript_segment_ids=ids,
            review_status="REVIEWED"
            if all(item["review_status"] == "REVIEWED" for item in items)
            else "UNREVIEWED",
            verification_warning=" ".join(warnings)[:500] or None,
        ).model_dump(mode="json", exclude_none=True)
    return result
