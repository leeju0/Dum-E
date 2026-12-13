from contextlib import closing
import json
from pathlib import Path
import re
import sys
import traceback

from .common import SUMMARY_CANCELLED, WorkerError

SUMMARY_INPUT_TOKENS = 9216
JSON_FENCE = re.compile(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", re.IGNORECASE | re.DOTALL)


def read_json_object(output):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return fields

    output = output.strip()
    fence = JSON_FENCE.fullmatch(output)
    if fence:
        output = fence[1]
    try:
        decoded = json.loads(output, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return None
    return decoded if isinstance(decoded, dict) else None


class ModelRuntime:
    def __init__(self):
        self.model = None
        self.tokenizer = None

    def load(self, path):
        try:
            directory = Path(path).expanduser()
            if not directory.is_absolute():
                raise ValueError("Expected an absolute path")
            directory = directory.resolve(strict=True)
            if not directory.is_dir() or not (directory / "config.json").is_file():
                raise ValueError("Expected an MLX model directory")
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            raise WorkerError("INVALID_MODEL_PATH") from error
        try:
            from mlx_lm import load, stream_generate
            from mlx_lm.sample_utils import make_sampler
        except ImportError as error:
            raise WorkerError("MLX_UNAVAILABLE") from error
        try:
            self.model, self.tokenizer = load(str(directory))
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            raise WorkerError("MODEL_LOAD_FAILED") from error
        self.stream_generate = stream_generate
        self.sampler = make_sampler(temp=0.3)
        return str(directory)

    def encode_messages(self, messages):
        return self.tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            return_dict=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )

    def generate_json(self, messages, max_tokens, cancel_path, error_code):
        sentinel = Path(cancel_path)
        if not sentinel.is_absolute() or not sentinel.is_file():
            raise WorkerError(SUMMARY_CANCELLED)
        tokens = self.encode_messages(messages)
        if len(tokens) > SUMMARY_INPUT_TOKENS:
            raise WorkerError(error_code)
        chunks = []
        finished = False

        def check_cancelled(*_progress):
            if not sentinel.is_file():
                raise WorkerError(SUMMARY_CANCELLED)

        with closing(self.stream_generate(
            self.model, self.tokenizer, prompt=tokens, max_tokens=max_tokens,
            prompt_progress_callback=check_cancelled,
        )) as stream:
            for chunk in stream:
                check_cancelled()
                chunks.append(chunk.text)
                finished = chunk.finish_reason == "stop"
        if not finished:
            raise WorkerError(error_code)
        decoded = read_json_object("".join(chunks))
        if decoded is None:
            raise WorkerError(error_code)
        return decoded
