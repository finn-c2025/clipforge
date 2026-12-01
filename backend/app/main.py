from __future__ import annotations

import asyncio
import shutil
import subprocess
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from . import scheduler, storage
from .config import (
    AVAILABLE_LLM_MODELS,
    DEFAULT_LLM_MODEL,
    FFMPEG_BIN,
    FRONTEND_URL,
    list_available_fonts,
)
from .models import (
    CaptionStyle,
    CleanupRequest,
    ClipUpdateRequest,
    LayoutConfig,
    LoadStreamSetRequest,
    ProfileCreateRequest,
    Project,
    ReanalyzeRequest,
    SaveStreamSetRequest,
    ScheduleBatchRequest,
    ScheduledJob,
    StorageReport,
    StreamSetSummary,
    TikTokConfigRequest,
    TikTokPublishRequest,
    UrlProjectRequest,
    YouTubePublishRequest,
)
from .pipeline.ingest import probe_video
from .pipeline.layout import detect_facecam_rect
from .pipeline.llm import is_llm_available
from .pipeline.orchestrator import run_ingest_and_analyze, run_render_all, run_render_clip
from .publishers import tiktok as tiktok_pub
from .publishers import youtube as youtube_pub

def _recover_stale_jobs() -> None:
    """Mark any interrupted background jobs as resumable errors when server boots."""
    for proj in storage.list_projects():
        patch: dict[str, object] = {}
        if proj.status in ("downloading", "analyzing"):
            patch["status"] = "error"
            patch["stage_message"] = "Interrupted by server restart"
            patch["error"] = (
                "Server restarted while processing. Click 'Retry Analysis' to resume without re-downloading."
            )
        if any(c.status == "rendering" for c in proj.clips):
            patch["clips"] = [
                c.model_copy(update={"status": "detected"}) if c.status == "rendering" else c
                for c in proj.clips
            ]
        if patch:
            storage.update_project_fields(proj.id, **patch)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _recover_stale_jobs()
    stop_event = asyncio.Event()
    sched_task = asyncio.create_task(scheduler.scheduler_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        sched_task.cancel()
        try:
            await sched_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="ClipForge Local Studio API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL, "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _check_ffmpeg() -> dict[str, object]:
    try:
        v_proc = subprocess.run([FFMPEG_BIN, "-version"], capture_output=True, text=True, timeout=5)
        enc_proc = subprocess.run([FFMPEG_BIN, "-encoders"], capture_output=True, text=True, timeout=5)
        first_line = v_proc.stdout.splitlines()[0] if v_proc.stdout else ""
        has_vt = "h264_videotoolbox" in enc_proc.stdout
        return {"available": v_proc.returncode == 0, "version": first_line, "videotoolbox": has_vt}
    except Exception:
        return {"available": False, "version": "", "videotoolbox": False}


@app.get("/api/health")
def health():
    ff = _check_ffmpeg()
    return {
        "status": "ok",
        "ffmpeg": ff["available"],
        "ffmpeg_version": ff["version"],
        "videotoolbox": ff["videotoolbox"],
        "local_llm": is_llm_available(),
        "local_llm_engine": "Gemma (Apple MLX)",
        "local_llm_models": AVAILABLE_LLM_MODELS,
        "default_llm_model": DEFAULT_LLM_MODEL,
        "fonts": list_available_fonts(),
    }


@app.get("/api/projects", response_model=list[Project])
def list_projects():
    return storage.list_projects()


@app.get("/api/projects/{project_id}", response_model=Project)
def get_project(project_id: str):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return proj


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str):
    if not storage.delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"deleted": True}


@app.post("/api/projects/from-url", response_model=Project)
def create_project_from_url(req: UrlProjectRequest, background_tasks: BackgroundTasks):
    if not req.url.strip().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Enter a valid http(s) Twitch, YouTube, or VOD URL.")

    project_id = uuid.uuid4().hex[:12]
    proj = Project(
        id=project_id,
        title=req.title.strip() if req.title else "Downloading Stream...",
        source_type="url",
        source_url=req.url.strip(),
        status="downloading",
        progress=1.0,
        stage_message="Queued URL download...",
    )
    storage.save_project(proj)
    background_tasks.add_task(
        run_ingest_and_analyze,
        project_id=project_id,
        max_clips=req.max_clips,
        whisper_model=req.whisper_model,
        section_start=req.section_start,
        section_end=req.section_end,
        max_height=req.max_height,
        use_local_llm=req.use_local_llm,
        llm_model=req.llm_model,
    )
    return proj


