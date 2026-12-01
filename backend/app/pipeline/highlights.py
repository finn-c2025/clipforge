from __future__ import annotations

import math
import re
import uuid
from typing import Any, Optional

import numpy as np

from ..config import DEFAULT_LLM_MODEL
from ..models import ClipCandidate, ScoreBreakdown, WordTimestamp
from .llm import score_clip_with_gemma

HYPE_PHRASES: dict[str, float] = {
    "clip that": 1.0,
    "clip it": 1.0,
    "no way": 0.9,
    "oh my god": 0.9,
    "omg": 0.85,
    "let's go": 0.85,
    "lets go": 0.85,
    "what the": 0.75,
    "wait what": 0.8,
    "insane": 0.75,
    "clutch": 0.8,
    "holy": 0.65,
    "bro": 0.35,
    "crazy": 0.6,
    "unbelievable": 0.8,
    "are you kidding": 0.85,
    "how did": 0.55,
    "no shot": 0.85,
}


def _build_transcript_scores(words: list[WordTimestamp], n_secs: int) -> list[float]:
    if n_secs <= 0 or not words:
        return [0.0] * max(1, n_secs)

    word_counts = np.zeros(n_secs, dtype=np.float32)
    hype_hits = np.zeros(n_secs, dtype=np.float32)

    for i, w in enumerate(words):
        sec = min(n_secs - 1, max(0, int(w.start)))
        word_counts[sec] += 1.0
        token = re.sub(r"[^a-z0-9'\s]", "", w.word.lower()).strip()
        if token in HYPE_PHRASES:
            hype_hits[sec] += HYPE_PHRASES[token]
        if i + 1 < len(words):
            bigram = f"{token} {re.sub(r'[^a-z0-9\'\s]', '', words[i + 1].word.lower()).strip()}"
            if bigram in HYPE_PHRASES:
                hype_hits[sec] += HYPE_PHRASES[bigram]
        if i + 2 < len(words):
            trigram = (
                f"{token} "
                f"{re.sub(r'[^a-z0-9\'\s]', '', words[i + 1].word.lower()).strip()} "
                f"{re.sub(r'[^a-z0-9\'\s]', '', words[i + 2].word.lower()).strip()}"
            )
            if trigram in HYPE_PHRASES:
                hype_hits[sec] += HYPE_PHRASES[trigram]

    # Smooth word density over a 5-second window
    kernel = np.ones(min(5, n_secs), dtype=np.float32) / float(min(5, n_secs))
    density = np.convolve(word_counts, kernel, mode="same")
    max_density = float(np.percentile(density, 95)) if np.any(density > 0) else 1.0
    density_norm = np.clip(density / max(max_density, 2.0), 0.0, 1.0)

    hype_smooth = np.convolve(hype_hits, np.ones(min(3, n_secs), dtype=np.float32), mode="same")
    hype_norm = np.clip(hype_smooth / 1.5, 0.0, 1.0)

    combined = np.clip(0.55 * density_norm + 0.45 * hype_norm, 0.0, 1.0)
    return [round(float(x), 4) for x in combined]


def _build_chat_heatmap_scores(
    n_secs: int,
    heatmap: Optional[list[dict[str, Any]]],
    chat_timestamps: Optional[list[float]],
) -> list[float]:
    scores = np.zeros(n_secs, dtype=np.float32)

    if heatmap:
        for seg in heatmap:
            try:
                s = max(0, int(math.floor(float(seg.get("start_time", 0.0)))))
                e = min(n_secs, int(math.ceil(float(seg.get("end_time", 0.0)))))
                val = max(0.0, min(1.0, float(seg.get("value", 0.0))))
                if e > s:
                    scores[s:e] = np.maximum(scores[s:e], val)
            except (TypeError, ValueError):
                continue

    if chat_timestamps:
        counts = np.zeros(n_secs, dtype=np.float32)
        for ts in chat_timestamps:
            sec = int(ts)
            if 0 <= sec < n_secs:
                counts[sec] += 1.0
        if np.any(counts > 0):
            kernel = np.ones(min(5, n_secs), dtype=np.float32)
            smoothed = np.convolve(counts, kernel, mode="same")
            p95 = float(np.percentile(smoothed, 95)) or 1.0
            chat_norm = np.clip(smoothed / max(p95, 2.0), 0.0, 1.0)
            scores = np.maximum(scores, chat_norm)

    return [round(float(x), 4) for x in scores]


