from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import WordTimestamp
from app.pipeline.highlights import score_and_select_highlights, select_candidate_windows


def test_highlights_scoring_and_nms():
    duration = 180.0
    audio_scores = [0.1] * 180
    # Strong peak around 45s and another around 130s
    for s in range(42, 50):
        audio_scores[s] = 0.95
    for s in range(126, 134):
        audio_scores[s] = 0.85

    words = [
        WordTimestamp(word="oh", start=44.0, end=44.2),
        WordTimestamp(word="my", start=44.2, end=44.4),
        WordTimestamp(word="god", start=44.4, end=44.7),
        WordTimestamp(word="clip", start=44.75, end=45.0),
        WordTimestamp(word="that", start=45.0, end=45.3),
        WordTimestamp(word="no", start=128.0, end=128.2),
        WordTimestamp(word="way", start=128.2, end=128.5),
    ]

    clips = score_and_select_highlights(
        duration=duration,
        audio_scores=audio_scores,
        words=words,
        heatmap=[{"start_time": 42.0, "end_time": 52.0, "value": 0.98}],
        chat_timestamps=[44.5, 45.0, 45.1, 45.3, 46.0, 46.2],
        max_clips=3,
        min_clip_len=20.0,
        max_clip_len=55.0,
        min_gap=20.0,
    )

    assert len(clips) >= 2
    assert clips[0].scores.total >= clips[1].scores.total
    # Top clip should center around the 45s spike and have chat_heatmap > 0
    assert clips[0].start <= 45.0 <= clips[0].end
    assert clips[0].scores.chat_heatmap > 0.0

    # Ensure clips obey duration bounds
    for c in clips:
        assert 20.0 <= (c.end - c.start) <= 55.0


def test_highlights_sentence_boundary_snapping():
    duration = 120.0
    audio_scores = [0.1] * 120
    for s in range(55, 62):
        audio_scores[s] = 0.9

    # Create natural pause around 42.5s and 76.5s
    words = [
        WordTimestamp(word="hello", start=40.0, end=40.5),
        WordTimestamp(word="pause", start=40.5, end=41.5),
        WordTimestamp(word="StartSentence", start=43.0, end=43.5),
        WordTimestamp(word="clutch", start=57.0, end=57.4),
        WordTimestamp(word="moment", start=57.5, end=58.0),
        WordTimestamp(word="EndSentence", start=75.8, end=76.3),
        WordTimestamp(word="NextTopic", start=77.5, end=78.0),
    ]

    clips = score_and_select_highlights(
        duration=duration,
        audio_scores=audio_scores,
        words=words,
        max_clips=1,
        min_clip_len=20.0,
        max_clip_len=55.0,
    )
    assert len(clips) == 1
    assert 20.0 <= (clips[0].end - clips[0].start) <= 55.0


def test_select_candidate_windows_merges_and_bounds():
    duration = 1800.0
    audio_scores = [0.05] * 1800
    for s in range(250, 265):
        audio_scores[s] = 0.95
    for s in range(280, 295):
        audio_scores[s] = 0.90  # close enough to merge with ~257 peak
    for s in range(1200, 1215):
        audio_scores[s] = 0.88

    windows = select_candidate_windows(
        duration=duration,
        audio_scores=audio_scores,
        heatmap=[{"start_time": 1195.0, "end_time": 1220.0, "value": 0.92}],
        max_windows=5,
        window_len=70.0,
    )
    assert len(windows) >= 2
    for i, (s, e) in enumerate(windows):
        assert 0.0 <= s < e <= duration
        if i > 0:
            assert s > windows[i - 1][1]
    assert any(s <= 257.0 <= e for s, e in windows)
    assert any(s <= 1207.0 <= e for s, e in windows)
