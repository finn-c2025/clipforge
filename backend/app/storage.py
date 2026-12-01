from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from .config import DATA_DIR, PROFILES_DIR, PROJECTS_DIR, STREAM_SETS_DIR, TOKENS_DIR
from .models import (
    CaptionStyle,
    CleanupRequest,
    LayoutConfig,
    NormalizedRect,
    Project,
    ScheduledJob,
    StorageProjectItem,
    StorageReport,
    StreamSetSummary,
    StreamerProfile,
    WordTimestamp,
    utc_now_iso,
)

_LOCK = threading.RLock()


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def project_dir(project_id: str) -> Path:
    return PROJECTS_DIR / project_id


def project_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "project.json"


def save_project(project: Project) -> Project:
    with _LOCK:
        _atomic_write_json(project_json_path(project.id), project.model_dump())
    return project


def get_project(project_id: str) -> Project | None:
    path = project_json_path(project_id)
    if not path.is_file():
        return None
    with _LOCK:
        data = json.loads(path.read_text(encoding="utf-8"))
    return Project.model_validate(data)


def list_projects() -> list[Project]:
    projects: list[Project] = []
    if not PROJECTS_DIR.exists():
        return projects
    with _LOCK:
        for child in PROJECTS_DIR.iterdir():
            pjson = child / "project.json"
            if pjson.is_file():
                try:
                    data = json.loads(pjson.read_text(encoding="utf-8"))
                    projects.append(Project.model_validate(data))
                except Exception:
                    continue
    projects.sort(key=lambda p: p.created_at, reverse=True)
    return projects


def delete_project(project_id: str) -> bool:
    pdir = project_dir(project_id)
    if not pdir.exists():
        return False
    with _LOCK:
        shutil.rmtree(pdir, ignore_errors=True)
    return True


def update_project_fields(project_id: str, **fields: Any) -> Project | None:
    with _LOCK:
        proj = get_project(project_id)
        if proj is None:
            return None
        updated = proj.model_copy(update=fields)
        save_project(updated)
        return updated


def _profiles_path() -> Path:
    return PROFILES_DIR / "profiles.json"


def _default_profiles() -> list[StreamerProfile]:
    return [
        StreamerProfile(
            id="default-bottom-left",
            name="Standard Bottom-Left Facecam",
            layout=LayoutConfig(
                mode="split_screen",
                facecam_rect=NormalizedRect(x=0.02, y=0.68, w=0.24, h=0.28),
                gameplay_rect=NormalizedRect(x=0.18, y=0.0, w=0.64, h=1.0),
                facecam_ratio=0.34,
            ),
        ),
        StreamerProfile(
            id="default-top-right",
            name="Standard Top-Right Facecam",
            layout=LayoutConfig(
                mode="split_screen",
                facecam_rect=NormalizedRect(x=0.74, y=0.04, w=0.24, h=0.28),
                gameplay_rect=NormalizedRect(x=0.18, y=0.0, w=0.64, h=1.0),
                facecam_ratio=0.34,
            ),
        ),
    ]


def list_profiles() -> list[StreamerProfile]:
    path = _profiles_path()
    with _LOCK:
        if not path.is_file():
            defaults = _default_profiles()
            _atomic_write_json(path, [p.model_dump() for p in defaults])
            return defaults
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [StreamerProfile.model_validate(item) for item in raw]


def create_profile(name: str, layout: LayoutConfig) -> StreamerProfile:
    with _LOCK:
        profiles = list_profiles()
        profile = StreamerProfile(id=uuid.uuid4().hex[:10], name=name, layout=layout)
        profiles.append(profile)
        _atomic_write_json(_profiles_path(), [p.model_dump() for p in profiles])
        return profile


def delete_profile(profile_id: str) -> bool:
    with _LOCK:
        profiles = list_profiles()
        filtered = [p for p in profiles if p.id != profile_id]
        if len(filtered) == len(profiles):
            return False
        _atomic_write_json(_profiles_path(), [p.model_dump() for p in filtered])
        return True


def _quota_path() -> Path:
    return TOKENS_DIR / "quota.json"


def get_youtube_quota() -> dict[str, Any]:
    today = date.today().isoformat()
    path = _quota_path()
    with _LOCK:
        if not path.is_file():
            return {"date": today, "used": 0, "limit": 10000}
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("date") != today:
            return {"date": today, "used": 0, "limit": 10000}
        return {"date": today, "used": int(data.get("used", 0)), "limit": 10000}