@app.post("/api/projects/from-file", response_model=Project)
async def create_project_from_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    max_clips: int = Form(8),
    whisper_model: str = Form("base"),
    use_local_llm: bool = Form(True),
    llm_model: str = Form(DEFAULT_LLM_MODEL),
):
    project_id = uuid.uuid4().hex[:12]
    pdir = storage.project_dir(project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "stream.mp4").suffix or ".mp4"
    dest = pdir / f"source{suffix}"

    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            out.write(chunk)

    proj = Project(
        id=project_id,
        title=(title or Path(file.filename or "Stream Recording").stem),
        source_type="file",
        source_path=str(dest),
        status="analyzing",
        progress=10.0,
        stage_message="Uploaded file, starting analysis...",
    )
    storage.save_project(proj)
    background_tasks.add_task(
        run_ingest_and_analyze,
        project_id=project_id,
        max_clips=max_clips,
        whisper_model=whisper_model,
        use_local_llm=use_local_llm,
        llm_model=llm_model,
    )
    return proj


@app.post("/api/projects/{project_id}/reanalyze", response_model=Project)
def reanalyze_project(
    project_id: str,
    background_tasks: BackgroundTasks,
    req: Optional[ReanalyzeRequest] = None,
):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if not proj.source_path or not Path(proj.source_path).is_file():
        raise HTTPException(status_code=400, detail="Downloaded source video not found on disk")

    opts = req or ReanalyzeRequest()
    updated = storage.update_project_fields(
        project_id,
        status="analyzing",
        progress=42.0,
        error=None,
        stage_message="Resuming analysis from downloaded video...",
    )
    background_tasks.add_task(
        run_ingest_and_analyze,
        project_id=project_id,
        max_clips=opts.max_clips,
        whisper_model=opts.whisper_model,
        use_local_llm=opts.use_local_llm,
        llm_model=opts.llm_model,
    )
    return updated


@app.put("/api/projects/{project_id}/layout", response_model=Project)
def update_layout(project_id: str, layout: LayoutConfig):
    updated = storage.update_project_fields(project_id, layout=layout)
    if updated is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return updated


@app.post("/api/projects/{project_id}/detect-facecam", response_model=Project)
def redetect_facecam(project_id: str):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if not proj.source_path or not Path(proj.source_path).is_file():
        raise HTTPException(status_code=400, detail="Source video unavailable")
    meta = probe_video(Path(proj.source_path))
    detected = detect_facecam_rect(
        Path(proj.source_path),
        duration=meta["duration"],
        width=meta["width"],
        height=meta["height"],
    )
    if detected is None:
        raise HTTPException(status_code=404, detail="No consistent facecam region detected automatically")
    new_layout = proj.layout.model_copy(update={"facecam_rect": detected})
    return storage.update_project_fields(project_id, layout=new_layout)


@app.put("/api/projects/{project_id}/caption-style", response_model=Project)
def update_caption_style(project_id: str, style: CaptionStyle):
    updated = storage.update_project_fields(project_id, caption_style=style)
    if updated is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return updated


