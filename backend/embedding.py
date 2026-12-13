from hashlib import sha256
from pathlib import Path
import sys
import traceback

from .common import KOREAN_PROSE, SUMMARY_CANCELLED, USER_NAME_QUERY, WorkerError

HD_BITS = 3008
HD_CHUNK_TOKENS = 256
HD_OVERLAP_TOKENS = 32
HD_INPUT_TYPES = {"tensor(int64)": "int64", "tensor(int32)": "int32"}


class EmbeddingWorker:
    def __init__(self):
        self.session = None
        self.tokenizer = None
        self.hd_index_key = ""

    def load(self, path):
        try:
            model = Path(path).expanduser()
            if not model.is_absolute():
                raise ValueError("Expected an absolute path")
            if model.is_dir():
                nested = model / "onnx" / "model.onnx"
                model = nested if nested.is_file() else model / "model.onnx"
            if model.suffix.lower() != ".onnx" or not model.is_file():
                raise ValueError("Expected an ONNX model file")
            model = model.resolve(strict=True)
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            raise WorkerError("INVALID_EMBEDDING_PATH") from error

        try:
            from onnxruntime import InferenceSession, disable_telemetry_events
        except ImportError as error:
            raise WorkerError("ONNX_RUNTIME_UNAVAILABLE") from error
        try:
            disable_telemetry_events()
            self.session = InferenceSession(str(model), providers=["CPUExecutionProvider"])
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            raise WorkerError("EMBEDDING_LOAD_FAILED") from error
        self.prepare_hd_encoder(model)
        return str(model)

    def prepare_hd_encoder(self, model):
        import numpy as np
        from tokenizers import Tokenizer

        self.tokenizer = None
        self.hd_index_key = ""
        tokenizer_file = model.parent / "tokenizer.json"
        if not tokenizer_file.is_file() and model.parent.name == "onnx":
            tokenizer_file = model.parent.parent / "tokenizer.json"
        inputs = {value.name: value.type for value in self.session.get_inputs()}
        output = next((value for value in self.session.get_outputs() if value.name == "last_hidden_state"), None)
        if (
            not tokenizer_file.is_file() or output is None or len(output.shape) != 3
            or not isinstance(output.shape[-1], int) or output.shape[-1] <= 0
            or not {"input_ids", "attention_mask"} <= inputs.keys() <= {"input_ids", "attention_mask", "token_type_ids"}
            or not set(inputs.values()) <= HD_INPUT_TYPES.keys()
        ):
            return
        try:
            tokenizer_data = tokenizer_file.read_bytes()
            tokenizer = Tokenizer.from_buffer(tokenizer_data)
            tokenizer.no_padding()
            tokenizer.no_truncation()
            special_tokens = tokenizer.encode("").ids
            if len(special_tokens) != 2:
                return
            projection = np.random.default_rng(0).standard_normal((output.shape[-1], HD_BITS), dtype=np.float32)
            key = sha256(b"dume-hd-bin-v1\0" + sha256(tokenizer_data).digest() + projection.astype("<f4").tobytes())
            with model.open("rb") as weights:
                for chunk in iter(lambda: weights.read(1024 * 1024), b""):
                    key.update(chunk)
        except Exception as error:
            print(f"HD-Bin encoder unavailable: {error}", file=sys.stderr)
            return
        self.tokenizer = tokenizer
        self.input_types = {name: HD_INPUT_TYPES[value_type] for name, value_type in inputs.items()}
        self.special_tokens = special_tokens
        self.projection = projection
        self.hd_index_key = key.hexdigest()

    def embed_hd(self, text, is_query, cancel_path=None):
        if self.tokenizer is None:
            raise WorkerError("HD_ENCODER_UNAVAILABLE")
        if not isinstance(text, str) or not text.strip() or not isinstance(is_query, bool):
            raise WorkerError("INVALID_REQUEST")
        prefix = self.tokenizer.encode("query:" if is_query else "passage:", add_special_tokens=False).ids
        packed = self.pack_hd_text(text, prefix, cancel_path)
        if is_query and USER_NAME_QUERY.search(text):
            name_lookup = "사용자가 자신의 이름을 소개했다." if KOREAN_PROSE.search(text) else "The user introduced themselves by name."
            packed.extend(self.pack_hd_text(name_lookup, prefix, cancel_path))
        return packed.hex()

    def pack_hd_text(self, text, prefix, cancel_path):
        import numpy as np

        tokens = self.tokenizer.encode(text, add_special_tokens=False).ids
        if not tokens:
            raise WorkerError("HD_EMBEDDING_FAILED")

        packed = bytearray()
        start_token, end_token = self.special_tokens
        for start in range(0, len(tokens), HD_CHUNK_TOKENS - HD_OVERLAP_TOKENS):
            if cancel_path is not None and not Path(cancel_path).is_file():
                raise WorkerError(SUMMARY_CANCELLED)
            end = start + HD_CHUNK_TOKENS
            ids = [start_token, *prefix, *tokens[start:end], end_token]
            values = {"input_ids": ids, "attention_mask": [1] * len(ids), "token_type_ids": [0] * len(ids)}
            inputs = {name: np.asarray([values[name]], dtype=dtype) for name, dtype in self.input_types.items()}
            hidden, = self.session.run(["last_hidden_state"], inputs)
            # Pool contextual token vectors, then apply the shared linear projection.
            bundle = hidden[0].mean(axis=0, dtype=np.float32)
            projected = bundle @ self.projection
            if not np.isfinite(projected).all() or not np.any(projected):
                raise WorkerError("HD_EMBEDDING_FAILED")
            packed.extend(np.packbits(projected >= 0).tobytes())
            if end >= len(tokens):
                break
        return packed
