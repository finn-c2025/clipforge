from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import storage
from .models import ScheduleBatchRequest, ScheduledJob
from .publishers import tiktok as tiktok_pub
from .publishers import youtube as youtube_pub


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.now(timezone.utc) + timedelta(minutes=15)
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def schedule_batch(req: ScheduleBatchRequest) -> list[ScheduledJob]:
    proj = storage.get_project(req.project_id)
    if proj is None:
        raise FileNotFoundError("Project not found")

    clip_map = {c.id: c for c in proj.clips}
    base_time = _parse_iso(req.start_at)
    new_jobs: list[ScheduledJob] = []

    for idx, cid in enumerate(req.clip_ids):
        clip = clip_map.get(cid)
        if clip is None or not clip.rendered_path or not Path(clip.rendered_path).is_file():
            raise ValueError(f"Clip {cid} must be rendered before scheduling")
        slot_dt = base_time + timedelta(hours=req.interval_hours * idx)
        slot_iso = _format_iso(slot_dt)
        desc = f"{clip.transcript_text}\n\n{' '.join(clip.hashtags)}".strip()

        for platform in req.platforms:
            new_jobs.append(
                ScheduledJob(
                    id=uuid.uuid4().hex[:10],
                    project_id=proj.id,
                    clip_id=clip.id,
                    clip_title=clip.title,
                    platform=platform,
                    scheduled_at=slot_iso,
                    title=clip.title,
                    description=desc,
                    tags=list(clip.hashtags),
                    privacy_status=req.privacy_status,
                    tiktok_mode=req.tiktok_mode,
                    use_native_publish_at=(platform == "youtube" and req.use_native_youtube_schedule),
                )
            )

    return storage.add_scheduled_jobs(new_jobs)


def execute_job(job: ScheduledJob) -> ScheduledJob:
    proj = storage.get_project(job.project_id)
    if proj is None:
        updated = storage.update_scheduled_job(job.id, status="failed", error="Project no longer exists")
        return updated or job

    clip = next((c for c in proj.clips if c.id == job.clip_id), None)
    if clip is None or not clip.rendered_path or not Path(clip.rendered_path).is_file():
        updated = storage.update_scheduled_job(job.id, status="failed", error="Rendered clip file missing")
        return updated or job

    storage.update_scheduled_job(job.id, status="running", error=None)
    try:
        now = datetime.now(timezone.utc)
        sched_dt = _parse_iso(job.scheduled_at)
        if job.platform == "youtube":
            publish_at = job.scheduled_at if (job.use_native_publish_at and sched_dt > now + timedelta(minutes=2)) else None
            res = youtube_pub.upload_short(
                video_path=Path(clip.rendered_path),
                title=job.title,
                description=job.description,
                tags=job.tags,
                privacy_status=job.privacy_status,
                publish_at=publish_at,
            )
        else:
            res = tiktok_pub.upload_video(
                video_path=Path(clip.rendered_path),
                mode=job.tiktok_mode,
                title=f"{job.title} {' '.join(job.tags)}".strip(),
                privacy_level="SELF_ONLY" if job.privacy_status == "private" else "PUBLIC_TO_EVERYONE",
            )

        # Record publish result on clip
        fresh = storage.get_project(job.project_id)
        if fresh is not None:
            clips = list(fresh.clips)
            c_idx = next((i for i, c in enumerate(clips) if c.id == job.clip_id), None)
            if c_idx is not None:
                pub_map = dict(clips[c_idx].publish_results)
                pub_map[job.platform] = res
                clips[c_idx] = clips[c_idx].model_copy(update={"publish_results": pub_map})
                storage.update_project_fields(job.project_id, clips=clips)

        updated = storage.update_scheduled_job(job.id, status="completed", result=res, error=None)
        return updated or job
    except Exception as exc:
        updated = storage.update_scheduled_job(job.id, status="failed", error=str(exc))
        return updated or job


def process_due_jobs() -> int:
    """Process any due scheduled jobs (and native YouTube publishAt jobs within today's quota)."""
    now = datetime.now(timezone.utc)
    jobs = storage.list_scheduled_jobs()
    processed = 0

    for job in jobs:
        if job.status != "pending":
            continue
        sched_dt = _parse_iso(job.scheduled_at)

        if job.platform == "youtube":
            quota = storage.get_youtube_quota()
            remaining = max(0, (quota["limit"] - quota["used"]) // 1600)
            if remaining <= 0:
                continue
            if job.use_native_publish_at or sched_dt <= now:
                execute_job(job)
                processed += 1
        else:
            if sched_dt <= now:
                execute_job(job)
                processed += 1

    return processed


async def scheduler_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(process_due_jobs)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            continue
