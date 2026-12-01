from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from ..config import FFMPEG_BIN
from ..models import CaptionStyle, ClipCandidate, LayoutConfig, NormalizedRect
from .captions import render_caption_assets


def _even(value: int, minimum: int = 2) -> int:
    v = max(minimum, value)
    return v if v % 2 == 0 else v - 1


def _rect_to_pixels(rect: NormalizedRect, src_w: int, src_h: int) -> tuple[int, int, int, int]:
    x = max(0, min(src_w - 4, int(round(rect.x * src_w))))
    y = max(0, min(src_h - 4, int(round(rect.y * src_h))))
    w = _even(min(src_w - x, max(16, int(round(rect.w * src_w)))), minimum=16)
    h = _even(min(src_h - y, max(16, int(round(rect.h * src_h)))), minimum=16)
    if x + w > src_w:
        x = max(0, src_w - w)
    if y + h > src_h:
        y = max(0, src_h - h)
    return x, y, w, h


def build_filter_complex(
    layout: LayoutConfig,
    src_w: int,
    src_h: int,
    has_captions: bool,
    caption_y: int,
) -> str:
    """Build single-pass 1080x1920 FFmpeg filtergraph for layout + RGBA caption overlay."""
    if layout.mode == "split_screen":
        fc_x, fc_y, fc_w, fc_h = _rect_to_pixels(layout.facecam_rect, src_w, src_h)
        gp_x, gp_y, gp_w, gp_h = _rect_to_pixels(layout.gameplay_rect, src_w, src_h)
        top_h = _even(int(round(1920 * layout.facecam_ratio)), minimum=320)
        bot_h = 1920 - top_h
        base_graph = (
            f"[0:v]split=2[fc_src][gp_src];"
            f"[fc_src]crop={fc_w}:{fc_h}:{fc_x}:{fc_y},"
            f"scale=1080:{top_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:{top_h},setsar=1[fc];"
            f"[gp_src]crop={gp_w}:{gp_h}:{gp_x}:{gp_y},"
            f"scale=1080:{bot_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:{bot_h},setsar=1[gp];"
            f"[fc][gp]vstack=inputs=2[base]"
        )
    elif layout.mode == "pip":
        fc_x, fc_y, fc_w, fc_h = _rect_to_pixels(layout.facecam_rect, src_w, src_h)
        gp_x, gp_y, gp_w, gp_h = _rect_to_pixels(layout.gameplay_rect, src_w, src_h)
        base_graph = (
            f"[0:v]split=2[fc_src][gp_src];"
            f"[gp_src]crop={gp_w}:{gp_h}:{gp_x}:{gp_y},"
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1[gp];"
            f"[fc_src]crop={fc_w}:{fc_h}:{fc_x}:{fc_y},"
            f"scale=420:-2,setsar=1[fc];"
            f"[gp][fc]overlay=x=(W-w)/2:y=90[base]"
        )
    else:  # blurred_bg
        gp_x, gp_y, gp_w, gp_h = _rect_to_pixels(layout.gameplay_rect, src_w, src_h)
        base_graph = (
            f"[0:v]split=2[bg_src][fg_src];"
            f"[bg_src]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,boxblur=24:6,setsar=1[bg];"
            f"[fg_src]crop={gp_w}:{gp_h}:{gp_x}:{gp_y},"
            f"scale=1080:-2,setsar=1[fg];"
            f"[bg][fg]overlay=x=0:y=(H-h)/2[base]"
        )

    if has_captions:
        return (
            f"{base_graph};"
            f"[1:v]fps=30,format=rgba[caps];"
            f"[base][caps]overlay=x=0:y={caption_y}:eof_action=pass[vout]"
        )
    return f"{base_graph};[base]copy[vout]"


def build_ffmpeg_command(
    source_video: Path,
    out_video: Path,
    clip_start: float,
    clip_end: float,
    layout: LayoutConfig,
    src_w: int,
    src_h: int,
    has_audio: bool,
    caption_manifest: Optional[Path],
    caption_y: int,
    encoder: str = "h264_videotoolbox",
) -> list[str]:
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-ss",
        f"{max(0.0, clip_start):.3f}",
        "-to",
        f"{max(clip_start + 0.1, clip_end):.3f}",
        "-i",
        str(source_video),
    ]
    has_caps = caption_manifest is not None and caption_manifest.is_file()
    if has_caps:
        cmd.extend(["-f", "concat", "-safe", "0", "-i", str(caption_manifest)])

    filter_complex = build_filter_complex(layout, src_w, src_h, has_caps, caption_y)
    cmd.extend(["-filter_complex", filter_complex, "-map", "[vout]"])

    if has_audio:
        cmd.extend(["-map", "0:a?", "-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.append("-an")

    if encoder == "h264_videotoolbox":
        cmd.extend(["-c:v", "h264_videotoolbox", "-b:v", "6M", "-pix_fmt", "yuv420p"])
    else:
        cmd.extend(["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p"])

    cmd.extend(["-movflags", "+faststart", str(out_video)])
    return cmd


def render_clip(
    source_video: Path,
    clip: ClipCandidate,
    layout: LayoutConfig,
    caption_style: CaptionStyle,
    src_w: int,
    src_h: int,
    has_audio: bool,
    out_dir: Path,
) -> tuple[Path, Optional[Path]]:
    """Render a vertical 1080x1920 clip with optional Pillow captions in a single FFmpeg pass."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_video = out_dir / f"{clip.id}.mp4"
    srt_path = out_dir / f"{clip.id}.srt"
    assets_dir = out_dir / f"_cap_assets_{clip.id}"

    strip_height = 280
    caption_y = max(0, min(1920 - strip_height, int(round(1920 * caption_style.y_position)) - strip_height // 2))

    manifest_path: Optional[Path] = None
    produced_srt: Optional[Path] = None
    if caption_style.enabled and clip.words:
        manifest_path, produced_srt = render_caption_assets(
            words=clip.words,
            clip_start=clip.start,
            clip_end=clip.end,
            style=caption_style,
            assets_dir=assets_dir,
            srt_path=srt_path,
            canvas_width=1080,
            strip_height=strip_height,
        )

    try:
        cmd = build_ffmpeg_command(
            source_video=source_video,
            out_video=out_video,
            clip_start=clip.start,
            clip_end=clip.end,
            layout=layout,
            src_w=src_w,
            src_h=src_h,
            has_audio=has_audio,
            caption_manifest=manifest_path,
            caption_y=caption_y,
            encoder="h264_videotoolbox",
        )
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            # Fallback cleanly to software libx264 if hardware encoder fails
            fallback_cmd = build_ffmpeg_command(
                source_video=source_video,
                out_video=out_video,
                clip_start=clip.start,
                clip_end=clip.end,
                layout=layout,
                src_w=src_w,
                src_h=src_h,
                has_audio=has_audio,
                caption_manifest=manifest_path,
                caption_y=caption_y,
                encoder="libx264",
            )
            proc2 = subprocess.run(fallback_cmd, capture_output=True, text=True)
            if proc2.returncode != 0:
                raise RuntimeError(f"FFmpeg render failed:\n{proc2.stderr[-1500:]}")
    finally:
        if assets_dir.exists():
            shutil.rmtree(assets_dir, ignore_errors=True)

    return out_video, produced_srt
