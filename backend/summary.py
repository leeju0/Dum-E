from contextlib import closing
import json
from pathlib import Path
import re

from .common import CONVERSATION_TIME_PREFIX, SUMMARY_CANCELLED, WorkerError
from .prompts.summary import build_instruction
from .runtime import SUMMARY_INPUT_TOKENS
from .summary_validation import quoted_literals, read_summary, source_language, structured_literals

SUMMARY_OUTPUT_TOKENS = 4096
SUMMARY_UNAVAILABLE = "SUMMARY_UNAVAILABLE"
APP_GREETING = re.compile(
    r"\A(?:[ \t]*DUM-E[ \t]*\r?\n|"
    r"(?:안녕하세요[,.! ]+저는 DUM-E(?:입니다|라고 합니다)|Hello[,.! ]+(?:I am|I'm) DUM-E)[.!])\s*",
    re.IGNORECASE,
)


def summarize(runtime, user_input, assistant_output, cancel_path, allow_quotes=True):
    if runtime.model is None:
        raise WorkerError("MODEL_NOT_LOADED")
    if not isinstance(allow_quotes, bool) or not all(
        isinstance(value, str) for value in (user_input, assistant_output, cancel_path)
    ):
        raise WorkerError("INVALID_REQUEST")
    sentinel = Path(cancel_path)
    if not sentinel.is_absolute():
        raise WorkerError("INVALID_REQUEST")

    def check_cancelled(*_progress):
        if not sentinel.is_file():
            raise WorkerError(SUMMARY_CANCELLED)

    check_cancelled()
    user_input = CONVERSATION_TIME_PREFIX.sub("", user_input)
    assistant_output = CONVERSATION_TIME_PREFIX.sub("", assistant_output)
    assistant_body = APP_GREETING.sub("", assistant_output)
    original = {"user": user_input, "assistant": assistant_output}
    if any(character.isalnum() for character in assistant_body):
        original["assistant"] = assistant_body
    languages = {role: source_language(text) for role, text in original.items()}
    accepted = {}
    for retry in (False, True):
        check_cancelled()
        pending = {role: text for role, text in original.items() if role not in accepted}
        instruction = build_instruction(pending, languages, allow_quotes, retry)
        source = pending
        required_literals = None
        if retry:
            required_literals = {}
            for role, text in pending.items():
                required_literals[role] = list(dict.fromkeys([*quoted_literals(text), *structured_literals(text)]))
            source = {"source": pending, "required_literals": required_literals}
        source_message = {"role": "user", "content": json.dumps(source, ensure_ascii=False)}
        tokens = runtime.encode_messages([{"role": "system", "content": instruction}, source_message])
        check_cancelled()
        if len(tokens) > SUMMARY_INPUT_TOKENS:
            break

        chunks = []
        finished = False
        with closing(runtime.stream_generate(
            runtime.model, runtime.tokenizer, prompt=tokens, max_tokens=SUMMARY_OUTPUT_TOKENS,
            prompt_progress_callback=check_cancelled,
        )) as stream:
            for chunk in stream:
                check_cancelled()
                chunks.append(chunk.text)
                finished = chunk.finish_reason == "stop"
        if finished:
            accepted.update(read_summary("".join(chunks), pending, languages, allow_quotes, required_literals))
        check_cancelled()
        if accepted.keys() == original.keys():
            return json.dumps({role: accepted[role] for role in original}, ensure_ascii=False)
    raise WorkerError(SUMMARY_UNAVAILABLE)
