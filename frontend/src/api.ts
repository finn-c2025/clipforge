import {
  CaptionStyle,
  CleanupResponse,
  HealthInfo,
  LayoutConfig,
  Project,
  ScheduledJob,
  StorageReport,
  StreamSetSummary,
  StreamerProfile,
  TikTokStatus,
  YouTubeStatus,
} from './types'

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      detail = data.detail || JSON.stringify(data)
    } catch {
      // ignore
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<HealthInfo>('/api/health'),
  listProjects: () => request<Project[]>('/api/projects'),
  getProject: (id: string) => request<Project>(`/api/projects/${id}`),
  deleteProject: (id: string) => request<{ deleted: boolean }>(`/api/projects/${id}`, { method: 'DELETE' }),

  createFromUrl: (payload: {
    url: string
    title?: string
    max_clips: number
    whisper_model: string
    section_start?: string
    section_end?: string
    max_height: number
    use_local_llm: boolean
    llm_model: string
  }) =>
    request<Project>('/api/projects/from-url', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  createFromFile: (formData: FormData) =>
    request<Project>('/api/projects/from-file', {
      method: 'POST',
      body: formData,
    }),

  reanalyzeProject: (
    projectId: string,
    opts?: { max_clips?: number; whisper_model?: string; use_local_llm?: boolean; llm_model?: string }
  ) =>
    request<Project>(`/api/projects/${projectId}/reanalyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(opts || {}),
    }),

  updateLayout: (projectId: string, layout: LayoutConfig) =>
    request<Project>(`/api/projects/${projectId}/layout`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(layout),
    }),

  detectFacecam: (projectId: string) =>
    request<Project>(`/api/projects/${projectId}/detect-facecam`, { method: 'POST' }),

  updateCaptionStyle: (projectId: string, style: CaptionStyle) =>
    request<Project>(`/api/projects/${projectId}/caption-style`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(style),
    }),

  updateClip: (
    projectId: string,
    clipId: string,
    patch: { start?: number; end?: number; title?: string; hashtags?: string[] }
  ) =>
    request<Project>(`/api/projects/${projectId}/clips/${clipId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  renderClip: (projectId: string, clipId: string) =>
    request<{ queued: boolean }>(`/api/projects/${projectId}/clips/${clipId}/render`, { method: 'POST' }),

  renderAll: (projectId: string) =>
    request<{ queued: boolean }>(`/api/projects/${projectId}/render-all`, { method: 'POST' }),

  listProfiles: () => request<StreamerProfile[]>('/api/profiles'),
  createProfile: (name: string, layout: LayoutConfig) =>
    request<StreamerProfile>('/api/profiles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, layout }),
    }),
  deleteProfile: (id: string) => request<{ deleted: boolean }>(`/api/profiles/${id}`, { method: 'DELETE' }),

  youtubeStatus: () => request<YouTubeStatus>('/api/auth/youtube/status'),
  youtubeUploadSecrets: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<YouTubeStatus>('/api/auth/youtube/secrets', { method: 'POST', body: fd })
  },
  youtubeStartAuth: () => request<{ auth_url: string }>('/api/auth/youtube/start'),
  youtubeDisconnect: () => request<YouTubeStatus>('/api/auth/youtube/disconnect', { method: 'POST' }),
  publishYouTube: (
    projectId: string,
    clipId: string,
    payload: { title?: string; description?: string; tags?: string[]; privacy_status: string }
  ) =>
    request<Record<string, unknown>>(`/api/projects/${projectId}/clips/${clipId}/publish/youtube`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  tiktokStatus: () => request<TikTokStatus>('/api/auth/tiktok/status'),
  tiktokSaveConfig: (client_key: string, client_secret: string) =>
    request<TikTokStatus>('/api/auth/tiktok/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ client_key, client_secret }),
    }),
  tiktokStartAuth: () => request<{ auth_url: string }>('/api/auth/tiktok/start'),
  tiktokDisconnect: () => request<TikTokStatus>('/api/auth/tiktok/disconnect', { method: 'POST' }),
  publishTikTok: (
    projectId: string,
    clipId: string,
    payload: { mode: string; title?: string; privacy_level: string }
  ) =>
    request<Record<string, unknown>>(`/api/projects/${projectId}/clips/${clipId}/publish/tiktok`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listStreamSets: () => request<StreamSetSummary[]>('/api/stream-sets'),
  saveStreamSet: (projectId: string, payload?: { name?: string; include_wav?: boolean }) =>
    request<StreamSetSummary>(`/api/projects/${projectId}/save-set`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload || {}),
    }),
  createFromStreamSet: (payload: {
    set_id: string
    title?: string
    mode: 'fast_rescore' | 'full_reanalyze'
    max_clips: number
    whisper_model: string
    use_local_llm: boolean
    llm_model: string
  }) =>
    request<Project>('/api/projects/from-set', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteStreamSet: (setId: string) =>
    request<{ deleted: boolean }>(`/api/stream-sets/${setId}`, { method: 'DELETE' }),

  getStorage: () => request<StorageReport>('/api/storage'),
  cleanupStorage: (payload: {
    remove_orphans?: boolean
    remove_temp_wavs?: boolean
    remove_errored_projects?: boolean
    remove_rendered_clips?: boolean
    delete_project_ids?: string[]
  }) =>
    request<CleanupResponse>('/api/storage/cleanup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listSchedule: () => request<ScheduledJob[]>('/api/schedule'),
  scheduleBatch: (payload: {
    project_id: string
    clip_ids: string[]
    platforms: ('youtube' | 'tiktok')[]
    start_at?: string
    interval_hours: number
    privacy_status: 'private' | 'unlisted' | 'public'
    use_native_youtube_schedule: boolean
    tiktok_mode: 'inbox_draft' | 'direct_post'
  }) =>
    request<ScheduledJob[]>('/api/schedule/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  runScheduleJobNow: (jobId: string) =>
    request<ScheduledJob>(`/api/schedule/run-now/${jobId}`, { method: 'POST' }),
  deleteScheduleJob: (jobId: string) =>
    request<{ deleted: boolean }>(`/api/schedule/${jobId}`, { method: 'DELETE' }),
}
