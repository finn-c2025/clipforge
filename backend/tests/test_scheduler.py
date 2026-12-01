from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as app_main
from app import scheduler, storage
from app.models import ClipCandidate, Project, ScheduleBatchRequest


@pytest.fixture
def isolated_sched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    projects_dir = data_dir / "projects"
    tokens_dir = data_dir / "tokens"
    for d in (data_dir, projects_dir, tokens_dir):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)
    monkeypatch.setattr(storage, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(storage, "TOKENS_DIR", tokens_dir)
    return data_dir, projects_dir


def test_schedule_batch_and_quota_rollover(isolated_sched, monkeypatch: pytest.MonkeyPatch):
    _, projects_dir = isolated_sched
    pid = "schedproj1"
    pdir = projects_dir / pid / "clips"
    pdir.mkdir(parents=True, exist_ok=True)

    clips = []
    for i in range(3):
        mp4 = pdir / f"c{i}.mp4"
        mp4.write_bytes(b"mp4")
        clips.append(
            ClipCandidate(
                id=f"c{i}",
                start=0.0,
                end=25.0,
                title=f"Clip {i}",
                hashtags=["#Shorts"],
                status="rendered",
                rendered_path=str(mp4),
            )
        )
    storage.save_project(Project(id=pid, title="Sched Test", source_type="file", status="ready", clips=clips))

    jobs = scheduler.schedule_batch(
        ScheduleBatchRequest(
            project_id=pid,
            clip_ids=["c0", "c1", "c2"],
            platforms=["youtube"],
            start_at="2099-01-01T12:00:00Z",
            interval_hours=8.0,
            use_native_youtube_schedule=True,
        )
    )
    assert len(jobs) == 3
    assert jobs[0].scheduled_at == "2099-01-01T12:00:00Z"
    assert jobs[1].scheduled_at == "2099-01-01T20:00:00Z"
    assert jobs[2].scheduled_at == "2099-01-02T04:00:00Z"

    # Simulate only 1 YouTube upload remaining today -> only 1 job should run now, 2 roll over
    storage.increment_youtube_quota(1600 * 5)  # 8000 used, 2000 left -> 1 upload
    called = []

    def fake_upload(video_path, title, description, tags, privacy_status="private", publish_at=None):
        called.append((title, publish_at))
        storage.increment_youtube_quota(1600)
        return {"platform": "youtube", "video_id": "vid123", "publish_at": publish_at}

    monkeypatch.setattr(scheduler.youtube_pub, "upload_short", fake_upload)

    processed = scheduler.process_due_jobs()
    assert processed == 1
    assert len(called) == 1
    assert called[0][1] == "2099-01-01T12:00:00Z"

    updated_jobs = storage.list_scheduled_jobs()
    assert updated_jobs[0].status == "completed"
    assert updated_jobs[1].status == "pending"
    assert updated_jobs[2].status == "pending"

    # Test API delete
    client = TestClient(app_main.app)
    del_resp = client.delete(f"/api/schedule/{updated_jobs[1].id}")
    assert del_resp.status_code == 200
    assert len(storage.list_scheduled_jobs()) == 2
