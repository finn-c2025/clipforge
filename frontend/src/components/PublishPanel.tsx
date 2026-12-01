import React, { useEffect, useState } from 'react'
import { CalendarClock, ExternalLink, LogOut, Play, Send, Trash2, Youtube } from 'lucide-react'
import { api } from '../api'
import { Project, ScheduledJob, TikTokStatus, YouTubeStatus } from '../types'

interface Props {
  project: Project | null
  onProjectUpdate: (p: Project) => void
}

export const PublishPanel: React.FC<Props> = ({ project, onProjectUpdate }) => {
  const [ytStatus, setYtStatus] = useState<YouTubeStatus | null>(null)
  const [ttStatus, setTtStatus] = useState<TikTokStatus | null>(null)
  const [ttKey, setTtKey] = useState('')
  const [ttSecret, setTtSecret] = useState('')
  const [privacy, setPrivacy] = useState<'private' | 'unlisted' | 'public'>('private')
  const [ttMode, setTtMode] = useState<'inbox_draft' | 'direct_post'>('inbox_draft')
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [scheduleJobs, setScheduleJobs] = useState<ScheduledJob[]>([])
  const [selectedClipIds, setSelectedClipIds] = useState<string[]>([])
  const [schedYouTube, setSchedYouTube] = useState(true)
  const [schedTikTok, setSchedTikTok] = useState(false)
  const [intervalHours, setIntervalHours] = useState(8)
  const [useNativePublishAt, setUseNativePublishAt] = useState(true)
  const [startLocal, setStartLocal] = useState('')

  const refreshAccounts = () => {
    api.youtubeStatus().then(setYtStatus).catch(() => {})
    api.tiktokStatus().then(setTtStatus).catch(() => {})
    api.listSchedule().then(setScheduleJobs).catch(() => {})
  }

  useEffect(() => {
    refreshAccounts()
    const onMsg = (e: MessageEvent) => {
      if (e.data === 'oauth-complete') refreshAccounts()
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [])

  const openOAuthPopup = (url: string) => {
    window.open(url, '_blank', 'width=560,height=700')
  }

  const handleSecretsFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    setStatusMsg(null)
    try {
      const st = await api.youtubeUploadSecrets(f)
      setYtStatus(st)
      setStatusMsg('Saved Google client_secrets.json.')
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err))
    }
  }

  const handleConnectYouTube = async () => {
    try {
      const { auth_url } = await api.youtubeStartAuth()
      openOAuthPopup(auth_url)
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err))
    }
  }

  const handleSaveTikTokConfig = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const st = await api.tiktokSaveConfig(ttKey, ttSecret)
      setTtStatus(st)
      setStatusMsg('Saved TikTok client credentials.')
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err))
    }
  }

  const handleConnectTikTok = async () => {
    try {
      const { auth_url } = await api.tiktokStartAuth()
      openOAuthPopup(auth_url)
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : String(err))
    }
  }

  const renderedClips = (project?.clips || []).filter((c) => c.status === 'rendered')

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="grid-2">
        {/* YouTube Card */}
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h2 style={{ margin: 0, fontSize: '1.1rem', display: 'flex', alignItems: 'center', gap: 8 }}>
              <Youtube size={19} color="#ef4444" /> YouTube Shorts (Free API v3)
            </h2>
            <span className={`pill ${ytStatus?.connected ? 'ok' : 'warn'}`}>
              {ytStatus?.connected ? `Connected${ytStatus.channel_title ? `: ${ytStatus.channel_title}` : ''}` : 'Not Connected'}
            </span>
          </div>

          <div style={{ fontSize: '0.86rem', color: 'var(--muted)', lineHeight: 1.5 }}>
            Free quota: <strong>10,000 units/day</strong> (~<strong>{ytStatus?.remaining_uploads ?? 6} Shorts</strong> remaining today).
            Unaudited Google Cloud apps default uploads to <strong>Private</strong> until your free API audit is approved.
          </div>

          <div>
            <label className="label">1. Upload Google Cloud OAuth <code>client_secrets.json</code></label>
            <input className="input" type="file" accept=".json,application/json" onChange={handleSecretsFile} />
          </div>

          <div style={{ fontSize: '0.8rem', color: 'var(--muted)' }}>
            Redirect URI: <code>{ytStatus?.redirect_uri || 'http://localhost:8000/api/auth/youtube/callback'}</code>
          </div>

          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <button type="button" className="btn" disabled={!ytStatus?.configured} onClick={handleConnectYouTube}>
              <ExternalLink size={14} /> {ytStatus?.connected ? 'Reconnect YouTube' : 'Connect YouTube'}
            </button>
            {ytStatus?.connected && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => api.youtubeDisconnect().then(setYtStatus)}
              >
                <LogOut size={14} /> Disconnect
              </button>
            )}
            <select
              className="select"
              style={{ width: 140 }}
              value={privacy}
              onChange={(e) => setPrivacy(e.target.value as 'private' | 'unlisted' | 'public')}
            >
              <option value="private">Private (Safe)</option>
              <option value="unlisted">Unlisted</option>
              <option value="public">Public (Audited)</option>
            </select>
          </div>
        </div>

        {/* TikTok Card */}
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h2 style={{ margin: 0, fontSize: '1.1rem' }}>TikTok Content Posting API (Free)</h2>
            <span className={`pill ${ttStatus?.connected ? 'ok' : 'warn'}`}>
              {ttStatus?.connected ? `Connected${ttStatus.display_name ? `: ${ttStatus.display_name}` : ''}` : 'Not Connected'}
            </span>
          </div>

          <div style={{ fontSize: '0.86rem', color: 'var(--muted)', lineHeight: 1.5 }}>
            <strong>Inbox Draft</strong> works without full public audit and drops clips straight into your TikTok app inbox so you can add sounds/post in 1 tap.
          </div>

          <form onSubmit={handleSaveTikTokConfig} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr auto', gap: 8 }}>
            <input
              className="input"
              placeholder="TikTok Client Key"
              value={ttKey}
              onChange={(e) => setTtKey(e.target.value)}
            />
            <input
              className="input"
              type="password"
              placeholder="TikTok Client Secret"
              value={ttSecret}
              onChange={(e) => setTtSecret(e.target.value)}
            />
            <button type="submit" className="btn btn-secondary">
              Save
            </button>
          </form>

          <div style={{ fontSize: '0.8rem', color: 'var(--muted)' }}>
            Redirect URI: <code>{ttStatus?.redirect_uri || 'http://localhost:8000/api/auth/tiktok/callback'}</code>
          </div>

          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <button type="button" className="btn" disabled={!ttStatus?.configured} onClick={handleConnectTikTok}>
              <ExternalLink size={14} /> {ttStatus?.connected ? 'Reconnect TikTok' : 'Connect TikTok'}
            </button>
            {ttStatus?.connected && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => api.tiktokDisconnect().then(setTtStatus)}
              >
                <LogOut size={14} /> Disconnect
              </button>
            )}
            <select
              className="select"
              style={{ width: 170 }}
              value={ttMode}
              onChange={(e) => setTtMode(e.target.value as 'inbox_draft' | 'direct_post')}
            >
              <option value="inbox_draft">Send to Inbox Drafts</option>
              <option value="direct_post">Direct Post (Audited)</option>
            </select>
          </div>
        </div>
      </div>

      {statusMsg && (
        <div className="card" style={{ padding: 12, color: '#6ee7b7', fontSize: '0.9rem' }}>
          {statusMsg}
        </div>
      )}

      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h3 style={{ margin: 0, fontSize: '1.05rem', display: 'flex', alignItems: 'center', gap: 8 }}>
            <CalendarClock size={17} /> Drip Schedule &amp; Auto-Publish Queue
          </h3>
          {renderedClips.length > 0 && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                setSelectedClipIds(
                  selectedClipIds.length === renderedClips.length ? [] : renderedClips.map((c) => c.id)
                )
              }
            >
              {selectedClipIds.length === renderedClips.length ? 'Unselect All' : 'Select All Rendered'}
            </button>
          )}
        </div>

        {renderedClips.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: 12, borderRadius: 10, background: 'var(--bg)', border: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              {renderedClips.map((c) => (
                <label key={c.id} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.86rem' }}>
                  <input
                    type="checkbox"
                    checked={selectedClipIds.includes(c.id)}
                    onChange={(e) =>
                      setSelectedClipIds((prev) =>
                        e.target.checked ? [...prev, c.id] : prev.filter((id) => id !== c.id)
                      )
                    }
                  />
                  <span>{c.title}</span>
                </label>
              ))}
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 10, alignItems: 'end' }}>
              <div>
                <label className="label">Start Time (optional, local)</label>
                <input
                  className="input"
                  type="datetime-local"
                  value={startLocal}
                  onChange={(e) => setStartLocal(e.target.value)}
                />
              </div>
              <div>
                <label className="label">Post Every (Hours)</label>
                <select
                  className="select"
                  value={intervalHours}
                  onChange={(e) => setIntervalHours(Number(e.target.value))}
                >
                  <option value={4}>Every 4 hours</option>
                  <option value={8}>Every 8 hours (3/day)</option>
                  <option value={12}>Every 12 hours (2/day)</option>
                  <option value={24}>Every 24 hours (1/day)</option>
                </select>
              </div>
              <div style={{ display: 'flex', gap: 12, paddingBottom: 8 }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: '0.86rem' }}>
                  <input type="checkbox" checked={schedYouTube} onChange={(e) => setSchedYouTube(e.target.checked)} />
                  YouTube
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: '0.86rem' }}>
                  <input type="checkbox" checked={schedTikTok} onChange={(e) => setSchedTikTok(e.target.checked)} />
                  TikTok
                </label>
              </div>
              <button
                type="button"
                className="btn"
                disabled={!selectedClipIds.length || (!schedYouTube && !schedTikTok)}
                onClick={async () => {
                  if (!project) return
                  const platforms: ('youtube' | 'tiktok')[] = []
                  if (schedYouTube) platforms.push('youtube')
                  if (schedTikTok) platforms.push('tiktok')
                  try {
                    const startIso = startLocal ? new Date(startLocal).toISOString() : undefined
                    const jobs = await api.scheduleBatch({
                      project_id: project.id,
                      clip_ids: selectedClipIds,
                      platforms,
                      start_at: startIso,
                      interval_hours: intervalHours,
                      privacy_status: privacy,
                      use_native_youtube_schedule: useNativePublishAt,
                      tiktok_mode: ttMode,
                    })
                    setScheduleJobs(jobs)
                    setSelectedClipIds([])
                    setStatusMsg(`Scheduled ${selectedClipIds.length} clip(s) across ${platforms.join(' & ')}.`)
                  } catch (err) {
                    setStatusMsg(err instanceof Error ? err.message : String(err))
                  }
                }}
              >
                <CalendarClock size={14} /> Schedule ({selectedClipIds.length})
              </button>
            </div>

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.82rem', color: 'var(--muted)' }}>
              <input
                type="checkbox"
                checked={useNativePublishAt}
                onChange={(e) => setUseNativePublishAt(e.target.checked)}
              />
              <span>
                Use native YouTube <code>publishAt</code> (uploads up to 6/day immediately to YouTube so they go live even if your Mac is off; extra clips roll over to tomorrow)
              </span>
            </label>
          </div>
        )}

        {scheduleJobs.length === 0 ? (
          <div style={{ color: 'var(--muted)', fontSize: '0.88rem' }}>No scheduled posts in queue.</div>
        ) : (
          scheduleJobs.map((job) => (
            <div
              key={job.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 10,
                padding: 10,
                borderRadius: 10,
                background: 'var(--bg)',
                border: '1px solid var(--border)',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <strong>{job.title}</strong>
                  <span className="pill">{job.platform.toUpperCase()}</span>
                  <span className={`pill ${job.status === 'completed' ? 'ok' : job.status === 'failed' ? 'warn' : ''}`}>
                    {job.status.toUpperCase()}
                  </span>
                </div>
                <div style={{ fontSize: '0.8rem', color: 'var(--muted)', marginTop: 2 }}>
                  Scheduled: {new Date(job.scheduled_at).toLocaleString()}
                  {job.error ? ` • Error: ${job.error}` : ''}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                {job.status === 'pending' && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={async () => {
                      await api.runScheduleJobNow(job.id)
                      setScheduleJobs(await api.listSchedule())
                    }}
                  >
                    <Play size={13} /> Run Now
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={async () => {
                    await api.deleteScheduleJob(job.id)
                    setScheduleJobs((prev) => prev.filter((x) => x.id !== job.id))
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <h3 style={{ margin: 0, fontSize: '1.05rem' }}>
          Ready to Publish ({renderedClips.length} Rendered Clip{renderedClips.length === 1 ? '' : 's'})
        </h3>
        {!renderedClips.length ? (
          <p style={{ margin: 0, color: 'var(--muted)' }}>
            Render at least one vertical clip in Step 3 before publishing.
          </p>
        ) : (
          renderedClips.map((clip) => (
            <div
              key={clip.id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 12,
                padding: 12,
                borderRadius: 10,
                background: 'var(--bg)',
                border: '1px solid var(--border)',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <strong>{clip.title}</strong>
                <div style={{ fontSize: '0.82rem', color: 'var(--muted)' }}>
                  {(clip.end - clip.start).toFixed(1)}s • {clip.hashtags.join(' ')}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={!ytStatus?.connected || busyId === `${clip.id}-yt`}
                  onClick={async () => {
                    if (!project) return
                    setBusyId(`${clip.id}-yt`)
                    try {
                      const res = await api.publishYouTube(project.id, clip.id, {
                        title: clip.title,
                        tags: clip.hashtags,
                        privacy_status: privacy,
                      })
                      onProjectUpdate(await api.getProject(project.id))
                      setStatusMsg(`Published to YouTube: ${String(res.url || res.video_id)}`)
                    } catch (err) {
                      setStatusMsg(err instanceof Error ? err.message : String(err))
                    } finally {
                      setBusyId(null)
                    }
                  }}
                >
                  <Send size={14} /> Post to YouTube
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={!ttStatus?.connected || busyId === `${clip.id}-tt`}
                  onClick={async () => {
                    if (!project) return
                    setBusyId(`${clip.id}-tt`)
                    try {
                      const res = await api.publishTikTok(project.id, clip.id, {
                        mode: ttMode,
                        title: `${clip.title} ${clip.hashtags.join(' ')}`,
                        privacy_level: 'SELF_ONLY',
                      })
                      onProjectUpdate(await api.getProject(project.id))
                      setStatusMsg(`TikTok upload status: ${String(res.status)}`)
                    } catch (err) {
                      setStatusMsg(err instanceof Error ? err.message : String(err))
                    } finally {
                      setBusyId(null)
                    }
                  }}
                >
                  <Send size={14} /> Send to TikTok
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
