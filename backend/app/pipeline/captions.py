from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from ..config import resolve_font_path
from ..models import CaptionStyle, WordTimestamp


def _format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return (255, 255, 255, alpha)
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
        alpha,
    )


def _load_font(font_name: str, font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_path = resolve_font_path(font_name)
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=font_size)
        except Exception:
            pass
    return ImageFont.load_default()


def group_words(
    words: list[WordTimestamp],
    clip_start: float,
    clip_end: float,
    words_per_group: int = 3,
) -> list[list[dict[str, Any]]]:
    """Shift word timestamps to clip-relative time and group into short readable chunks."""
    clip_duration = max(0.1, clip_end - clip_start)
    shifted: list[dict[str, Any]] = []
    for w in words:
        if w.end <= clip_start or w.start >= clip_end:
            continue
        rel_s = round(max(0.0, w.start - clip_start), 3)
        rel_e = round(min(clip_duration, max(rel_s + 0.08, w.end - clip_start)), 3)
        token = w.word.strip()
        if token:
            shifted.append({"word": token, "start": rel_s, "end": rel_e})

    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in shifted:
        if current:
            gap = item["start"] - current[-1]["end"]
            if len(current) >= words_per_group or gap > 0.6:
                groups.append(current)
                current = []
        current.append(item)
    if current:
        groups.append(current)
    return groups


def write_srt(
    groups: list[list[dict[str, Any]]],
    srt_path: Path,
    uppercase: bool = True,
) -> Path:
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for idx, grp in enumerate(groups, start=1):
        start_t = _format_srt_time(grp[0]["start"])
        end_t = _format_srt_time(grp[-1]["end"])
        text = " ".join(w["word"] for w in grp)
        if uppercase:
            text = text.upper()
        lines.append(f"{idx}\n{start_t} --> {end_t}\n{text}\n")
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path


def _draw_caption_frame(
    words_in_group: list[str],
    active_index: int,
    style: CaptionStyle,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    out_path: Path,
    canvas_width: int = 1080,
    strip_height: int = 280,
) -> None:
    img = Image.new("RGBA", (canvas_width, strip_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    display_words = [w.upper() if style.uppercase else w for w in words_in_group]
    space_bbox = draw.textbbox((0, 0), " ", font=font)
    space_w = max(14, (space_bbox[2] - space_bbox[0]) + 4)

    # Auto-scale down slightly if a group is unusually wide
    word_boxes = [draw.textbbox((0, 0), w, font=font, stroke_width=style.stroke_width) for w in display_words]
    total_w = sum(b[2] - b[0] for b in word_boxes) + space_w * max(0, len(display_words) - 1)
    max_allowed = canvas_width - 80
    if total_w > max_allowed and hasattr(font, "path"):
        scaled_size = max(28, int(style.font_size * (max_allowed / total_w)))
        font = ImageFont.truetype(font.path, size=scaled_size)
        word_boxes = [draw.textbbox((0, 0), w, font=font, stroke_width=style.stroke_width) for w in display_words]
        total_w = sum(b[2] - b[0] for b in word_boxes) + space_w * max(0, len(display_words) - 1)

    max_h = max((b[3] - b[1]) for b in word_boxes) if word_boxes else 60
    cur_x = (canvas_width - total_w) / 2.0
    y_top = (strip_height - max_h) / 2.0

    text_rgba = _hex_to_rgba(style.text_color)
    hi_rgba = _hex_to_rgba(style.highlight_color)
    stroke_rgba = _hex_to_rgba(style.stroke_color)
    shadow_rgba = (0, 0, 0, 175)

    for idx, (word_str, bbox) in enumerate(zip(display_words, word_boxes)):
        w_width = bbox[2] - bbox[0]
        w_height = bbox[3] - bbox[1]
        draw_x = cur_x - bbox[0]
        draw_y = y_top - bbox[1]
        fill_color = hi_rgba if idx == active_index else text_rgba

        # Subtle dark highlight pill behind active word for extra pop
        if idx == active_index:
            pad_x, pad_y = 14, 8
            draw.rounded_rectangle(
                [
                    cur_x - pad_x,
                    y_top - pad_y,
                    cur_x + w_width + pad_x,
                    y_top + w_height + pad_y,
                ],
                radius=16,
                fill=(15, 15, 20, 145),
            )

        # Drop shadow
        draw.text(
            (draw_x + 4, draw_y + 6),
            word_str,
            font=font,
            fill=shadow_rgba,
            stroke_width=style.stroke_width,
            stroke_fill=shadow_rgba,
        )
        # Main stroked text
        draw.text(
            (draw_x, draw_y),
            word_str,
            font=font,
            fill=fill_color,
            stroke_width=style.stroke_width,
            stroke_fill=stroke_rgba,
        )
        cur_x += w_width + space_w

    img.save(out_path, format="PNG")


def render_caption_assets(
    words: list[WordTimestamp],
    clip_start: float,
    clip_end: float,
    style: CaptionStyle,
    assets_dir: Path,
    srt_path: Path,
    canvas_width: int = 1080,
    strip_height: int = 280,
) -> tuple[Path, Path]:
    """Generate Pillow RGBA caption PNGs + ffconcat manifest + SRT file."""
    if assets_dir.exists():
        shutil.rmtree(assets_dir, ignore_errors=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    clip_duration = max(0.2, clip_end - clip_start)
    groups = group_words(words, clip_start, clip_end, words_per_group=style.words_per_group)
    write_srt(groups, srt_path, uppercase=style.uppercase)

    blank_path = assets_dir / "blank.png"
    Image.new("RGBA", (canvas_width, strip_height), (0, 0, 0, 0)).save(blank_path, format="PNG")

    font = _load_font(style.font_name, style.font_size)

    # Build contiguous timeline of (image_path, duration)
    timeline: list[tuple[Path, float]] = []
    cursor = 0.0
    frame_idx = 0

    for grp in groups:
        grp_texts = [w["word"] for w in grp]
        for active_i, item in enumerate(grp):
            w_start = max(cursor, item["start"])
            # Hold active highlight until next word in group or word end
            if active_i + 1 < len(grp):
                w_end = min(clip_duration, max(w_start + 0.04, grp[active_i + 1]["start"]))
            else:
                w_end = min(clip_duration, max(w_start + 0.04, item["end"]))

            if w_start - cursor > 0.02:
                timeline.append((blank_path, w_start - cursor))
                cursor = w_start

            dur = w_end - cursor
            if dur <= 0.01:
                continue

            frame_idx += 1
            frame_path = assets_dir / f"cap_{frame_idx:04d}.png"
            _draw_caption_frame(
                grp_texts,
                active_i,
                style,
                font,
                frame_path,
                canvas_width=canvas_width,
                strip_height=strip_height,
            )
            timeline.append((frame_path, dur))
            cursor = w_end

    # Pad remainder (plus tiny buffer so concat stream never ends before video)
    remaining = max(0.1, (clip_duration - cursor) + 0.25)
    timeline.append((blank_path, remaining))

    manifest_path = assets_dir / "captions_concat.txt"
    lines = ["ffconcat version 1.0"]
    for img_path, dur in timeline:
        escaped = str(img_path.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
        lines.append(f"duration {dur:.4f}")
    # Repeat final file line per FFmpeg concat demuxer requirement
    last_escaped = str(timeline[-1][0].resolve()).replace("'", "'\\''")
    lines.append(f"file '{last_escaped}'")

    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest_path, srt_path
