from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class NormalizedRect(BaseModel):
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)


class LayoutConfig(BaseModel):
    mode: Literal["split_screen", "pip", "blurred_bg"] = "split_screen"
    facecam_rect: NormalizedRect = Field(
        default_factory=lambda: NormalizedRect(x=0.02, y=0.68, w=0.24, h=0.28)
    )
    gameplay_rect: NormalizedRect = Field(
        default_factory=lambda: NormalizedRect(x=0.18, y=0.0, w=0.64, h=1.0)
    )
    facecam_ratio: float = Field(default=0.34, ge=0.20, le=0.50)


class StreamerProfile(BaseModel):
    id: str
    name: str
    layout: LayoutConfig
    created_at: str = Field(default_factory=utc_now_iso)


class CaptionStyle(BaseModel):
    enabled: bool = True
    font_name: str = "Arial Rounded Bold"
    font_size: int = Field(default=72, ge=28, le=130)
    words_per_group: int = Field(default=3, ge=1, le=6)
    text_color: str = "#FFFFFF"
    highlight_color: str = "#FFE600"
    stroke_color: str = "#000000"
    stroke_width: int = Field(default=8, ge=0, le=20)
    uppercase: bool = True
    y_position: float = Field(default=0.32, ge=0.05, le=0.82)


class WordTimestamp(BaseModel):
    word: str
    start: float
    end: float


class ScoreBreakdown(BaseModel):
    audio: float = 0.0
    transcript: float = 0.0
    chat_heatmap: float = 0.0
    llm: Optional[float] = None
    total: float = 0.0


class ClipCandidate(BaseModel):
    id: str
    start: float
    end: float
    title: str
    hashtags: list[str] = Field(default_factory=list)
    transcript_text: str = ""
    words: list[WordTimestamp] = Field(default_factory=list)
    scores: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    status: Literal["detected", "rendering", "rendered", "failed"] = "detected"
    rendered_path: Optional[str] = None
    srt_path: Optional[str] = None
    error: Optional[str] = None
    publish_results: dict[str, dict[str, Any]] = Field(default_factory=dict)


class Project(BaseModel):
    id: str
    title: str
    source_type: Literal["url", "file"]
    source_url: Optional[str] = None
    source_path: Optional[str] = None
    sample_frame_path: Optional[str] = None
    duration: float = 0.0
    width: int = 1920
    height: int = 1080
    fps: float = 30.0
    status: Literal["created", "downloading", "analyzing", "ready", "error"] = "created"
    progress: float = 0.0
    stage_message: str = "Initializing..."
    error: Optional[str] = None
    layout: LayoutConfig = Field(default_factory=LayoutConfig)
    caption_style: CaptionStyle = Field(default_factory=CaptionStyle)
    heatmap: list[dict[str, Any]] = Field(default_factory=list)
    chat_timestamps: list[float] = Field(default_factory=list)
    clips: list[ClipCandidate] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


class UrlProjectRequest(BaseModel):
    url: str
    title: Optional[str] = None
    max_clips: int = Field(default=8, ge=1, le=20)
    whisper_model: Literal["tiny", "base", "small", "medium"] = "base"
    section_start: Optional[str] = None
    section_end: Optional[str] = None
    max_height: int = Field(default=1080, ge=360, le=2160)
    use_local_llm: bool = True
    llm_model: str = "mlx-community/gemma-3-1b-it-4bit"


class ReanalyzeRequest(BaseModel):
    max_clips: int = Field(default=8, ge=1, le=20)
    whisper_model: Literal["tiny", "base", "small", "medium"] = "base"
    use_local_llm: bool = True
    llm_model: str = "mlx-community/gemma-3-1b-it-4bit"


class ClipUpdateRequest(BaseModel):
    start: Optional[float] = None
    end: Optional[float] = None
    title: Optional[str] = None
    hashtags: Optional[list[str]] = None
    words: Optional[list[WordTimestamp]] = None


class ProfileCreateRequest(BaseModel):
    name: str
    layout: LayoutConfig


class YouTubePublishRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[list[str]] = None
    privacy_status: Literal["private", "unlisted", "public"] = "private"


class TikTokPublishRequest(BaseModel):
    mode: Literal["inbox_draft", "direct_post"] = "inbox_draft"
    title: Optional[str] = None
    privacy_level: Literal[
        "SELF_ONLY",
        "MUTUAL_FOLLOW_FRIENDS",
        "FOLLOWER_OF_CREATOR",
        "PUBLIC_TO_EVERYONE",
    ] = "SELF_ONLY"


class TikTokConfigRequest(BaseModel):
    client_key: str
    client_secret: str


class StreamSetSummary(BaseModel):
    id: str
    name: str
    path: str
    source_url: Optional[str] = None
    duration: float = 0.0
    width: int = 1920
    height: int = 1080
    fps: float = 30.0
    size_bytes: int = 0
    has_cached_analysis: bool = False
    has_heatmap: bool = False
    created_at: str = Field(default_factory=utc_now_iso)


class SaveStreamSetRequest(BaseModel):
    name: Optional[str] = None
    include_wav: bool = False


class LoadStreamSetRequest(BaseModel):
    set_id: str
    title: Optional[str] = None
    mode: Literal["fast_rescore", "full_reanalyze"] = "fast_rescore"
    max_clips: int = Field(default=8, ge=1, le=20)
    whisper_model: Literal["tiny", "base", "small", "medium"] = "base"
    use_local_llm: bool = True
    llm_model: str = "mlx-community/gemma-3-1b-it-4bit"


class StorageProjectItem(BaseModel):
    id: str
    title: str
    status: str
    orphaned: bool
    total_bytes: int
    source_bytes: int
    temp_bytes: int
    clips_bytes: int
    path: str


class StorageReport(BaseModel):
    projects_dir: str
    stream_sets_dir: str
    total_project_bytes: int
    orphan_bytes: int
    temp_wav_bytes: int
    rendered_clips_bytes: int
    stream_sets_bytes: int
    projects: list[StorageProjectItem]


class CleanupRequest(BaseModel):
    remove_orphans: bool = True
    remove_temp_wavs: bool = True
    remove_errored_projects: bool = False
    remove_rendered_clips: bool = False
    delete_project_ids: list[str] = Field(default_factory=list)


class ScheduledJob(BaseModel):
    id: str
    project_id: str
    clip_id: str
    clip_title: str
    platform: Literal["youtube", "tiktok"]
    scheduled_at: str
    title: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    privacy_status: str = "private"
    tiktok_mode: str = "inbox_draft"
    use_native_publish_at: bool = True
    status: Literal["pending", "running", "completed", "failed", "cancelled"] = "pending"
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)


class ScheduleBatchRequest(BaseModel):
    project_id: str
    clip_ids: list[str]
    platforms: list[Literal["youtube", "tiktok"]] = Field(default_factory=lambda: ["youtube"])
    start_at: Optional[str] = None
    interval_hours: float = Field(default=8.0, ge=0.25, le=168.0)
    privacy_status: Literal["private", "unlisted", "public"] = "private"
    use_native_youtube_schedule: bool = True
    tiktok_mode: Literal["inbox_draft", "direct_post"] = "inbox_draft"
