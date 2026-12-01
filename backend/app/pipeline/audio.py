from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from ..config import FFMPEG_BIN


def extract_audio_wav(video_path: Path, wav_path: Path) -> Path:
    """Extract 16kHz mono PCM WAV from the video for fast analysis and transcription."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    return wav_path


def compute_audio_energy_scores(wav_path: Path, duration: float) -> list[float]:
    """Compute per-second normalized [0, 1] audio excitement spike scores."""
    total_secs = max(1, int(math.ceil(duration)))
    if not wav_path.is_file():
        return [0.0] * total_secs

    sample_rate, samples = wavfile.read(str(wav_path))
    if samples.size == 0 or sample_rate <= 0:
        return [0.0] * total_secs

    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    samples = samples.astype(np.float32)

    # Normalize int16 scale
    max_abs = float(np.max(np.abs(samples)))
    if max_abs == 0.0:
        return [0.0] * total_secs
    if max_abs > 1.0:
        samples = samples / 32768.0

    actual_secs = max(1, int(math.ceil(len(samples) / sample_rate)))
    n_secs = max(total_secs, actual_secs)
    db_values = np.full(n_secs, -80.0, dtype=np.float32)

    for sec in range(actual_secs):
        s_idx = sec * sample_rate
        e_idx = min(len(samples), (sec + 1) * sample_rate)
        chunk = samples[s_idx:e_idx]
        if chunk.size == 0:
            continue
        rms = float(np.sqrt(np.mean(chunk * chunk)))
        db_values[sec] = 20.0 * math.log10(max(rms, 1e-6))

    # Rolling 30-second baseline so quiet streams vs loud streams are scored fairly
    window = min(31, max(3, n_secs if n_secs % 2 == 1 else n_secs - 1))
    half = window // 2
    padded = np.pad(db_values, (half, half), mode="edge")
    baseline = np.zeros(n_secs, dtype=np.float32)
    for i in range(n_secs):
        baseline[i] = float(np.median(padded[i : i + window]))

    spikes = np.maximum(0.0, db_values - baseline)
    # Also reward absolute loudness slightly
    abs_norm = np.clip((db_values + 45.0) / 35.0, 0.0, 1.0)
    p95 = float(np.percentile(spikes, 95)) if np.any(spikes > 0) else 1.0
    spike_norm = np.clip(spikes / max(p95, 3.0), 0.0, 1.0)

    combined = np.clip(0.70 * spike_norm + 0.30 * abs_norm, 0.0, 1.0)
    return [round(float(x), 4) for x in combined[:total_secs]]
