import json

from .common import UNPAIRED_SURROGATE, WorkerError
from .prompts import profile as prompts

PROFILE_EXTRACTION_UNAVAILABLE = "PROFILE_EXTRACTION_UNAVAILABLE"
PROFILE_SYNTHESIS_UNAVAILABLE = "PROFILE_SYNTHESIS_UNAVAILABLE"
PROFILE_EXPLICIT_FIELDS = {
    ("identity", "name"),
    ("identity", "occupation"),
    ("identity", "affiliation"),
    ("addressing", "preferred_name"),
    ("tone", "formality"),
    ("language", "default_language"),
}
PROFILE_TREND_FIELDS = {
    ("preference", "spending_style"),
    ("preference", "content_taste"),
    ("preference", "food_taste"),
    ("preference", "color_taste"),
    ("preference", "recurring_interest"),
    ("value", "priority_criteria"),
    ("value", "risk_tendency"),
    ("value", "personal_values"),
    ("work_style", "learning_style"),
    ("work_style", "decision_style"),
    ("work_style", "schedule_style"),
    ("work_style", "communication_style"),
    ("format", "answer_format"),
}


def extract_profile(runtime, user_input, existing_items, cancel_path, recent=()):
    if runtime.model is None:
        raise WorkerError("MODEL_NOT_LOADED")
    if (
        not isinstance(user_input, str)
        or not user_input.strip()
        or not isinstance(existing_items, list)
        or not isinstance(cancel_path, str)
        or any(not isinstance(item, dict) for item in existing_items)
    ):
        raise WorkerError("INVALID_REQUEST")
    existing = []
    for item in existing_items[:30]:
        record = {
            key: item.get(key)
            for key in ("id", "category", "tag", "gist", "text", "kind", "evidenceCount")
        }
        for key in ("gist", "text"):
            if isinstance(record[key], str):
                record[key] = record[key][:300]
        existing.append(record)
    context = {
        "recentUserMessages": [m[:500] for m in recent[-5:]],
        "currentUserMessage": user_input,
    }
    route = runtime.generate_json([
        {"role": "system", "content": prompts.CLASSIFY},
        {"role": "user", "content": json.dumps({"currentUserMessage": user_input}, ensure_ascii=False)},
    ], 64, cancel_path, PROFILE_EXTRACTION_UNAVAILABLE)
    if not isinstance(route.get("has_persona"), bool):
        raise WorkerError(PROFILE_EXTRACTION_UNAVAILABLE)
    if route.get("one_turn_only") is True or not route["has_persona"]:
        return '{"items":[]}'
    return profile_operations(runtime, context, existing, cancel_path)


