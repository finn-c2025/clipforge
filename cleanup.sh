#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${CLIPFORGE_VENV:-$HOME/.cache/clipforge-venv}"
MODE="${1:-dry-run}"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Python venv not found at $VENV_DIR. Run ./start.sh first."
  exit 1
fi

"$VENV_DIR/bin/python" - "$ROOT_DIR" "$MODE" <<'PY'
import sys
from pathlib import Path

root_dir = Path(sys.argv[1])
mode = sys.argv[2]
sys.path.insert(0, str(root_dir / "backend"))

from app.models import CleanupRequest
from app.storage import cleanup_storage, inspect_storage

def fmt(n: int) -> str:
    if n >= 1024**3:
        return f"{n / 1024**3:.2f} GB"
    if n >= 1024**2:
        return f"{n / 1024**2:.1f} MB"
    return f"{n / 1024:.0f} KB"

rep = inspect_storage()
print(f"Projects dir:    {rep.projects_dir}")
print(f"Stream Sets dir: {rep.stream_sets_dir} (preserved)")
print(f"  Active project data: {fmt(rep.total_project_bytes)}")
print(f"  Orphaned bloat:      {fmt(rep.orphan_bytes)}")
print(f"  Temp WAVs/cache:     {fmt(rep.temp_wav_bytes)}")
print(f"  Rendered clips:      {fmt(rep.rendered_clips_bytes)}")
print(f"  Saved Stream Sets:   {fmt(rep.stream_sets_bytes)}")
print("")
for p in rep.projects:
    tag = "ORPHAN" if p.orphaned else p.status
    print(f"  - [{tag}] {p.id}: {p.title} -> {fmt(p.total_bytes)} (source={fmt(p.source_bytes)}, temp={fmt(p.temp_bytes)})")

if mode == "--bloat":
    res = cleanup_storage(CleanupRequest(remove_orphans=True, remove_temp_wavs=True))
    print(f"\nCleaned bloat! Freed {fmt(res['freed_bytes'])} ({len(res['removed_items'])} item(s)).")
elif mode == "--all-projects":
    ids = [p.id for p in rep.projects]
    res = cleanup_storage(CleanupRequest(remove_orphans=True, remove_temp_wavs=True, delete_project_ids=ids))
    print(f"\nRemoved all project folders (Stream Sets & OAuth tokens kept safe)! Freed {fmt(res['freed_bytes'])}.")
else:
    print("\nDry run only. Run:")
    print("  ./cleanup.sh --bloat         # Remove orphaned folders + temp WAVs")
    print("  ./cleanup.sh --all-projects  # Wipe data/projects/* (keeps ~/Movies/ClipForgeSets + OAuth tokens)")
PY
