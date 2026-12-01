from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as app_main
from app import storage
from app.config import FFMPEG_BIN
from app.models import CleanupRequest, Project, WordTimestamp
from app.pipeline import orchestrator


def _make_tiny_mp4(out_path: Path, duration: float = 3.0) -> None:
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=320x180:rate=10:duration={duration}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:sample_rate=16000:duration={duration}",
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


@pytest.fixture
def isolated_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    projects_dir = data_dir / "projects"
    profiles_dir = data_dir / "profiles"
    tokens_dir = data_dir / "tokens"
    sets_dir = tmp_path / "ClipForgeSets"
    for d in (data_dir, projects_dir, profiles_dir, tokens_dir, sets_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(storage, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(storage, "PROFILES_DIR", profiles_dir)
    monkeypatch.setattr(storage, "TOKENS_DIR", tokens_dir)
    monkeypatch.setattr(storage, "STREAM_SETS_DIR", sets_dir)
    return projects_dir, sets_dir


def test_stream_set_save_load_fast_rescore_and_delete(isolated_dirs, monkeypatch: pytest.MonkeyPatch):
    projects_dir, sets_dir = isolated_dirs
    client = TestClient(app_main.app)

    # Create a ready project with synthetic video + cached analysis
    pid = "origproj01"
    pdir = projects_dir / pid
    pdir.mkdir(parents=True, exist_ok=True)
    vid = pdir / "source.mp4"
    _make_tiny_mp4(vid, duration=4.0)

    proj = Project(
        id=pid,
        title="My Test Stream",
        source_type="url",
        source_url="https://youtube.com/watch?v=test",
        source_path=str(vid),
        duration=4.0,
        width=320,
        height=180,
        fps=10.0,
        status="ready",
    )
    storage.save_project(proj)
    storage.save_analysis_cache(
        pid,
        [0.2, 0.9, 0.85, 0.3],
        [
            WordTimestamp(word="oh", start=1.0, end=1.2),
            WordTimestamp(word="my", start=1.25, end=1.45),
            WordTimestamp(word="god", start=1.5, end=1.9),
        ],
    )

    # Save as reusable Stream Set
    save_resp = client.post(f"/api/projects/{pid}/save-set", json={"name": "Trees Test Set"})
    assert save_resp.status_code == 200
    saved = save_resp.json()
    assert saved["name"] == "Trees Test Set"
    assert saved["has_cached_analysis"] is True
    assert saved["size_bytes"] > 0

    sets_resp = client.get("/api/stream-sets")
    assert sets_resp.status_code == 200
    assert len(sets_resp.json()) == 1

    # Load a new test project from the Stream Set using fast_rescore without calling Whisper
    def fail_if_whisper_called(*args, **kwargs):
        raise AssertionError("Whisper should not run during fast_rescore when cache exists")

    monkeypatch.setattr(orchestrator, "transcribe_audio", fail_if_whisper_called)
    monkeypatch.setattr(orchestrator, "transcribe_audio_windows", fail_if_whisper_called)

    load_resp = client.post(
        "/api/projects/from-set",
        json={
            "set_id": saved["id"],
            "mode": "fast_rescore",
            "max_clips": 2,
            "use_local_llm": False,
        },
    )
    assert load_resp.status_code == 200
    new_proj = storage.get_project(load_resp.json()["id"])
    assert new_proj is not None
    assert new_proj.status == "ready"
    assert len(new_proj.clips) >= 1
    # Symlinked source video should consume 0 duplicate source bytes in storage report
    assert Path(new_proj.source_path).is_symlink()

    # Delete new test project -> Stream Set must remain intact
    client.delete(f"/api/projects/{new_proj.id}")
    assert (sets_dir / Path(saved["path"]).name / "source.mp4").is_file()


def test_storage_inspect_and_cleanup_bloat(isolated_dirs):
    projects_dir, sets_dir = isolated_dirs

    # Orphaned folder with big dummy file
    orphan_dir = projects_dir / "orphan123"
    orphan_dir.mkdir(parents=True, exist_ok=True)
    (orphan_dir / "source.mp4").write_bytes(b"x" * 2048)

    # Valid project with temp audio_16k.wav
    valid_dir = projects_dir / "valid456"
    valid_dir.mkdir(parents=True, exist_ok=True)
    (valid_dir / "source.mp4").write_bytes(b"v" * 1024)
    (valid_dir / "audio_16k.wav").write_bytes(b"w" * 512)
    storage.save_project(
        Project(id="valid456", title="Valid Project", source_type="file", source_path=str(valid_dir / "source.mp4"))
    )

    # Saved stream set that must NEVER be deleted by cleanup
    set_folder = sets_dir / "kept_set"
    set_folder.mkdir(parents=True, exist_ok=True)
    (set_folder / "source.mp4").write_bytes(b"s" * 4096)
    (set_folder / "manifest.json").write_text('{"id":"kept","name":"Kept","source_filename":"source.mp4"}', encoding="utf-8")

    rep = storage.inspect_storage()
    assert rep.orphan_bytes == 2048
    assert rep.temp_wav_bytes == 512
    assert rep.stream_sets_bytes >= 4096

    res = storage.cleanup_storage(CleanupRequest(remove_orphans=True, remove_temp_wavs=True))
    assert res["freed_bytes"] == 2048 + 512
    assert not orphan_dir.exists()
    assert not (valid_dir / "audio_16k.wav").exists()
    assert (valid_dir / "source.mp4").is_file()
    assert (set_folder / "source.mp4").is_file()