def _snap_boundaries(
    peak_sec: float,
    duration: float,
    words: list[WordTimestamp],
    min_clip_len: float,
    max_clip_len: float,
) -> tuple[float, float]:
    target_len = min(max_clip_len, max(min_clip_len, 34.0))
    raw_start = max(0.0, peak_sec - target_len * 0.42)
    raw_end = min(duration, raw_start + target_len)
    if raw_end - raw_start < min_clip_len and duration >= min_clip_len:
        raw_start = max(0.0, raw_end - min_clip_len)

    if not words:
        return round(raw_start, 2), round(raw_end, 2)

    # Collect natural pause points (gaps >= 0.35s between words)
    start_candidates: list[float] = [0.0]
    end_candidates: list[float] = [duration]
    for i in range(len(words) - 1):
        gap = words[i + 1].start - words[i].end
        if gap >= 0.35:
            end_candidates.append(words[i].end + min(0.15, gap * 0.3))
            start_candidates.append(max(0.0, words[i + 1].start - min(0.15, gap * 0.3)))

    # Pick closest start boundary within +/- 6s of raw_start
    best_start = raw_start
    best_start_dist = 6.0
    for c in start_candidates:
        d = abs(c - raw_start)
        if d < best_start_dist:
            best_start_dist = d
            best_start = c

    # Pick closest end boundary yielding valid duration
    best_end = raw_end
    best_end_dist = 6.0
    for c in end_candidates:
        clip_len = c - best_start
        if min_clip_len <= clip_len <= max_clip_len:
            d = abs(c - raw_end)
            if d < best_end_dist:
                best_end_dist = d
                best_end = c

    if best_end - best_start < min_clip_len:
        best_end = min(duration, best_start + min_clip_len)
    if best_end - best_start > max_clip_len:
        best_end = best_start + max_clip_len

    return round(max(0.0, best_start), 2), round(min(duration, best_end), 2)


def _heuristic_title_and_tags(clip_words: list[WordTimestamp], index: int) -> tuple[str, list[str]]:
    if not clip_words:
        return f"Stream Highlight #{index + 1}", ["#Shorts", "#Gaming", "#Clips"]

    text = " ".join(w.word for w in clip_words).strip()
    sentences = [s.strip() for s in re.split(r"[.!?]+", text) if len(s.strip()) >= 8]
    candidate = max(sentences, key=lambda s: len(s) if len(s) <= 60 else 60 - abs(len(s) - 45)) if sentences else text
    words_only = candidate.split()
    if len(words_only) > 9:
        candidate = " ".join(words_only[:9]) + "..."
    title = candidate[:70].strip()
    if title:
        title = title[0].upper() + title[1:]
    else:
        title = f"Stream Highlight #{index + 1}"
    return title, ["#Shorts", "#Gaming", "#StreamClips", "#Viral"]


