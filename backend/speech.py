"""Offline MLX Whisper model lifecycle. The worker process owns the model."""

import json
from pathlib import Path
import sys
import traceback

from .common import WorkerError


class SpeechWorker:
    def __init__(self):
        self.model = None

    def load(self, path):
        try:
            directory = Path(path).expanduser()
            if not directory.is_absolute():
                raise ValueError("Expected an absolute path")
            directory = directory.resolve(strict=True)
            config = json.loads((directory / "config.json").read_text())
            weights = next((directory / name for name in ("model.safetensors", "weights.safetensors")
                            if (directory / name).is_file()), None)
            if weights is None or not isinstance(config, dict) or config.pop("model_type", "whisper") != "whisper":
                raise ValueError("Expected an MLX Whisper directory")
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            raise WorkerError("INVALID_SPEECH_PATH") from error

        try:
            import mlx.core as mx
            import mlx.nn as nn
            from mlx_whisper.whisper import ModelDimensions, Whisper
        except ImportError as error:
            raise WorkerError("WHISPER_UNAVAILABLE") from error

        try:
            quantization = config.pop("quantization", None)
            model = Whisper(ModelDimensions(**config), dtype=mx.float16)
            tensors = mx.load(str(weights))
            if quantization:
                nn.quantize(model, **quantization, class_predicate=lambda name, layer: (
                    isinstance(layer, (nn.Linear, nn.Embedding)) and f"{name}.scales" in tensors
                ))
            # Alignment heads are optional metadata and vary by checkpoint.
            if "alignment_heads" in tensors:
                model.alignment_heads = tensors["alignment_heads"]
            else:
                tensors["alignment_heads"] = model.alignment_heads
            model.load_weights(list(tensors.items()), strict=True)
            model.eval()
            mx.eval(model.parameters())
            self.model = model
            # Encoder blocks discard attention scores. Fuse attention to avoid
            # materializing a large 1500 x 1500 score matrix per head.
            for block in model.encoder.blocks:
                block.attn.qkv_attention = _encoder_attention(mx, block.attn.n_head)
            mx.clear_cache()
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            raise WorkerError("SPEECH_LOAD_FAILED") from error
        return str(directory)

    def transcribe(self, pcm):
        import base64
        import numpy as np

        if self.model is None:
            raise WorkerError("SPEECH_NOT_LOADED")
        if not isinstance(pcm, str) or len(pcm) > 1_280_000:
            raise WorkerError("INVALID_AUDIO")
        try:
            samples = np.frombuffer(base64.b64decode(pcm, validate=True), dtype="<i2")
        except ValueError as error:
            raise WorkerError("INVALID_AUDIO") from error
        if samples.size < 3200 or np.max(np.abs(samples.astype(np.int32))) < 128:
            return ""

        import mlx.core as mx
        from mlx_whisper.audio import log_mel_spectrogram, pad_or_trim
        from mlx_whisper.decoding import decode

        audio = samples.astype(np.float32) / 32768
        # A worker processes a single request at a time. Restore the original
        # encoder positions even if a short-window decode fails.
        encoder = self.model.encoder
        positions = encoder._positional_embedding
        full = positions.shape[0] * 320

        def recognize(length):
            mel = log_mel_spectrogram(pad_or_trim(mx.array(audio), length=length),
                                      n_mels=self.model.dims.n_mels)
            encoder._positional_embedding = positions[:length // 320]
            try:
                return decode(self.model, mel, language="ko", task="transcribe",
                              without_timestamps=True, temperature=0.0,
                              sample_len=min(224, 16 + samples.size // 1600))
            finally:
                encoder._positional_embedding = positions

        short = samples.size <= 12 * 16000 and full > 16 * 16000
        result = recognize(16 * 16000 if short else full)
        if short and (result.avg_logprob < -1 or result.compression_ratio > 2.4
                      or len(result.tokens) >= 16 + samples.size // 1600):
            result = recognize(full)
        if result.no_speech_prob > 0.6 and result.avg_logprob < -1.0:
            return ""
        return result.text.strip()


def _encoder_attention(mx, heads):
    def attention(q, k, v, mask=None):
        def split(x):
            return x.reshape(*x.shape[:2], heads, -1).transpose(0, 2, 1, 3)

        out = mx.fast.scaled_dot_product_attention(
            split(q), split(k), split(v), scale=(q.shape[-1] // heads) ** -0.5, mask=mask,
        )
        return out.transpose(0, 2, 1, 3).reshape(q.shape), None

    return attention
