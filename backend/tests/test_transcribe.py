from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.pipeline.transcribe import _load_audio_16k_float32, transcribe_audio, transcribe_audio_windows


def test_load_audio_and_transcribe_without_pyav(tmp_path: Path):
    sr = 16000
    t = np.linspace(0, 2.0, sr * 2, endpoint=False)
    tone = (np.sin(2 * np.pi * 440.0 * t) * 8000).astype(np.int16)
    wav_path = tmp_path / "tone_16k.wav"
    wavfile.write(str(wav_path), sr, tone)

    arr = _load_audio_16k_float32(wav_path)
    assert isinstance(arr, np.ndarray)
    assert arr.dtype == np.float32
    assert arr.ndim == 1
    assert len(arr) == sr * 2
    assert float(arr.min()) >= -1.0 and float(arr.max()) <= 1.0

    # Live faster-whisper invocation must not crash with PyAV metadata_errors
    words = transcribe_audio(wav_path, model_size="tiny")
    assert isinstance(words, list)


def test_transcribe_audio_windows_with_progress(tmp_path: Path):
    sr = 16000
    t = np.linspace(0, 6.0, sr * 6, endpoint=False)
    tone = (np.sin(2 * np.pi * 440.0 * t) * 4000).astype(np.int16)
    wav_path = tmp_path / "tone_6s.wav"
    wavfile.write(str(wav_path), sr, tone)

    updates: list[tuple[float, str]] = []
    words = transcribe_audio_windows(
        wav_path,
        windows=[(0.0, 2.5), (3.5, 6.0)],
        model_size="tiny",
        progress_cb=lambda pct, msg: updates.append((pct, msg)),
    )
    assert isinstance(words, list)
    assert len(updates) == 2
    assert updates[-1][0] == 87.0
    for w in words:
        assert 0.0 <= w.start <= 6.0
        assert 0.0 <= w.end <= 6.1


def test_transcribe_audio_batched_6s_chunk(tmp_path: Path):
    sr = 16000
    t = np.linspace(0, 6.0, sr * 6, endpoint=False)
    tone = (np.sin(2 * np.pi * 440.0 * t) * 4000).astype(np.int16)
    wav_path = tmp_path / "tone_batched_6s.wav"
    wavfile.write(str(wav_path), sr, tone)

    # >= 5.0s triggers _get_batched_pipeline() — verifies zero RLock deadlock
    words = transcribe_audio(wav_path, model_size="tiny")
    assert isinstance(words, list)