def increment_youtube_quota(units: int = 1600) -> dict[str, Any]:
    with _LOCK:
        current = get_youtube_quota()
        current["used"] = current["used"] + units
        _atomic_write_json(_quota_path(), current)
        return current


# ---- Analysis Cache ----

def analysis_cache_path(project_id: str) -> Path:
    return project_dir(project_id) / "analysis_cache.json"


def save_analysis_cache(
    project_id: str,
    audio_scores: list[float],
    words: list[WordTimestamp],
) -> None:
    payload = {
        "audio_scores": audio_scores,
        "words": [w.model_dump() for w in words],
    }
    with _LOCK:
        _atomic_write_json(analysis_cache_path(project_id), payload)


def load_analysis_cache(project_id: str) -> tuple[list[float], list[WordTimestamp]] | None:
    path = analysis_cache_path(project_id)
    if not path.is_file():
        return None
    try:
        with _LOCK:
            data = json.loads(path.read_text(encoding="utf-8"))
        scores = [float(x) for x in data.get("audio_scores", [])]
        words = [WordTimestamp.model_validate(w) for w in data.get("words", [])]
        return scores, words
    except Exception:
        return None


# ---- Persistent Stream Sets ----

def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-._")
    return (slug[:48] or "stream-set").lower()


def _safe_file_bytes(path: Path) -> int:
    try:
        if path.is_symlink() or not path.is_file():
            return 0
        return path.stat().st_size
    except OSError:
        return 0


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        if not item.is_symlink() and item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def _resolve_set_dir(set_id: str) -> Path | None:
    if not set_id or "/" in set_id or "\\" in set_id or ".." in set_id:
        return None
    if not STREAM_SETS_DIR.exists():
        return None
    for child in STREAM_SETS_DIR.iterdir():
        if not child.is_dir():
            continue
        mpath = child / "manifest.json"
        if mpath.is_file():
            try:
                data = json.loads(mpath.read_text(encoding="utf-8"))
                if data.get("id") == set_id:
                    return child
            except Exception:
                continue
        if child.name == set_id:
            return child
    return None


def save_project_as_stream_set(
    project_id: str,
    name: str | None = None,
    include_wav: bool = False,
) -> StreamSetSummary:
    proj = get_project(project_id)
    if proj is None:
        raise FileNotFoundError("Project not found")
    if not proj.source_path:
        raise ValueError("Project has no downloaded or uploaded video yet")

    src_video = Path(proj.source_path)
    if not src_video.exists():
        raise FileNotFoundError("Source video file is missing on disk")
    # Resolve through symlink if project was itself loaded from a set
    src_video_real = src_video.resolve()

    set_id = uuid.uuid4().hex[:10]
    set_name = (name or proj.title or "Stream Set").strip()
    dest_dir = STREAM_SETS_DIR / f"{_slugify(set_name)}_{set_id}"
    dest_dir.mkdir(parents=True, exist_ok=True)

    source_filename = f"source{src_video_real.suffix or '.mp4'}"
    shutil.copy2(src_video_real, dest_dir / source_filename)

    pdir = project_dir(project_id)
    if proj.sample_frame_path and Path(proj.sample_frame_path).is_file():
        shutil.copy2(proj.sample_frame_path, dest_dir / "sample_frame.jpg")
    elif (pdir / "sample_frame.jpg").is_file():
        shutil.copy2(pdir / "sample_frame.jpg", dest_dir / "sample_frame.jpg")

    cache_file = analysis_cache_path(project_id)
    if cache_file.is_file():
        shutil.copy2(cache_file, dest_dir / "analysis_cache.json")

    if include_wav and (pdir / "audio_16k.wav").is_file():
        shutil.copy2(pdir / "audio_16k.wav", dest_dir / "audio_16k.wav")

    manifest = {
        "id": set_id,
        "name": set_name,
        "source_url": proj.source_url,
        "source_filename": source_filename,
        "duration": proj.duration,
        "width": proj.width,
        "height": proj.height,
        "fps": proj.fps,
        "heatmap": proj.heatmap,
        "chat_timestamps": proj.chat_timestamps,
        "layout": proj.layout.model_dump(),
        "caption_style": proj.caption_style.model_dump(),
        "created_at": utc_now_iso(),
    }
    _atomic_write_json(dest_dir / "manifest.json", manifest)

    return StreamSetSummary(
        id=set_id,
        name=set_name,
        path=str(dest_dir),
        source_url=proj.source_url,
        duration=proj.duration,
        width=proj.width,
        height=proj.height,
        fps=proj.fps,
        size_bytes=_dir_bytes(dest_dir),
        has_cached_analysis=(dest_dir / "analysis_cache.json").is_file(),
        has_heatmap=bool(proj.heatmap or proj.chat_timestamps),
        created_at=manifest["created_at"],
    )


