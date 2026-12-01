from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Isolate test data directory before importing app modules
TEST_DATA_DIR = Path(__file__).resolve().parent / "_tmp_api_data"
os.environ["CLIPFORGE_DATA_DIR"] = str(TEST_DATA_DIR)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import storage
from app.main import app
from app.models import LayoutConfig, NormalizedRect, Project

client = TestClient(app)


@pytest.fixture(autouse=True, scope="module")
def cleanup_tmp_data():
    yield
    shutil.rmtree(TEST_DATA_DIR, ignore_errors=True)


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["ffmpeg"] is True
    assert data["videotoolbox"] is True
    assert data["local_llm"] is True
    assert data["default_llm_model"] == "mlx-community/gemma-3-1b-it-4bit"
    assert isinstance(data["fonts"], list)


def test_profiles_crud():
    resp = client.get("/api/profiles")
    assert resp.status_code == 200
    assert len(resp.json()) >= 2

    created = client.post(
        "/api/profiles",
        json={
            "name": "Test Custom Layout",
            "layout": LayoutConfig().model_dump(),
        },
    )
    assert created.status_code == 200
    prof_id = created.json()["id"]

    deleted = client.delete(f"/api/profiles/{prof_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_url_validation_and_project_updates():
    bad = client.post("/api/projects/from-url", json={"url": "not-a-url"})
    assert bad.status_code == 400

    # Save a mock project directly via storage and test layout/caption routes
    proj = Project(id="projtest1", title="Unit Test Stream", source_type="file", status="ready")
    storage.save_project(proj)

    layout_resp = client.put(
        "/api/projects/projtest1/layout",
        json=LayoutConfig(
            mode="pip",
            facecam_rect=NormalizedRect(x=0.7, y=0.1, w=0.25, h=0.25),
            gameplay_rect=NormalizedRect(x=0.1, y=0.0, w=0.8, h=1.0),
        ).model_dump(),
    )
    assert layout_resp.status_code == 200
    assert layout_resp.json()["layout"]["mode"] == "pip"

    cap_resp = client.put(
        "/api/projects/projtest1/caption-style",
        json={"enabled": True, "font_size": 68, "words_per_group": 2},
    )
    assert cap_resp.status_code == 200
    assert cap_resp.json()["caption_style"]["words_per_group"] == 2

    del_resp = client.delete("/api/projects/projtest1")
    assert del_resp.status_code == 200


def test_oauth_status_endpoints():
    yt = client.get("/api/auth/youtube/status")
    assert yt.status_code == 200
    assert "remaining_uploads" in yt.json()

    tt = client.get("/api/auth/tiktok/status")
    assert tt.status_code == 200
    assert "redirect_uri" in tt.json()


def test_detect_facecam_and_reanalyze_route(tmp_path: Path, monkeypatch):
    import cv2
    import numpy as np
    from app import main as app_main
    from app.pipeline.layout import detect_facecam_rect

    # Create a short synthetic blank video with OpenCV
    vid_path = tmp_path / "blank.mp4"
    writer = cv2.VideoWriter(str(vid_path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 180))
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    for _ in range(10):
        writer.write(frame)
    writer.release()

    # Should run CascadeClassifier cleanly and return None on blank frames
    assert detect_facecam_rect(vid_path, duration=1.0, width=320, height=180, samples=2) is None

    # Stub background runner so reanalyze doesn't actually transcribe during unit test
    monkeypatch.setattr(app_main, "run_ingest_and_analyze", lambda **kwargs: None)

    proj = Project(
        id="projreanalyze1",
        title="Errored VOD",
        source_type="url",
        source_url="https://example.com/vod",
        source_path=str(vid_path),
        status="error",
        error="old error",
    )
    storage.save_project(proj)

    resp = client.post("/api/projects/projreanalyze1/reanalyze", json={"max_clips": 5})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "analyzing"
    assert body["error"] is None
    assert body["progress"] == 42.0

    client.delete("/api/projects/projreanalyze1")
