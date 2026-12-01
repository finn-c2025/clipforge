from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
from scipy.io import wavfile

from ..config import FFMPEG_BIN
from ..models import WordTimestamp

_MODEL_LOCK = threading.RLock()
_MODELS: dict[str, Any] = {}
_PIPELINES: dict[str, Any] = {}


def get_whisper_model(model_size: str = "base") -> Any:
    with _MODEL_LOCK:
        if model_size not in _MODELS:
            from faster_whisper import WhisperModel

            threads = os.cpu_count() or 8
            _MODELS[model_size] = WhisperModel(
                model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=threads,
            )
        return _MODELS[model_size]


def _get_batched_pipeline(model_size: str = "base") -> Any:
    model = get_whisper_model(model_size)
    with _MODEL_LOCK:
        if model_size not in _PIPELINES:
            from faster_whisper import BatchedInferencePipeline

            _PIPELINES[model_size] = BatchedInferencePipeline(model=model)
        return _PIPELINES[model_size]


def _samples_to_mono_float32(samples: np.ndarray) -> np.ndarray:
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    if samples.dtype == np.int16:
        arr = samples.astype(np.float32) / 32768.0
    elif samples.dtype == np.int32:
        arr = samples.astype(np.float32) / 2147483648.0
    elif samples.dtype == np.uint8:
        arr = (samples.astype(np.float32) - 128.0) / 128.0
    else:
        arr = samples.astype(np.float32)
    return np.ascontiguousarray(np.clip(arr, -1.0, 1.0), dtype=np.float32)


def _load_audio_16k_float32(media_path: Path) -> np.ndarray:
    """Load 16kHz mono float32 audio directly so faster-whisper never invokes av.open()."""
    if media_path.suffix.lower() == ".wav":
        sr, samples = wavfile.read(str(media_path))
        if sr == 16000:
            return _samples_to_mono_float32(samples)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_wav = Path(tmpdir) / "audio_16k.wav"
        cmd = [
            FFMPEG_BIN,
            "-y",
            "-i",
            str(media_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(tmp_wav),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        _, samples = wavfile.read(str(tmp_wav))
        return _samples_to_mono_float32(samples)


def _extract_words(segments: Any, offset: float = 0.0, total_dur: float = 0.0, progress_cb: Optional[Callable[[float, str], None]] = None) -> list[WordTimestamp]:
    words: list[WordTimestamp] = []
    last_pct = -1.0
    for seg in segments:
        if progress_cb and total_dur > 0:
            frac = min(1.0, max(0.0, float(seg.end) / total_dur))
            pct = 68.0 + frac * 19.0
            if pct - last_pct >= 1.5:
                last_pct = pct
                progress_cb(pct, f"Transcribing speech ({int(frac * 100)}%)...")

        if not seg.words:
            text = (seg.text or "").strip()
            if text:
                words.append(
                    WordTimestamp(
                        word=text,
                        start=round(float(seg.start) + offset, 3),
                        end=round(float(seg.end) + offset, 3),
                    )
                )
            continue
        for w in seg.words:
            token = (w.word or "").strip()
            if not token:
                continue
            start = round(float(w.start) + offset, 3)
            end = round(max(float(w.end) + offset, start + 0.05), 3)
            words.append(WordTimestamp(word=token, start=start, end=end))
    return words


def _transcribe_chunk(
    model_size: str,
    chunk: np.ndarray,
    offset: float = 0.0,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> list[WordTimestamp]:
    if chunk.size < 1600:  # < 0.1s
        return []
    total_dur = len(chunk) / 16000.0
    if total_dur >= 5.0:
        try:
            pipe = _get_batched_pipeline(model_size)
            segments, _ = pipe.transcribe(
                chunk,
                batch_size=16,
                word_timestamps=True,
                beam_size=1,
            )
            return _extract_words(segments, offset=offset, total_dur=total_dur, progress_cb=progress_cb)
        except Exception:
            pass

    model = get_whisper_model(model_size)
    segments, _ = model.transcribe(
        chunk,
        vad_filter=True,
        word_timestamps=True,
        beam_size=1,
    )
    return _extract_words(segments, offset=offset, total_dur=total_dur, progress_cb=progress_cb)


def transcribe_audio_windows(
    wav_path: Path,
    windows: list[tuple[float, float]],
    model_size: str = "base",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> list[WordTimestamp]:
    """Transcribe only high-potential peak windows of a long stream using batched Whisper."""
    if not windows:
        return []
    audio_np = _load_audio_16k_float32(wav_path)
    total_samples = len(audio_np)
    all_words: list[WordTimestamp] = []

    for idx, (win_start, win_end) in enumerate(windows):
        s_idx = max(0, min(total_samples, int(round(win_start * 16000))))
        e_idx = max(s_idx, min(total_samples, int(round(win_end * 16000))))
        chunk = audio_np[s_idx:e_idx]
        if chunk.size >= 1600:
            all_words.extend(_transcribe_chunk(model_size, chunk, offset=s_idx / 16000.0))
        if progress_cb:
            pct = 68.0 + ((idx + 1) / len(windows)) * 19.0
            progress_cb(pct, f"Transcribing highlight window {idx + 1}/{len(windows)}...")

    all_words.sort(key=lambda w: (w.start, w.end))
    return all_words


def transcribe_audio(
    media_path: Path,
    model_size: str = "base",
    clip_start: Optional[float] = None,
    clip_end: Optional[float] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> list[WordTimestamp]:
    """Transcribe media locally with batched faster-whisper and return word-level timestamps."""
    offset = 0.0
    if clip_start is not None and clip_end is not None:
        offset = max(0.0, clip_start)
        with tempfile.TemporaryDirectory() as tmpdir:
            seg_wav = Path(tmpdir) / "segment.wav"
            cmd = [
                FFMPEG_BIN,
                "-y",
                "-ss",
                f"{offset:.3f}",
                "-to",
                f"{clip_end:.3f}",
                "-i",
                str(media_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(seg_wav),
            ]
            subprocess.run(cmd, capture_output=True, text=True, check=True)
            chunk = _load_audio_16k_float32(seg_wav)
            return _transcribe_chunk(model_size, chunk, offset=offset, progress_cb=progress_cb)

    chunk = _load_audio_16k_float32(media_path)
    return _transcribe_chunk(model_size, chunk, offset=0.0, progress_cb=progress_cb)
