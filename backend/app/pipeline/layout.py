from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..models import NormalizedRect


def _clamp_rect(x: float, y: float, w: float, h: float) -> NormalizedRect:
    w = max(0.08, min(1.0, w))
    h = max(0.08, min(1.0, h))
    x = max(0.0, min(1.0 - w, x))
    y = max(0.0, min(1.0 - h, y))
    return NormalizedRect(x=round(x, 4), y=round(y, 4), w=round(w, 4), h=round(h, 4))


def detect_facecam_rect(
    video_path: Path,
    duration: float,
    width: int,
    height: int,
    samples: int = 8,
) -> Optional[NormalizedRect]:
    """Sample frames with OpenCV Haar cascades to estimate a consistent facecam box."""
    try:
        import cv2
    except Exception:
        return None

    if not video_path.is_file() or width <= 0 or height <= 0:
        return None
    if not hasattr(cv2, "CascadeClassifier") or not hasattr(cv2, "data"):
        return None

    try:
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        cascade = cv2.CascadeClassifier(cascade_path)
        if cascade.empty():
            return None

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None

        detections: list[tuple[float, float, float, float]] = []
        try:
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
            sample_count = max(1, min(samples, total_frames if total_frames > 0 else samples))
            for i in range(sample_count):
                if total_frames > 0:
                    frame_idx = int((i + 0.5) / sample_count * total_frames)
                    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
                else:
                    ts_ms = ((i + 0.5) / sample_count) * max(1.0, duration) * 1000.0
                    cap.set(cv2.CAP_PROP_POS_MSEC, ts_ms)

                ok, frame = cap.read()
                if not ok or frame is None:
                    continue

                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = cascade.detectMultiScale(
                    gray,
                    scaleFactor=1.15,
                    minNeighbors=5,
                    minSize=(max(30, width // 40), max(30, height // 30)),
                )
                for fx, fy, fw, fh in faces:
                    cx = (fx + fw / 2.0) / width
                    cy = (fy + fh / 2.0) / height
                    detections.append((cx, cy, fw / width, fh / height))
        finally:
            cap.release()
    except Exception:
        return None

    if not detections:
        return None

    # Cluster nearby detections (within 12% of screen width/height)
    clusters: list[list[tuple[float, float, float, float]]] = []
    for det in detections:
        placed = False
        for cluster in clusters:
            ref = cluster[0]
            if abs(det[0] - ref[0]) < 0.12 and abs(det[1] - ref[1]) < 0.12:
                cluster.append(det)
                placed = True
                break
        if not placed:
            clusters.append([det])

    # Prefer outer-region webcam clusters if multiple clusters exist, else largest cluster
    def _cluster_score(c: list[tuple[float, float, float, float]]) -> tuple[int, int]:
        avg_cx = sum(d[0] for d in c) / len(c)
        avg_cy = sum(d[1] for d in c) / len(c)
        in_corner_edge = int(avg_cx < 0.35 or avg_cx > 0.65 or avg_cy < 0.30 or avg_cy > 0.65)
        return (len(c), in_corner_edge)

    best = max(clusters, key=_cluster_score)
    avg_cx = sum(d[0] for d in best) / len(best)
    avg_cy = sum(d[1] for d in best) / len(best)
    avg_fw = sum(d[2] for d in best) / len(best)
    avg_fh = sum(d[3] for d in best) / len(best)

    # Expand face box to approximate typical 16:9 / 4:3 webcam overlay frame
    box_w = max(0.18, min(0.42, avg_fw * 2.8))
    box_h = max(0.18, min(0.45, avg_fh * 2.4))
    return _clamp_rect(avg_cx - box_w / 2.0, avg_cy - box_h * 0.42, box_w, box_h)
