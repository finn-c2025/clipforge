from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from ..config import FFMPEG_BIN, FFPROBE_BIN


def parse_timestamp_seconds(value: str | None) -> float | None:
    """Parse HH:MM:SS, MM:SS, or raw seconds into float seconds."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    parts = text.split(":")
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    raise ValueError(f"Invalid timestamp format: {value!r}")


def probe_video(path: Path) -> dict[str, Any]:
    """Inspect video dimensions, fps, duration, and audio presence using ffprobe."""
    cmd = [
        FFPROBE_BIN,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60)
    data = json.loads(proc.stdout)
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v_stream is None:
        raise RuntimeError(f"No video stream found in {path}")

    width = int(v_stream.get("width", 1920))
    height = int(v_stream.get("height", 1080))
    fps = 30.0
    r_fps = v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "30/1"
    if "/" in r_fps:
        num, den = r_fps.split("/", 1)
        if float(den) > 0:
            fps = round(float(num) / float(den), 3)
    else:
        fps = float(r_fps)

    fmt_duration = data.get("format", {}).get("duration")
    stream_duration = v_stream.get("duration")
    duration = float(fmt_duration or stream_duration or 0.0)

    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "has_audio": a_stream is not None,
    }


def extract_sample_frame(
    video_path: Path,
    out_path: Path,
    timestamp: Optional[float] = None,
    duration: Optional[float] = None,
) -> Path:
    """Extract a representative JPEG frame for layout editing and facecam detection."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if timestamp is None:
        if duration and duration > 5.0:
            timestamp = min(duration * 0.2, 60.0)
        else:
            timestamp = min((duration or 2.0) * 0.5, 1.0)
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-ss",
        f"{max(0.0, timestamp):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out_path),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60)
    return out_path


def _parse_live_chat_file(chat_path: Path, offset_sec: float = 0.0) -> list[float]:
    """Parse YouTube/Twitch live_chat .json/.live_chat.json into relative message timestamps."""
    timestamps: list[float] = []
    if not chat_path.is_file():
        return timestamps
    try:
        with chat_path.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                # YouTube live chat JSONL format
                replay_item = obj.get("replayChatItemAction")
                if isinstance(replay_item, dict):
                    msec = replay_item.get("videoOffsetTimeMsec")
                    if msec is not None:
                        ts = float(msec) / 1000.0 - offset_sec
                        if ts >= 0:
                            timestamps.append(ts)
                        continue
                # Generic timestamp fallback (seconds)
                if "time_in_seconds" in obj:
                    ts = float(obj["time_in_seconds"]) - offset_sec
                    if ts >= 0:
                        timestamps.append(ts)
    except Exception:
        return timestamps
    return sorted(timestamps)


def download_vod_url(
    url: str,
    dest_dir: Path,
    max_height: int = 1080,
    section_start: Optional[str] = None,
    section_end: Optional[str] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> dict[str, Any]:
    """Download a VOD (or section of a VOD) and extract heatmap/chat signals via yt-dlp."""
    import yt_dlp

    dest_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(dest_dir / "source.%(ext)s")

    start_sec = parse_timestamp_seconds(section_start)
    end_sec = parse_timestamp_seconds(section_end)

    def _hook(d: dict[str, Any]) -> None:
        if progress_cb is None:
            return
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = (downloaded / total * 100.0) if total > 0 else 0.0
            speed = d.get("_speed_str", "").strip()
            msg = f"Downloading stream... {pct:.0f}%" + (f" ({speed})" if speed else "")
            progress_cb(min(38.0, 2.0 + pct * 0.36), msg)
        elif status == "finished":
            progress_cb(40.0, "Download complete, preparing media...")

    ydl_opts: dict[str, Any] = {
        "format": f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]/best",
        "merge_output_format": "mp4",
        "outtmpl": outtmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [_hook],
        "writesubtitles": True,
        "subtitleslangs": ["live_chat"],
        "ignoreerrors": False,
    }

    if start_sec is not None or end_sec is not None:
        s_val = start_sec if start_sec is not None else 0.0
        e_val = end_sec if end_sec is not None else float("inf")
        if e_val <= s_val:
            raise ValueError("section_end must be greater than section_start")
        ydl_opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(s_val, e_val)])
        ydl_opts["force_keyframes_at_cuts"] = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        downloaded_path = Path(ydl.prepare_filename(info))
        if downloaded_path.suffix.lower() != ".mp4":
            mp4_candidate = downloaded_path.with_suffix(".mp4")
            if mp4_candidate.is_file():
                downloaded_path = mp4_candidate

    if not downloaded_path.is_file():
        candidates = [
            p for p in dest_dir.iterdir()
            if p.name.startswith("source.") and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
        ]
        if not candidates:
            raise RuntimeError("yt-dlp completed but no video file was found.")
        downloaded_path = candidates[0]

    offset = start_sec or 0.0
    raw_heatmap = info.get("heatmap") or []
    adjusted_heatmap: list[dict[str, float]] = []
    for seg in raw_heatmap:
        try:
            st = float(seg.get("start_time", 0.0)) - offset
            et = float(seg.get("end_time", 0.0)) - offset
            val = float(seg.get("value", 0.0))
            if et > 0:
                adjusted_heatmap.append({
                    "start_time": max(0.0, st),
                    "end_time": max(0.0, et),
                    "value": max(0.0, min(1.0, val)),
                })
        except (TypeError, ValueError):
            continue

    chat_timestamps: list[float] = []
    for chat_file in dest_dir.glob("*.live_chat.json"):
        chat_timestamps.extend(_parse_live_chat_file(chat_file, offset_sec=offset))

    return {
        "video_path": downloaded_path,
        "title": info.get("title") or "Stream Recording",
        "heatmap": adjusted_heatmap,
        "chat_timestamps": sorted(chat_timestamps),
    }
