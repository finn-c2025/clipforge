from __future__ import annotations

from pathlib import Path
from typing import Optional

from .. import storage
from ..config import DEFAULT_LLM_MODEL
from ..models import Project
from .audio import compute_audio_energy_scores, extract_audio_wav
from .highlights import score_and_select_highlights, select_candidate_windows
from .ingest import download_vod_url, extract_sample_frame, probe_video
from .layout import detect_facecam_rect
from .render import render_clip
from .transcribe import transcribe_audio, transcribe_audio_windows


def _set_progress(project_id: str, progress: float, stage_message: str, **extra) -> None:
    storage.update_project_fields(
        project_id,
        progress=round(progress, 1),
        stage_message=stage_message,
        **extra,
    )


def run_ingest_and_analyze(
    project_id: str,
    max_clips: int = 8,
    whisper_model: str = "base",
    section_start: Optional[str] = None,
    section_end: Optional[str] = None,
    max_height: int = 1080,
    use_local_llm: bool = True,
    llm_model: str = DEFAULT_LLM_MODEL,
    use_cached_analysis: bool = False,
) -> None:
    """Background worker: optional VOD download -> probe -> audio -> whisper -> highlight detection."""
    proj = storage.get_project(project_id)
    if proj is None:
        return

    pdir = storage.project_dir(project_id)
    try:
        video_path = Path(proj.source_path) if proj.source_path else None
        heatmap = proj.heatmap
        chat_timestamps = proj.chat_timestamps
        title = proj.title

        if proj.source_type == "url" and not (video_path and video_path.is_file()):
            if not proj.source_url:
                raise ValueError("Missing source_url for URL project")
            _set_progress(project_id, 2.0, "Fetching stream info & downloading...", status="downloading")

            def _dl_cb(pct: float, msg: str) -> None:
                _set_progress(project_id, pct, msg, status="downloading")

            dl = download_vod_url(
                url=proj.source_url,
                dest_dir=pdir,
                max_height=max_height,
                section_start=section_start,
                section_end=section_end,
                progress_cb=_dl_cb,
            )
            video_path = dl["video_path"]
            heatmap = dl["heatmap"]
            chat_timestamps = dl["chat_timestamps"]
            if proj.title == "Downloading Stream..." or not proj.title:
                title = dl["title"]
            storage.update_project_fields(
                project_id,
                source_path=str(video_path),
                title=title,
                heatmap=heatmap,
                chat_timestamps=chat_timestamps,
            )

        if video_path is None or not video_path.is_file():
            raise FileNotFoundError("Source video file is missing")

        _set_progress(project_id, 44.0, "Inspecting video & detecting face cam...", status="analyzing")
        meta = probe_video(video_path)
        frame_path = pdir / "sample_frame.jpg"
        extract_sample_frame(video_path, frame_path, duration=meta["duration"])

        proj_latest = storage.get_project(project_id)
        layout = proj_latest.layout if proj_latest else proj.layout
        try:
            detected_fc = detect_facecam_rect(
                video_path,
                duration=meta["duration"],
                width=meta["width"],
                height=meta["height"],
            )
        except Exception:
            detected_fc = None
        if detected_fc is not None:
            layout = layout.model_copy(update={"facecam_rect": detected_fc})

        storage.update_project_fields(
            project_id,
            duration=meta["duration"],
            width=meta["width"],
            height=meta["height"],
            fps=meta["fps"],
            sample_frame_path=str(frame_path),
            layout=layout,
        )

        audio_scores: list[float] = []
        words = []
        cached = storage.load_analysis_cache(project_id) if use_cached_analysis else None
        if cached is not None:
            audio_scores, words = cached
            _set_progress(project_id, 85.0, "Loaded cached audio & transcript from Stream Set...")
        elif meta["has_audio"]:
            _set_progress(project_id, 55.0, "Analyzing audio energy spikes...")
            wav_path = pdir / "audio_16k.wav"
            if not wav_path.is_file() or wav_path.stat().st_size == 0:
                extract_audio_wav(video_path, wav_path)
            audio_scores = compute_audio_energy_scores(wav_path, meta["duration"])

            _set_progress(project_id, 68.0, f"Transcribing speech locally (Whisper {whisper_model})...")
            if meta["duration"] > 900.0:
                windows = select_candidate_windows(
                    duration=meta["duration"],
                    audio_scores=audio_scores,
                    heatmap=heatmap,
                    chat_timestamps=chat_timestamps,
                    max_windows=min(18, max_clips * 2 + 2),
                    window_len=70.0,
                )
                words = transcribe_audio_windows(
                    wav_path,
                    windows=windows,
                    model_size=whisper_model,
                    progress_cb=lambda pct, msg: _set_progress(project_id, pct, msg),
                )
            else:
                words = transcribe_audio(
                    wav_path,
                    model_size=whisper_model,
                    progress_cb=lambda pct, msg: _set_progress(project_id, pct, msg),
                )
            storage.save_analysis_cache(project_id, audio_scores, words)
        else:
            _set_progress(project_id, 68.0, "No audio track detected; skipping speech analysis...")

        if use_local_llm:
            _set_progress(project_id, 88.0, "Scoring highlights & generating titles with built-in Gemma...")
        else:
            _set_progress(project_id, 88.0, "Scoring & selecting top highlights...")
        clips = score_and_select_highlights(
            duration=meta["duration"],
            audio_scores=audio_scores,
            words=words,
            heatmap=heatmap,
            chat_timestamps=chat_timestamps,
            max_clips=max_clips,
            use_local_llm=use_local_llm,
            llm_model=llm_model,
        )

        storage.update_project_fields(
            project_id,
            clips=clips,
            status="ready",
            progress=100.0,
            stage_message=f"Ready — found {len(clips)} highlight clip(s)",
            error=None,
        )
    except Exception as exc:
        storage.update_project_fields(
            project_id,
            status="error",
            stage_message="Processing failed",
            error=str(exc),
        )


