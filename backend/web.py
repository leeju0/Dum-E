import json
import re

from .common import WorkerError
from .prompts.web import SEARCH_PLAN, WEB_SUMMARY
from .runtime import SUMMARY_INPUT_TOKENS


def plan_search(runtime, messages, now, cancel_path):
    history = [{"role": m["role"], "text": m["content"][-350:]} for m in messages[-5:-1]]
    data = {"now": now, "history": history, "question": messages[-1]["content"][:2400]}
    error = "SEARCH_PLAN_FAILED"
    result = runtime.generate_json([
        {"role": "system", "content": SEARCH_PLAN},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ], 128, cancel_path, error)
    if result.get("needs_search") is False:
        return ""
    query = result.get("search_query")
    if (result.get("needs_search") is not True or not isinstance(query, str)
            or not 1 <= len(query.strip()) <= 180
            or "비밀번호" in query
            or re.search(r"[@\x00-\x1f<>]|https?://|(?:\d[- ]?){10}|(?:password|api[_ -]?key|sk-)", query, re.I)):
        raise WorkerError(error)
    return query.strip()


def summarize_web(runtime, question, query, pages, cancel_path):
    def prompt(group):
        data = {"question": question[:1200], "query": query, "sources": group}
        return [{"role": "system", "content": WEB_SUMMARY},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")}]

    groups, group = [], {}
    for i, page in enumerate(pages[:5], 1):
        key = f"REF{i}"
        entry = {"title": page["title"], "content": page["content"][:6000]}
        if group and len(runtime.encode_messages(prompt({**group, key: entry}))) > SUMMARY_INPUT_TOKENS:
            groups.append(group)
            group = {}
        group[key] = entry
    if group:
        groups.append(group)
    evidence = []
    for group in groups:
        try:
            result = runtime.generate_json(prompt(group), 600, cancel_path, "WEB_SUMMARY_FAILED")
        except WorkerError as error:
            if str(error) != "WEB_SUMMARY_FAILED":
                raise
            result = {}
        for key, entry in group.items():
            value = result.get(key)
            if value != "" and (not isinstance(value, str) or value.strip() not in entry["content"]):
                value = entry["content"][:650]
            if isinstance(value, str) and value.strip():
                value = re.sub(r"\[REF\d+\]", "", value)
                lead = entry["content"][:350].strip()
                if len(lead) > 60 and lead not in value and value not in lead:
                    value = lead + "\n" + value
                elif len(lead) > 60 and value in lead:
                    value = lead
                evidence.append(f"[{key}] {entry['title']}\n{value[:1000]}")
    return "\n\n".join(evidence)
