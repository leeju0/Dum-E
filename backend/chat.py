from contextlib import closing
from pathlib import Path

from .common import CONVERSATION_TIME_PREFIX, WorkerError
from .prompts.chat import build_messages, system_instruction

CHAT_INPUT_TOKENS = 16384
WEB_CONTEXT_TOKENS = 6144
CHAT_OUTPUT_TOKENS = 4096


def fit_context(prompt, base_tokens, profile, memories):
    fields = ("category", "tag", "gist", "text", "kind", "evidenceCount", "updatedAt")
    records = [{key: item.get(key) for key in fields} for item in profile]
    if not records and not memories:
        return base_tokens

    # Usually all context fits. Avoid re-tokenizing the full history for every item.
    full = prompt(memories, records)
    if len(full) <= CHAT_INPUT_TOKENS:
        return full
    if len(records) + len(memories) == 1:
        return base_tokens

    # Keep priority order and skip oversized items without dropping later small ones.
    tokens = base_tokens
    selected_profile = []
    for record in records:
        candidate = prompt([], [*selected_profile, record])
        if len(candidate) <= CHAT_INPUT_TOKENS:
            selected_profile.append(record)
            tokens = candidate

    selected = []
    for note in memories:
        candidate = prompt([*selected, note], selected_profile)
        if len(candidate) <= CHAT_INPUT_TOKENS:
            selected.append(note)
            tokens = candidate
    return tokens


def chat(runtime, messages, assistant_name, on_delta=None, memories=None, current_time=None, profile=None, web=None, cancel_path=None):
    sentinel = Path(cancel_path) if cancel_path is not None else None

    def check_stopped(*_):
        if sentinel is not None and not sentinel.is_file():
            raise WorkerError("REPLY_STOPPED")

    check_stopped()
    if runtime.model is None:
        raise WorkerError("MODEL_NOT_LOADED")
    if not isinstance(messages, list) or not messages or len(messages) % 2 != 1:
        raise WorkerError("INVALID_MESSAGES")
    for index, message in enumerate(messages):
        role = "user" if index % 2 == 0 else "assistant"
        if (
            not isinstance(message, dict)
            or message.get("role") != role
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
            or (
                message.get("occurredAt") is not None
                and not isinstance(message["occurredAt"], str)
            )
        ):
            raise WorkerError("INVALID_MESSAGES")
    if profile is not None and (
        not isinstance(profile, list) or any(not isinstance(item, dict) for item in profile)
    ):
        raise WorkerError("INVALID_REQUEST")

    messages = messages[-5:]
    if not isinstance(current_time, str) or not current_time:
        current_time = messages[-1].get("occurredAt")
    instruction = system_instruction(assistant_name, current_time, web)
    if web and hasattr(runtime.tokenizer, "encode"):
        ids = runtime.tokenizer.encode(web, add_special_tokens=False)
        if len(ids) > WEB_CONTEXT_TOKENS:
            web = runtime.tokenizer.decode(ids[:WEB_CONTEXT_TOKENS])

    messages = [
        {**message, "content": CONVERSATION_TIME_PREFIX.sub("", message["content"])}
        if message["role"] == "assistant" else message
        for message in messages
    ]

    def prompt(notes, profile_items):
        check_stopped()
        return runtime.encode_messages(
            build_messages(instruction, messages, web, notes, profile_items),
        )

    while True:
        tokens = prompt([], [])
        if len(tokens) <= CHAT_INPUT_TOKENS:
            break
        if len(messages) == 1:
            raise WorkerError("MESSAGE_TOO_LONG")
        messages = messages[2:]

    tokens = fit_context(prompt, tokens, profile or [], memories or [])
    chunks = []
    with closing(runtime.stream_generate(
        runtime.model, runtime.tokenizer, prompt=tokens, max_tokens=CHAT_OUTPUT_TOKENS,
        sampler=runtime.sampler, prompt_progress_callback=check_stopped,
    )) as stream:
        for chunk in stream:
            check_stopped()
            if chunk.text:
                chunks.append(chunk.text)
                if on_delta is not None:
                    on_delta(chunk.text)
    reply = "".join(chunks).strip()
    if not reply:
        raise WorkerError("GENERATION_FAILED")
    return reply