@app.put("/api/projects/{project_id}/clips/{clip_id}", response_model=Project)
def update_clip(project_id: str, clip_id: str, req: ClipUpdateRequest):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    clips = list(proj.clips)
    idx = next((i for i, c in enumerate(clips) if c.id == clip_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Clip not found")

    patch = {}
    if req.start is not None:
        patch["start"] = max(0.0, req.start)
    if req.end is not None:
        patch["end"] = min(proj.duration or req.end, req.end)
    if req.title is not None:
        patch["title"] = req.title
    if req.hashtags is not None:
        patch["hashtags"] = req.hashtags
    if req.words is not None:
        patch["words"] = req.words
        patch["transcript_text"] = " ".join(w.word for w in req.words)

    clips[idx] = clips[idx].model_copy(update=patch)
    if clips[idx].end <= clips[idx].start:
        raise HTTPException(status_code=400, detail="Clip end must be greater than start")
    return storage.update_project_fields(project_id, clips=clips)


@app.post("/api/projects/{project_id}/clips/{clip_id}/render")
def trigger_render_clip(project_id: str, clip_id: str, background_tasks: BackgroundTasks):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if not any(c.id == clip_id for c in proj.clips):
        raise HTTPException(status_code=404, detail="Clip not found")
    background_tasks.add_task(run_render_clip, project_id, clip_id)
    return {"queued": True, "clip_id": clip_id}


@app.post("/api/projects/{project_id}/render-all")
def trigger_render_all(project_id: str, background_tasks: BackgroundTasks):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    background_tasks.add_task(run_render_all, project_id)
    return {"queued": True, "count": len(proj.clips)}


@app.get("/api/projects/{project_id}/media/frame")
def get_sample_frame(project_id: str):
    proj = storage.get_project(project_id)
    if proj is None or not proj.sample_frame_path or not Path(proj.sample_frame_path).is_file():
        raise HTTPException(status_code=404, detail="Sample frame not found")
    return FileResponse(proj.sample_frame_path, media_type="image/jpeg")


@app.get("/api/projects/{project_id}/clips/{clip_id}/video")
def get_rendered_clip_video(project_id: str, clip_id: str):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    clip = next((c for c in proj.clips if c.id == clip_id), None)
    if clip is None or not clip.rendered_path or not Path(clip.rendered_path).is_file():
        raise HTTPException(status_code=404, detail="Rendered clip not found")
    return FileResponse(clip.rendered_path, media_type="video/mp4", filename=f"{clip.id}.mp4")


@app.get("/api/projects/{project_id}/clips/{clip_id}/srt")
def get_rendered_clip_srt(project_id: str, clip_id: str):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    clip = next((c for c in proj.clips if c.id == clip_id), None)
    if clip is None or not clip.srt_path or not Path(clip.srt_path).is_file():
        raise HTTPException(status_code=404, detail="Clip SRT not found")
    return FileResponse(clip.srt_path, media_type="text/plain", filename=f"{clip.id}.srt")


# ---- Streamer Profiles ----
@app.get("/api/profiles")
def get_profiles():
    return storage.list_profiles()


@app.post("/api/profiles")
def add_profile(req: ProfileCreateRequest):
    return storage.create_profile(req.name, req.layout)


@app.delete("/api/profiles/{profile_id}")
def remove_profile(profile_id: str):
    if not storage.delete_profile(profile_id):
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"deleted": True}


# ---- YouTube OAuth & Publishing ----
@app.get("/api/auth/youtube/status")
def youtube_status():
    return youtube_pub.get_status()


@app.post("/api/auth/youtube/secrets")
async def youtube_upload_secrets(file: UploadFile = File(...)):
    raw = await file.read()
    try:
        youtube_pub.save_client_secrets(raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return youtube_pub.get_status()


@app.get("/api/auth/youtube/start")
def youtube_auth_start():
    try:
        return {"auth_url": youtube_pub.get_auth_url()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/auth/youtube/callback")
def youtube_auth_callback(code: str, state: Optional[str] = None):
    try:
        youtube_pub.handle_oauth_callback(code, state)
        return HTMLResponse(
            "<html><body style='font-family:sans-serif;background:#111;color:#fff;padding:40px'>"
            "<h2>YouTube connected!</h2><p>You can close this tab and return to ClipForge.</p>"
            "<script>if(window.opener){window.opener.postMessage('oauth-complete','*');}</script>"
            "</body></html>"
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/youtube/disconnect")
def youtube_disconnect():
    youtube_pub.disconnect()
    return youtube_pub.get_status()


@app.post("/api/projects/{project_id}/clips/{clip_id}/publish/youtube")
def publish_clip_youtube(project_id: str, clip_id: str, req: YouTubePublishRequest):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    clip = next((c for c in proj.clips if c.id == clip_id), None)
    if clip is None or not clip.rendered_path:
        raise HTTPException(status_code=400, detail="Clip must be rendered before publishing")
    try:
        result = youtube_pub.upload_short(
            video_path=Path(clip.rendered_path),
            title=req.title or clip.title,
            description=req.description or f"{clip.transcript_text}\n\n{' '.join(clip.hashtags)}",
            tags=req.tags or clip.hashtags,
            privacy_status=req.privacy_status,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    clips = list(proj.clips)
    idx = next(i for i, c in enumerate(clips) if c.id == clip_id)
    pub_map = dict(clips[idx].publish_results)
    pub_map["youtube"] = result
    clips[idx] = clips[idx].model_copy(update={"publish_results": pub_map})
    storage.update_project_fields(project_id, clips=clips)
    return result


# ---- TikTok OAuth & Publishing ----
@app.get("/api/auth/tiktok/status")
def tiktok_status():
    return tiktok_pub.get_status()


@app.post("/api/auth/tiktok/config")
def tiktok_save_config(req: TikTokConfigRequest):
    tiktok_pub.save_config(req.client_key, req.client_secret)
    return tiktok_pub.get_status()


@app.get("/api/auth/tiktok/start")
def tiktok_auth_start():
    try:
        return {"auth_url": tiktok_pub.get_auth_url()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/auth/tiktok/callback")
def tiktok_auth_callback(code: str, state: Optional[str] = None):
    try:
        tiktok_pub.handle_oauth_callback(code, state)
        return HTMLResponse(
            "<html><body style='font-family:sans-serif;background:#111;color:#fff;padding:40px'>"
            "<h2>TikTok connected!</h2><p>You can close this tab and return to ClipForge.</p>"
            "<script>if(window.opener){window.opener.postMessage('oauth-complete','*');}</script>"
            "</body></html>"
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/tiktok/disconnect")
def tiktok_disconnect():
    tiktok_pub.disconnect()
    return tiktok_pub.get_status()


@app.post("/api/projects/{project_id}/clips/{clip_id}/publish/tiktok")
def publish_clip_tiktok(project_id: str, clip_id: str, req: TikTokPublishRequest):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    clip = next((c for c in proj.clips if c.id == clip_id), None)
    if clip is None or not clip.rendered_path:
        raise HTTPException(status_code=400, detail="Clip must be rendered before publishing")
    try:
        result = tiktok_pub.upload_video(
            video_path=Path(clip.rendered_path),
            mode=req.mode,
            title=req.title or f"{clip.title} {' '.join(clip.hashtags)}",
            privacy_level=req.privacy_level,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    clips = list(proj.clips)
    idx = next(i for i, c in enumerate(clips) if c.id == clip_id)
    pub_map = dict(clips[idx].publish_results)
    pub_map["tiktok"] = result
    clips[idx] = clips[idx].model_copy(update={"publish_results": pub_map})
    storage.update_project_fields(project_id, clips=clips)
    return result


# ---- Persistent Stream Sets ----
@app.get("/api/stream-sets", response_model=list[StreamSetSummary])
def list_stream_sets():
    return storage.list_stream_sets()


@app.post("/api/projects/{project_id}/save-set", response_model=StreamSetSummary)
def save_project_stream_set(project_id: str, req: Optional[SaveStreamSetRequest] = None):
    proj = storage.get_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if proj.duration <= 0.0 and proj.source_path and Path(proj.source_path).is_file():
        try:
            meta = probe_video(Path(proj.source_path))
            storage.update_project_fields(
                project_id,
                duration=meta["duration"],
                width=meta["width"],
                height=meta["height"],
                fps=meta["fps"],
            )
        except Exception:
            pass
    opts = req or SaveStreamSetRequest()
    try:
        return storage.save_project_as_stream_set(
            project_id=project_id,
            name=opts.name,
            include_wav=opts.include_wav,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/projects/from-set", response_model=Project)
def create_project_from_stream_set(req: LoadStreamSetRequest, background_tasks: BackgroundTasks):
    loaded = storage.load_stream_set_manifest(req.set_id)
    if loaded is None:
        raise HTTPException(status_code=404, detail="Saved Stream Set not found")
    sdir, manifest = loaded
    src_filename = manifest.get("source_filename", "source.mp4")
    src_target = (sdir / src_filename).resolve()
    if not src_target.is_file():
        raise HTTPException(status_code=404, detail="Stream Set source video is missing")

    project_id = uuid.uuid4().hex[:12]
    pdir = storage.project_dir(project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    dest_video = pdir / src_filename
    try:
        dest_video.symlink_to(src_target)
    except OSError:
        shutil.copy2(src_target, dest_video)

    frame_dest = pdir / "sample_frame.jpg"
    if (sdir / "sample_frame.jpg").is_file():
        shutil.copy2(sdir / "sample_frame.jpg", frame_dest)

    if (sdir / "analysis_cache.json").is_file():
        shutil.copy2(sdir / "analysis_cache.json", pdir / "analysis_cache.json")

    if (sdir / "audio_16k.wav").is_file():
        try:
            (pdir / "audio_16k.wav").symlink_to((sdir / "audio_16k.wav").resolve())
        except OSError:
            pass

    layout = LayoutConfig.model_validate(manifest.get("layout", {}))
    caption_style = CaptionStyle.model_validate(manifest.get("caption_style", {}))
    proj = Project(
        id=project_id,
        title=(req.title.strip() if req.title else f"{manifest.get('name', 'Stream Set')} (Test)"),
        source_type="file",
        source_url=manifest.get("source_url"),
        source_path=str(dest_video),
        sample_frame_path=str(frame_dest) if frame_dest.is_file() else None,
        duration=float(manifest.get("duration", 0.0)),
        width=int(manifest.get("width", 1920)),
        height=int(manifest.get("height", 1080)),
        fps=float(manifest.get("fps", 30.0)),
        status="analyzing",
        progress=15.0,
        stage_message="Loaded saved Stream Set, starting analysis...",
        layout=layout,
        caption_style=caption_style,
        heatmap=manifest.get("heatmap", []),
        chat_timestamps=manifest.get("chat_timestamps", []),
    )
    storage.save_project(proj)
    background_tasks.add_task(
        run_ingest_and_analyze,
        project_id=project_id,
        max_clips=req.max_clips,
        whisper_model=req.whisper_model,
        use_local_llm=req.use_local_llm,
        llm_model=req.llm_model,
        use_cached_analysis=(req.mode == "fast_rescore"),
    )
    return proj


@app.delete("/api/stream-sets/{set_id}")
def remove_stream_set(set_id: str):
    if not storage.delete_stream_set(set_id):
        raise HTTPException(status_code=404, detail="Stream Set not found")
    return {"deleted": True}


# ---- Storage & Bloat Cleanup ----
@app.get("/api/storage", response_model=StorageReport)
def get_storage_report():
    return storage.inspect_storage()


@app.post("/api/storage/cleanup")
def run_storage_cleanup(req: CleanupRequest):
    return storage.cleanup_storage(req)


# ---- Scheduled Publishing Queue ----
@app.get("/api/schedule", response_model=list[ScheduledJob])
def list_schedule():
    return storage.list_scheduled_jobs()


@app.post("/api/schedule/batch", response_model=list[ScheduledJob])
def create_schedule_batch(req: ScheduleBatchRequest, background_tasks: BackgroundTasks):
    try:
        jobs = scheduler.schedule_batch(req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    background_tasks.add_task(scheduler.process_due_jobs)
    return jobs


@app.post("/api/schedule/run-now/{job_id}", response_model=ScheduledJob)
def run_schedule_job_now(job_id: str):
    job = next((j for j in storage.list_scheduled_jobs() if j.id == job_id), None)
    if job is None:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    return scheduler.execute_job(job)


@app.delete("/api/schedule/{job_id}")
def delete_schedule_job(job_id: str):
    if not storage.delete_scheduled_job(job_id):
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    return {"deleted": True}