def list_stream_sets() -> list[StreamSetSummary]:
    results: list[StreamSetSummary] = []
    if not STREAM_SETS_DIR.exists():
        return results
    with _LOCK:
        for child in STREAM_SETS_DIR.iterdir():
            if not child.is_dir():
                continue
            mpath = child / "manifest.json"
            if not mpath.is_file():
                continue
            try:
                m = json.loads(mpath.read_text(encoding="utf-8"))
                src_file = child / m.get("source_filename", "source.mp4")
                if not src_file.is_file():
                    continue
                results.append(
                    StreamSetSummary(
                        id=str(m["id"]),
                        name=str(m.get("name") or child.name),
                        path=str(child),
                        source_url=m.get("source_url"),
                        duration=float(m.get("duration", 0.0)),
                        width=int(m.get("width", 1920)),
                        height=int(m.get("height", 1080)),
                        fps=float(m.get("fps", 30.0)),
                        size_bytes=_dir_bytes(child),
                        has_cached_analysis=(child / "analysis_cache.json").is_file(),
                        has_heatmap=bool(m.get("heatmap") or m.get("chat_timestamps")),
                        created_at=str(m.get("created_at") or ""),
                    )
                )
            except Exception:
                continue
    results.sort(key=lambda s: s.created_at, reverse=True)
    return results


def load_stream_set_manifest(set_id: str) -> tuple[Path, dict[str, Any]] | None:
    sdir = _resolve_set_dir(set_id)
    if sdir is None:
        return None
    mpath = sdir / "manifest.json"
    if not mpath.is_file():
        return None
    return sdir, json.loads(mpath.read_text(encoding="utf-8"))


def delete_stream_set(set_id: str) -> bool:
    sdir = _resolve_set_dir(set_id)
    if sdir is None:
        return False
    with _LOCK:
        shutil.rmtree(sdir, ignore_errors=True)
    return True


# ---- Storage Inspection & Bloat Cleanup ----

def _is_temp_bloat_file(path: Path) -> bool:
    name = path.name.lower()
    return (
        name == "audio_16k.wav"
        or name.endswith(".part")
        or name.endswith(".ytdl")
        or name.endswith(".live_chat.json")
    )


def inspect_storage() -> StorageReport:
    items: list[StorageProjectItem] = []
    total_project_bytes = 0
    orphan_bytes = 0
    temp_wav_bytes = 0
    rendered_clips_bytes = 0

    if PROJECTS_DIR.exists():
        with _LOCK:
            for child in sorted(PROJECTS_DIR.iterdir(), key=lambda p: p.name):
                if not child.is_dir():
                    continue
                pjson = child / "project.json"
                orphaned = not pjson.is_file()
                title = f"Orphaned folder ({child.name})"
                status = "orphan"
                if not orphaned:
                    try:
                        pdata = json.loads(pjson.read_text(encoding="utf-8"))
                        title = str(pdata.get("title") or child.name)
                        status = str(pdata.get("status") or "unknown")
                    except Exception:
                        orphaned = True

                source_b = 0
                temp_b = 0
                clips_b = 0
                total_b = 0

                for entry in child.rglob("*"):
                    if entry.is_symlink():
                        continue
                    if entry.is_file():
                        sz = _safe_file_bytes(entry)
                        total_b += sz
                        if entry.parent == child and entry.name.startswith("source.") and not _is_temp_bloat_file(entry):
                            source_b += sz
                        elif child / "clips" in entry.parents:
                            if "_cap_assets_" in str(entry):
                                temp_b += sz
                            else:
                                clips_b += sz
                        elif _is_temp_bloat_file(entry):
                            temp_b += sz

                total_project_bytes += total_b
                if orphaned:
                    orphan_bytes += total_b
                temp_wav_bytes += temp_b
                rendered_clips_bytes += clips_b

                items.append(
                    StorageProjectItem(
                        id=child.name,
                        title=title,
                        status=status,
                        orphaned=orphaned,
                        total_bytes=total_b,
                        source_bytes=source_b,
                        temp_bytes=temp_b,
                        clips_bytes=clips_b,
                        path=str(child),
                    )
                )

    items.sort(key=lambda x: x.total_bytes, reverse=True)
    stream_sets_bytes = _dir_bytes(STREAM_SETS_DIR)

    return StorageReport(
        projects_dir=str(PROJECTS_DIR),
        stream_sets_dir=str(STREAM_SETS_DIR),
        total_project_bytes=total_project_bytes,
        orphan_bytes=orphan_bytes,
        temp_wav_bytes=temp_wav_bytes,
        rendered_clips_bytes=rendered_clips_bytes,
        stream_sets_bytes=stream_sets_bytes,
        projects=items,
    )