def select_candidate_windows(
    duration: float,
    audio_scores: list[float],
    heatmap: Optional[list[dict[str, Any]]] = None,
    chat_timestamps: Optional[list[float]] = None,
    max_windows: int = 16,
    window_len: float = 70.0,
) -> list[tuple[float, float]]:
    """Select top non-overlapping time windows from fast audio + chat/heatmap signals."""
    if duration <= 0.5:
        return []
    n_secs = max(1, int(math.ceil(duration)))
    a_arr = np.zeros(n_secs, dtype=np.float32)
    for i in range(min(n_secs, len(audio_scores))):
        a_arr[i] = float(audio_scores[i])

    c_arr = np.array(_build_chat_heatmap_scores(n_secs, heatmap, chat_timestamps), dtype=np.float32)
    if np.any(c_arr > 0.0):
        combined = 0.50 * a_arr + 0.50 * c_arr
    else:
        combined = a_arr

    k_len = min(7, n_secs)
    kernel = np.ones(k_len, dtype=np.float32) / float(k_len)
    smoothed = np.convolve(combined, kernel, mode="same")

    order = np.argsort(-smoothed)
    peaks: list[int] = []
    min_sep = 55.0
    for idx in order:
        sec = int(idx)
        if any(abs(sec - p) < min_sep for p in peaks):
            continue
        peaks.append(sec)
        if len(peaks) >= max_windows:
            break

    if not peaks:
        peaks = [n_secs // 2]

    half_w = window_len / 2.0
    raw_intervals = sorted(
        (round(max(0.0, p - half_w), 2), round(min(duration, p + half_w), 2))
        for p in peaks
    )

    merged: list[tuple[float, float]] = []
    for s, e in raw_intervals:
        if e <= s:
            continue
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def score_and_select_highlights(
    duration: float,
    audio_scores: list[float],
    words: list[WordTimestamp],
    heatmap: Optional[list[dict[str, Any]]] = None,
    chat_timestamps: Optional[list[float]] = None,
    max_clips: int = 8,
    min_clip_len: float = 20.0,
    max_clip_len: float = 55.0,
    min_gap: float = 20.0,
    use_local_llm: bool = False,
    llm_model: str = DEFAULT_LLM_MODEL,
) -> list[ClipCandidate]:
    """Combine audio spikes, transcript hype, chat/heatmap, and optional built-in Gemma into ranked clips."""
    if duration <= 0.5:
        return []

    # Handle short test/sample videos cleanly
    eff_min_len = min(min_clip_len, max(3.0, duration * 0.75))
    eff_max_len = min(max_clip_len, duration)

    n_secs = max(1, int(math.ceil(duration)))
    a_arr = np.zeros(n_secs, dtype=np.float32)
    for i in range(min(n_secs, len(audio_scores))):
        a_arr[i] = float(audio_scores[i])

    t_list = _build_transcript_scores(words, n_secs)
    t_arr = np.array(t_list, dtype=np.float32)

    c_list = _build_chat_heatmap_scores(n_secs, heatmap, chat_timestamps)
    c_arr = np.array(c_list, dtype=np.float32)
    has_chat = bool(np.any(c_arr > 0.0))

    if has_chat:
        raw_total = 0.35 * a_arr + 0.30 * t_arr + 0.35 * c_arr
    else:
        raw_total = 0.55 * a_arr + 0.45 * t_arr

    # Smooth over 7s window to locate sustained highlight moments rather than single-frame pops
    k_len = min(7, n_secs)
    kernel = np.ones(k_len, dtype=np.float32) / float(k_len)
    smoothed = np.convolve(raw_total, kernel, mode="same")

    # Non-maximum suppression
    order = np.argsort(-smoothed)
    selected_peaks: list[int] = []
    min_center_sep = max(eff_min_len, min_gap)

    for idx in order:
        sec = int(idx)
        if any(abs(sec - p) < min_center_sep for p in selected_peaks):
            continue
        selected_peaks.append(sec)
        if len(selected_peaks) >= max_clips:
            break

    if not selected_peaks:
        selected_peaks = [n_secs // 2]

    candidates: list[ClipCandidate] = []
    for idx, peak in enumerate(selected_peaks):
        start, end = _snap_boundaries(float(peak), duration, words, eff_min_len, eff_max_len)
        clip_words = [w for w in words if w.end > start and w.start < end]
        transcript_text = " ".join(w.word for w in clip_words).strip()

        s_idx = max(0, int(math.floor(start)))
        e_idx = min(n_secs, max(s_idx + 1, int(math.ceil(end))))
        audio_val = round(float(np.mean(a_arr[s_idx:e_idx])), 3)
        trans_val = round(float(np.mean(t_arr[s_idx:e_idx])), 3)
        chat_val = round(float(np.mean(c_arr[s_idx:e_idx])), 3)
        total_val = round(float(np.max(smoothed[s_idx:e_idx])), 3)

        title, hashtags = _heuristic_title_and_tags(clip_words, idx)
        llm_score: Optional[float] = None
        if use_local_llm and transcript_text:
            g_score, g_title, g_tags = score_clip_with_gemma(transcript_text, llm_model)
            if g_score is not None:
                llm_score = round(g_score, 3)
                total_val = round(0.75 * total_val + 0.25 * llm_score, 3)
            if g_title:
                title = g_title
            if g_tags:
                hashtags = g_tags

        candidates.append(
            ClipCandidate(
                id=uuid.uuid4().hex[:10],
                start=start,
                end=end,
                title=title,
                hashtags=hashtags,
                transcript_text=transcript_text,
                words=clip_words,
                scores=ScoreBreakdown(
                    audio=audio_val,
                    transcript=trans_val,
                    chat_heatmap=chat_val,
                    llm=llm_score,
                    total=total_val,
                ),
            )
        )

    candidates.sort(key=lambda c: c.scores.total, reverse=True)
    return candidates
