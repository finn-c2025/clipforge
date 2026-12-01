from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import FFMPEG_BIN, FFPROBE_BIN
from app.models import CaptionStyle, ClipCandidate, LayoutConfig, NormalizedRect, WordTimestamp
from app.pipeline.render import render_clip


def _make_synthetic_stream(out_path: Path, duration: float = 4.0) -> None:
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=1920x1080:rate=30:duration={duration}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:sample_rate=44100:duration={duration}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(out_path),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)


def _probe_streams(video_path: Path) -> dict:
    cmd = [
        FFPROBE_BIN,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def test_render_all_vertical_layouts_with_pillow_captions(tmp_path: Path):
    src = tmp_path / "synthetic.mp4"
    _make_synthetic_stream(src, duration=4.0)

    clip = ClipCandidate(
        id="testclip",
        start=0.5,
        end=3.5,
        title="Test Clutch",
        hashtags=["#Shorts"],
        transcript_text="Oh my god clip that",
        words=[
            WordTimestamp(word="Oh", start=0.8, end=1.1),
            WordTimestamp(word="my", start=1.15, end=1.4),
            WordTimestamp(word="god", start=1.45, end=1.9),
            WordTimestamp(word="clip", start=2.1, end=2.5),
            WordTimestamp(word="that", start=2.55, end=3.1),
        ],
    )
    style = CaptionStyle(enabled=True, words_per_group=3)

    for mode in ("split_screen", "pip", "blurred_bg"):
        layout = LayoutConfig(
            mode=mode,
            facecam_rect=NormalizedRect(x=0.02, y=0.65, w=0.25, h=0.30),
            gameplay_rect=NormalizedRect(x=0.20, y=0.0, w=0.60, h=1.0),
            facecam_ratio=0.34,
        )
        out_dir = tmp_path / f"out_{mode}"
        out_mp4, out_srt = render_clip(
            source_video=src,
            clip=clip.model_copy(update={"id": f"clip_{mode}"}),
            layout=layout,
            caption_style=style,
            src_w=1920,
            src_h=1080,
            has_audio=True,
            out_dir=out_dir,
        )

        assert out_mp4.is_file()
        assert out_srt is not None and out_srt.is_file()
        info = _probe_streams(out_mp4)
        v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
        a_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
        assert len(v_streams) == 1
        assert len(a_streams) == 1
        assert int(v_streams[0]["width"]) == 1080
        assert int(v_streams[0]["height"]) == 1920
        dur = float(info["format"]["duration"])
        assert 2.6 <= dur <= 3.5
