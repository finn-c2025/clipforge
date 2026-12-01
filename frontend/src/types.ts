export interface NormalizedRect {
  x: number
  y: number
  w: number
  h: number
}

export type LayoutMode = 'split_screen' | 'pip' | 'blurred_bg'

export interface LayoutConfig {
  mode: LayoutMode
  facecam_rect: NormalizedRect
  gameplay_rect: NormalizedRect
  facecam_ratio: number
}

export interface StreamerProfile {
  id: string
  name: string
  layout: LayoutConfig
  created_at: string
}

export interface CaptionStyle {
  enabled: boolean
  font_name: string
  font_size: number
  words_per_group: number
  text_color: string
  highlight_color: string
  stroke_color: string
  stroke_width: number
  uppercase: boolean
  y_position: number
}

export interface WordTimestamp {
  word: string
  start: number
  end: number
}

export interface ScoreBreakdown {
  audio: number
  transcript: number
  chat_heatmap: number
  llm: number | null
  total: number
}

export interface ClipCandidate {
  id: string
  start: number
  end: number
  title: string
  hashtags: string[]
  transcript_text: string
  words: WordTimestamp[]
  scores: ScoreBreakdown
  status: 'detected' | 'rendering' | 'rendered' | 'failed'
  rendered_path: string | null
  srt_path: string | null
  error: string | null
  publish_results: Record<string, Record<string, unknown>>
}

export interface Project {
  id: string
  title: string
  source_type: 'url' | 'file'
  source_url: string | null
  source_path: string | null
  sample_frame_path: string | null
  duration: number
  width: number
  height: number
  fps: number
  status: 'created' | 'downloading' | 'analyzing' | 'ready' | 'error'
  progress: number
  stage_message: string
  error: string | null
  layout: LayoutConfig
  caption_style: CaptionStyle
  clips: ClipCandidate[]
  created_at: string
}

export interface HealthInfo {
  status: string
  ffmpeg: boolean
  ffmpeg_version: string
  videotoolbox: boolean
  local_llm: boolean
  local_llm_engine: string
  local_llm_models: string[]
  default_llm_model: string
  fonts: string[]
}

export interface YouTubeStatus {
  configured: boolean
  connected: boolean
  channel_title: string | null
  daily_quota_used: number
  daily_quota_limit: number
  remaining_uploads: number
  redirect_uri: string
}

export interface TikTokStatus {
  configured: boolean
  connected: boolean
  display_name: string | null
  redirect_uri: string
}

export interface StreamSetSummary {
  id: string
  name: string
  path: string
  source_url: string | null
  duration: number
  width: number
  height: number
  fps: number
  size_bytes: number
  has_cached_analysis: boolean
  has_heatmap: boolean
  created_at: string
}

export interface StorageProjectItem {
  id: string
  title: string
  status: string
  orphaned: boolean
  total_bytes: number
  source_bytes: number
  temp_bytes: number
  clips_bytes: number
  path: string
}

export interface StorageReport {
  projects_dir: string
  stream_sets_dir: string
  total_project_bytes: number
  orphan_bytes: number
  temp_wav_bytes: number
  rendered_clips_bytes: number
  stream_sets_bytes: number
  projects: StorageProjectItem[]
}

export interface CleanupResponse {
  freed_bytes: number
  removed_items: string[]
  report: StorageReport
}

export interface ScheduledJob {
  id: string
  project_id: string
  clip_id: string
  clip_title: string
  platform: 'youtube' | 'tiktok'
  scheduled_at: string
  title: string
  description: string
  tags: string[]
  privacy_status: string
  tiktok_mode: string
  use_native_publish_at: boolean
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled'
  result: Record<string, unknown> | null
  error: string | null
  created_at: string
}