def run_render_clip(project_id: str, clip_id: str) -> None:
    """Render a single clip and update its status on the Project."""
    proj = storage.get_project(project_id)
    if proj is None or not proj.source_path:
        return
    source_video = Path(proj.source_path)
    meta = probe_video(source_video)
    out_dir = storage.project_dir(project_id) / "clips"

    clips = list(proj.clips)
    target_idx = next((i for i, c in enumerate(clips) if c.id == clip_id), None)
    if target_idx is None:
        return

    clips[target_idx] = clips[target_idx].model_copy(update={"status": "rendering", "error": None})
    storage.update_project_fields(project_id, clips=clips)

    try:
        out_mp4, out_srt = render_clip(
            source_video=source_video,
            clip=clips[target_idx],
            layout=proj.layout,
            caption_style=proj.caption_style,
            src_w=meta["width"],
            src_h=meta["height"],
            has_audio=meta["has_audio"],
            out_dir=out_dir,
        )
        # Re-read project in case other edits happened during render
        fresh = storage.get_project(project_id)
        if fresh is None:
            return
        fresh_clips = list(fresh.clips)
        idx2 = next((i for i, c in enumerate(fresh_clips) if c.id == clip_id), None)
        if idx2 is not None:
            fresh_clips[idx2] = fresh_clips[idx2].model_copy(
                update={
                    "status": "rendered",
                    "rendered_path": str(out_mp4),
                    "srt_path": str(out_srt) if out_srt else None,
                    "error": None,
                }
            )
            storage.update_project_fields(project_id, clips=fresh_clips)
    except Exception as exc:
        fresh = storage.get_project(project_id)
        if fresh is None:
            return
        fresh_clips = list(fresh.clips)
        idx2 = next((i for i, c in enumerate(fresh_clips) if c.id == clip_id), None)
        if idx2 is not None:
            fresh_clips[idx2] = fresh_clips[idx2].model_copy(
                update={"status": "failed", "error": str(exc)}
            )
            storage.update_project_fields(project_id, clips=fresh_clips)


def run_render_all(project_id: str, clip_ids: Optional[list[str]] = None) -> None:
    proj = storage.get_project(project_id)
    if proj is None:
        return
    ids = clip_ids or [c.id for c in proj.clips]
    for cid in ids:
        run_render_clip(project_id, cid)
