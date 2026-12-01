from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import WordTimestamp
from app.pipeline import highlights
from app.pipeline.llm import is_llm_available, parse_llm_json


def test_is_llm_available():
    assert is_llm_available() is True


def test_parse_llm_json_variants():
    # Plain JSON
    s, t, tags = parse_llm_json('{"score": 0.87, "title": "Insane Clutch!", "hashtags": ["Shorts", "#Gaming"]}')
    assert s == 0.87
    assert t == "Insane Clutch!"
    assert tags == ["#Shorts", "#Gaming"]

    # Markdown fenced JSON with extra prose
    fenced = 'Sure! Here is the rating:\n```json\n{"score": 1.4, "title": "Wild Moment", "hashtags": ["Clips"]}\n```'
    s2, t2, tags2 = parse_llm_json(fenced)
    assert s2 == 1.0  # clamped
    assert t2 == "Wild Moment"
    assert tags2 == ["#Clips"]

    # Malformed output returns Nones gracefully
    assert parse_llm_json("not json at all") == (None, None, None)


def test_highlights_with_local_gemma_override(monkeypatch):
    def fake_gemma(transcript: str, model_id: str = ""):
        return (0.92, "Gemma Generated Title", ["#Shorts", "#Clutch"])

    monkeypatch.setattr(highlights, "score_clip_with_gemma", fake_gemma)

    audio_scores = [0.2] * 90
    for s in range(35, 45):
        audio_scores[s] = 0.85

    words = [
        WordTimestamp(word="no", start=38.0, end=38.3),
        WordTimestamp(word="way", start=38.35, end=38.7),
        WordTimestamp(word="clip", start=38.8, end=39.1),
        WordTimestamp(word="that", start=39.15, end=39.5),
    ]

    clips = highlights.score_and_select_highlights(
        duration=90.0,
        audio_scores=audio_scores,
        words=words,
        max_clips=1,
        use_local_llm=True,
    )
    assert len(clips) == 1
    assert clips[0].title == "Gemma Generated Title"
    assert clips[0].hashtags == ["#Shorts", "#Clutch"]
    assert clips[0].scores.llm == 0.92