def profile_operations(runtime, context, existing, cancel_path):
    source = json.dumps({
        "scalarTags": sorted(tag for _, tag in PROFILE_EXPLICIT_FIELDS),
        "trendTags": sorted(tag for _, tag in PROFILE_TREND_FIELDS),
        "tagHints": prompts.TAG_HINTS,
        "existingProfile": existing, **context,
    }, ensure_ascii=False)
    decoded = runtime.generate_json(
        [{"role": "system", "content": prompts.EXTRACT}, {"role": "user", "content": source}],
        1200, cancel_path, PROFILE_EXTRACTION_UNAVAILABLE,
    )
    if not isinstance(decoded.get("items"), list) or len(decoded["items"]) > 8:
        raise WorkerError(PROFILE_EXTRACTION_UNAVAILABLE)
    normalized = []
    fields = {tag: category for category, tag in PROFILE_EXPLICIT_FIELDS | PROFILE_TREND_FIELDS}
    for item in decoded["items"]:
        if isinstance(item, dict) and isinstance(item.get("tag"), str):
            tag = item["tag"].strip()
            if "/" in tag:
                category, tag = map(str.strip, tag.split("/", 1))
                if fields.get(tag) == category:
                    item["tag"] = tag
            if tag in fields:
                category = fields[tag]
                item.setdefault("category", category)
                trend = (category, tag) in PROFILE_TREND_FIELDS
                # The aggregator owns trend updates, even for a direct correction.
                if trend and item.get("action") in ("add", "update"):
                    item["action"] = "observe"
                item.setdefault("action", "observe" if trend else "add")
        if not isinstance(item, dict) or set(item) != {"action", "basis", "category", "tag", "text"}:
            raise WorkerError(PROFILE_EXTRACTION_UNAVAILABLE)
        if not all(isinstance(item[key], str) for key in item):
            raise WorkerError(PROFILE_EXTRACTION_UNAVAILABLE)
        item = {key: value.strip() for key, value in item.items()}
        repeated_category = f"{item['category']}_"
        if item["tag"].startswith(repeated_category):
            item["tag"] = item["tag"][len(repeated_category):]
        action, basis = item["action"], item["basis"]
        field = (item["category"], item["tag"])
        allowed_field = field in PROFILE_EXPLICIT_FIELDS or field in PROFILE_TREND_FIELDS or (
            item["category"] == "constraint" and 0 < len(item["tag"]) <= 40
        )
        valid = allowed_field and basis in {"explicit", "inferred"}
        if action in {"add", "update"}:
            valid &= basis == "explicit" and (
                field in PROFILE_EXPLICIT_FIELDS or item["category"] == "constraint"
            ) and bool(item["text"])
        elif action == "observe":
            valid &= field in PROFILE_TREND_FIELDS and bool(item["text"])
        elif action == "delete":
            valid &= basis == "explicit" and not item["text"] and any(
                (record["category"], record["tag"]) == field for record in existing
            )
        else:
            valid = False
        if not valid or len(item["text"]) > 300 or UNPAIRED_SURROGATE.search(item["text"]):
            raise WorkerError(PROFILE_EXTRACTION_UNAVAILABLE)
        normalized.append(item)
    return json.dumps({"items": normalized}, ensure_ascii=False)


def synthesize_profile(runtime, category, tag, observations, cancel_path):
    if runtime.model is None:
        raise WorkerError("MODEL_NOT_LOADED")
    if (
        not isinstance(category, str)
        or not isinstance(tag, str)
        or (category, tag) not in PROFILE_TREND_FIELDS
        or not isinstance(observations, list)
        or not observations
        or not isinstance(cancel_path, str)
    ):
        raise WorkerError("INVALID_REQUEST")
    normalized = []
    for observation in observations[-20:]:
        if not isinstance(observation, dict):
            raise WorkerError("INVALID_REQUEST")
        value = observation.get("value")
        basis = observation.get("basis")
        occurred_at = observation.get("occurredAt")
        if (
            not isinstance(value, str) or not value.strip()
            or basis not in {"explicit", "inferred"}
            or not isinstance(occurred_at, str) or not occurred_at
        ):
            raise WorkerError("INVALID_REQUEST")
        normalized.append({"value": value[:300], "basis": basis, "occurredAt": occurred_at})
    source = json.dumps({
        "category": category,
        "tag": tag,
        "observationsOldestFirst": normalized,
    }, ensure_ascii=False)
    decoded = runtime.generate_json(
        [{"role": "system", "content": prompts.SYNTHESIZE}, {"role": "user", "content": source}],
        500, cancel_path, PROFILE_SYNTHESIS_UNAVAILABLE,
    )
    if set(decoded) != {"gist", "text"}:
        raise WorkerError(PROFILE_SYNTHESIS_UNAVAILABLE)
    gist, text = decoded["gist"], decoded["text"]
    if (
        not isinstance(gist, str) or not isinstance(text, str)
        or not gist.strip() or not text.strip() or len(gist.strip()) > 40
        or len(text.strip()) > 600 or UNPAIRED_SURROGATE.search(gist + text)
    ):
        raise WorkerError(PROFILE_SYNTHESIS_UNAVAILABLE)
    return json.dumps({"gist": gist.strip(), "text": text.strip()}, ensure_ascii=False)
