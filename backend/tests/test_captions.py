from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import CaptionStyle, WordTimestamp
from app.pipeline.captions import group_words, render_caption_assets


def test_group_words_and_render_rgba_assets(tmp_path: Path):
    words = [
        WordTimestamp(word="Let's", start=1.2, end=1.5),
        WordTimestamp(word="go", start=1.55, end=1.8),
        WordTimestamp(word="baby", start=1.85, end=2.2),
        WordTimestamp(word="what", start=3.1, end=3.3),
        WordTimestamp(word="a", start=3.35, end=3.45),
        WordTimestamp(word="clutch", start=3.5, end=3.9),
    ]

    groups = group_words(words, clip_start=1.0, clip_end=4.5, words_per_group=3)
    assert len(groups) == 2
    assert len(groups[0]) == 3
    assert groups[0][0]["start"] == 0.2

    assets_dir = tmp_path / "cap_assets"
    srt_path = tmp_path / "clip.srt"
    style = CaptionStyle(enabled=True, words_per_group=3)

    manifest, out_srt = render_caption_assets(
        words=words,
        clip_start=1.0,
        clip_end=4.5,
        style=style,
        assets_dir=assets_dir,
        srt_path=srt_path,
    )

    assert manifest.is_file()
    assert out_srt.is_file()
    srt_text = out_srt.read_text(encoding="utf-8")
    assert "LET'S GO BABY" in srt_text
    assert "WHAT A CLUTCH" in srt_text

    manifest_text = manifest.read_text(encoding="utf-8")
    assert manifest_text.startswith("ffconcat version 1.0")
    pngs = sorted(assets_dir.glob("cap_*.png"))
    assert len(pngs) == 6

    with Image.open(pngs[0]) as im:
        assert im.mode == "RGBA"
        assert im.size == (1080, 280)