def cleanup_storage(req: CleanupRequest) -> dict[str, Any]:
    removed_items: list[str] = []
    freed_bytes = 0
    delete_ids = set(req.delete_project_ids)

    if PROJECTS_DIR.exists():
        with _LOCK:
            for child in list(PROJECTS_DIR.iterdir()):
                if not child.is_dir():
                    continue
                pid = child.name
                pjson = child / "project.json"
                orphaned = not pjson.is_file()
                status = "orphan"
                if not orphaned:
                    try:
                        status = str(json.loads(pjson.read_text(encoding="utf-8")).get("status") or "")
                    except Exception:
                        orphaned = True

                remove_whole = (
                    pid in delete_ids
                    or (req.remove_orphans and orphaned)
                    or (req.remove_errored_projects and status == "error")
                )
                if remove_whole:
                    sz = _dir_bytes(child)
                    shutil.rmtree(child, ignore_errors=True)
                    freed_bytes += sz
                    removed_items.append(f"project:{pid}")
                    continue

                if req.remove_temp_wavs:
                    for item in list(child.rglob("*")):
                        if item.is_dir() and item.name.startswith("_cap_assets_"):
                            sz = _dir_bytes(item)
                            shutil.rmtree(item, ignore_errors=True)
                            freed_bytes += sz
                            removed_items.append(f"temp:{pid}/{item.name}")
                        elif item.is_file() and not item.is_symlink() and _is_temp_bloat_file(item):
                            sz = _safe_file_bytes(item)
                            item.unlink(missing_ok=True)
                            freed_bytes += sz
                            removed_items.append(f"temp:{pid}/{item.name}")

                if req.remove_rendered_clips:
                    clips_dir = child / "clips"
                    if clips_dir.is_dir():
                        sz = _dir_bytes(clips_dir)
                        shutil.rmtree(clips_dir, ignore_errors=True)
                        freed_bytes += sz
                        removed_items.append(f"clips:{pid}")
                    proj = get_project(pid)
                    if proj and proj.clips:
                        reset_clips = [
                            c.model_copy(update={"status": "detected", "rendered_path": None, "srt_path": None})
                            if c.status == "rendered"
                            else c
                            for c in proj.clips
                        ]
                        update_project_fields(pid, clips=reset_clips)

    return {
        "freed_bytes": freed_bytes,
        "removed_items": removed_items,
        "report": inspect_storage().model_dump(),
    }


# ---- Scheduled Publishing Queue ----

def _schedule_path() -> Path:
    return DATA_DIR / "schedule.json"


def list_scheduled_jobs() -> list[ScheduledJob]:
    path = _schedule_path()
    with _LOCK:
        if not path.is_file():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            jobs = [ScheduledJob.model_validate(item) for item in raw]
            jobs.sort(key=lambda j: j.scheduled_at)
            return jobs
        except Exception:
            return []


def save_scheduled_jobs(jobs: list[ScheduledJob]) -> None:
    with _LOCK:
        _atomic_write_json(_schedule_path(), [j.model_dump() for j in jobs])


def add_scheduled_jobs(new_jobs: list[ScheduledJob]) -> list[ScheduledJob]:
    with _LOCK:
        existing = list_scheduled_jobs()
        existing.extend(new_jobs)
        existing.sort(key=lambda j: j.scheduled_at)
        save_scheduled_jobs(existing)
        return existing


def update_scheduled_job(job_id: str, **fields: Any) -> ScheduledJob | None:
    with _LOCK:
        jobs = list_scheduled_jobs()
        for idx, j in enumerate(jobs):
            if j.id == job_id:
                jobs[idx] = j.model_copy(update=fields)
                save_scheduled_jobs(jobs)
                return jobs[idx]
        return None


def delete_scheduled_job(job_id: str) -> bool:
    with _LOCK:
        jobs = list_scheduled_jobs()
        filtered = [j for j in jobs if j.id != job_id]
        if len(filtered) == len(jobs):
            return False
        save_scheduled_jobs(filtered)
        return True
