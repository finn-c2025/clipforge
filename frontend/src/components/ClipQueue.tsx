import React, { useEffect, useState } from 'react'
import { Film, Download, Send, Sparkles, Type } from 'lucide-react'
import { api } from '../api'
import { CaptionStyle, ClipCandidate, HealthInfo, Project } from '../types'

interface Props {
  project: Project
  health: HealthInfo | null
  onProjectUpdate: (p: Project) => void
}

export const ClipQueue: React.FC<Props> = ({ project, health, onProjectUpdate }) => {
  const [style, setStyle] = useState<CaptionStyle>(project.caption_style)
  const [savingStyle, setSavingStyle] = useState(false)
  const [renderVersion, setRenderVersion] = useState(Date.now())
  const [busyClipId, setBusyClipId] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    setStyle(project.caption_style)
    setRenderVersion(Date.now())
  }, [project])

  const saveStyle = async () => {
    setSavingStyle(true)
    try {
      const updated = await api.updateCaptionStyle(project.id, style)
      onProjectUpdate(updated)
      setNotice('Caption style saved.')
    } finally {
      setSavingStyle(false)
    }
  }

  const handleUpdateClip = async (clip: ClipCandidate, patch: { start?: number; end?: number; title?: string }) => {
    const updated = await api.updateClip(project.id, clip.id, patch)
    onProjectUpdate(updated)
  }

  const handleRenderClip = async (clipId: string) => {
    await api.renderClip(project.id, clipId)
    const fresh = await api.getProject(project.id)
    onProjectUpdate(fresh)
  }

  const handleRenderAll = async () => {
    await api.renderAll(project.id)
    const fresh = await api.getProject(project.id)
    onProjectUpdate(fresh)
  }

  const handleQuickYouTube = async (clip: ClipCandidate) => {
    setBusyClipId(clip.id)
    setNotice(null)
    try {
      const res = await api.publishYouTube(project.id, clip.id, {
        title: clip.title,
        tags: clip.hashtags,
        privacy_status: 'private',
      })
      const fresh = await api.getProject(project.id)
      onProjectUpdate(fresh)
      setNotice(`Uploaded to YouTube (Private): ${String(res.url || res.video_id)}`)
    } catch (err) {
      setNotice(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyClipId(null)
    }
  }

  const handleQuickTikTok = async (clip: ClipCandidate) => {
    setBusyClipId(clip.id)
    setNotice(null)
    try {
      const res = await api.publishTikTok(project.id, clip.id, {
        mode: 'inbox_draft',
        title: clip.title,
        privacy_level: 'SELF_ONLY',
      })
      const fresh = await api.getProject(project.id)
      onProjectUpdate(fresh)
      setNotice(`Sent to TikTok Inbox Drafts (${String(res.status)})`)
    } catch (err) {
      setNotice(err instanceof Error ? err.message : String(err))
    } finally {
      setBusyClipId(null)
    }
  }

  const fonts = health?.fonts?.length ? health.fonts : ['Arial Rounded Bold', 'Arial Black', 'Impact']

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h2 style={{ margin: 0, fontSize: '1.1rem', display: 'flex', alignItems: 'center', gap: 8 }}>
            <Type size={18} /> Caption Style & Render Queue
          </h2>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn-secondary" onClick={saveStyle} disabled={savingStyle}>
              {savingStyle ? 'Saving...' : 'Save Caption Style'}
            </button>
            <button type="button" className="btn" onClick={handleRenderAll} disabled={!project.clips.length}>
              <Film size={15} /> Render All ({project.clips.length})
            </button>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, paddingTop: 22 }}>
            <input
              type="checkbox"
              checked={style.enabled}
              onChange={(e) => setStyle({ ...style, enabled: e.target.checked })}
            />
            Burn Captions
          </label>
          <div>
            <label className="label">Font</label>
            <select
              className="select"
              value={style.font_name}
              onChange={(e) => setStyle({ ...style, font_name: e.target.value })}
            >
              {fonts.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Font Size ({style.font_size}px)</label>
            <input
              type="range"
              min={42}
              max={104}
              value={style.font_size}
              onChange={(e) => setStyle({ ...style, font_size: Number(e.target.value) })}
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label className="label">Words / Group ({style.words_per_group})</label>
            <input
              type="range"
              min={1}
              max={5}
              value={style.words_per_group}
              onChange={(e) => setStyle({ ...style, words_per_group: Number(e.target.value) })}
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label className="label">Highlight Color</label>
            <input
              className="input"
              type="color"
              style={{ height: 38, padding: 3 }}
              value={style.highlight_color}
              onChange={(e) => setStyle({ ...style, highlight_color: e.target.value })}
            />
          </div>
          <div>
            <label className="label">Vertical Position ({Math.round(style.y_position * 100)}%)</label>
            <input
              type="range"
              min={0.18}
              max={0.76}
              step={0.02}
              value={style.y_position}
              onChange={(e) => setStyle({ ...style, y_position: Number(e.target.value) })}
              style={{ width: '100%' }}
            />
          </div>
        </div>
        {notice && <div style={{ color: '#6ee7b7', fontSize: '0.88rem' }}>{notice}</div>}
      </div>

      {!project.clips.length ? (
        <div className="card" style={{ color: 'var(--muted)' }}>
          No clips detected yet. Run stream analysis in Step 1 first.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {project.clips.map((clip, index) => (
            <ClipCard
              key={clip.id}
              index={index}
              projectId={project.id}
              clip={clip}
              renderVersion={renderVersion}
              busy={busyClipId === clip.id}
              onUpdate={(patch) => handleUpdateClip(clip, patch)}
              onRender={() => handleRenderClip(clip.id)}
              onYouTube={() => handleQuickYouTube(clip)}
              onTikTok={() => handleQuickTikTok(clip)}
            />
          ))}
        </div>
      )}
    </div>
  )
}

interface ClipCardProps {
  index: number
  projectId: string
  clip: ClipCandidate
  renderVersion: number
  busy: boolean
  onUpdate: (patch: { start?: number; end?: number; title?: string }) => void
  onRender: () => void
  onYouTube: () => void
  onTikTok: () => void
}

const ClipCard: React.FC<ClipCardProps> = ({
  index,
  projectId,
  clip,
  renderVersion,
  busy,
  onUpdate,
  onRender,
  onYouTube,
  onTikTok,
}) => {
  const [title, setTitle] = useState(clip.title)
  const [start, setStart] = useState(clip.start)
  const [end, setEnd] = useState(clip.end)

  useEffect(() => {
    setTitle(clip.title)
    setStart(clip.start)
    setEnd(clip.end)
  }, [clip.id, clip.title, clip.start, clip.end])

  return (
    <div className="card" style={{ display: 'grid', gridTemplateColumns: '1fr 220px', gap: 20, alignItems: 'start' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span className="pill">#{index + 1}</span>
            <span className="pill ok">Score {Math.round(clip.scores.total * 100)}</span>
            <span className="pill">Audio {Math.round(clip.scores.audio * 100)}</span>
            <span className="pill">Speech {Math.round(clip.scores.transcript * 100)}</span>
            {clip.scores.chat_heatmap > 0 && (
              <span className="pill">Chat/Heatmap {Math.round(clip.scores.chat_heatmap * 100)}</span>
            )}
          </div>
          <span className={`pill ${clip.status === 'rendered' ? 'ok' : clip.status === 'failed' ? 'warn' : ''}`}>
            {clip.status.toUpperCase()}
          </span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '2fr 110px 110px', gap: 10 }}>
          <div>
            <label className="label">Clip Title</label>
            <input
              className="input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onBlur={() => {
                if (title !== clip.title) onUpdate({ title })
              }}
            />
          </div>
          <div>
            <label className="label">Start (s)</label>
            <input
              className="input"
              type="number"
              step="0.5"
              value={start}
              onChange={(e) => setStart(Number(e.target.value))}
              onBlur={() => {
                if (start !== clip.start) onUpdate({ start })
              }}
            />
          </div>
          <div>
            <label className="label">End (s)</label>
            <input
              className="input"
              type="number"
              step="0.5"
              value={end}
              onChange={(e) => setEnd(Number(e.target.value))}
              onBlur={() => {
                if (end !== clip.end) onUpdate({ end })
              }}
            />
          </div>
        </div>

        <div style={{ fontSize: '0.86rem', color: 'var(--muted)', background: 'var(--bg)', padding: 10, borderRadius: 8 }}>
          {clip.transcript_text || 'No speech detected in this segment.'}
        </div>

        {clip.error && (
          <div style={{ color: '#fca5a5', fontSize: '0.84rem', background: 'rgba(239,68,68,0.12)', padding: 8, borderRadius: 8 }}>
            {clip.error}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn" onClick={onRender} disabled={clip.status === 'rendering'}>
            <Sparkles size={14} /> {clip.status === 'rendering' ? 'Rendering...' : clip.status === 'rendered' ? 'Re-Render' : 'Render 9:16 Clip'}
          </button>

          {clip.status === 'rendered' && (
            <>
              <a
                className="btn btn-secondary"
                href={`/api/projects/${projectId}/clips/${clip.id}/video`}
                download={`${clip.id}.mp4`}
              >
                <Download size={14} /> MP4
              </a>
              {clip.srt_path && (
                <a
                  className="btn btn-secondary"
                  href={`/api/projects/${projectId}/clips/${clip.id}/srt`}
                  download={`${clip.id}.srt`}
                >
                  <Download size={14} /> SRT
                </a>
              )}
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={onYouTube}>
                <Send size={14} /> YouTube (Private)
              </button>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={onTikTok}>
                <Send size={14} /> TikTok Draft
              </button>
            </>
          )}
        </div>
      </div>

      <div style={{ width: 220, aspectRatio: '9 / 16', background: '#000', borderRadius: 14, overflow: 'hidden', border: '1px solid var(--border)', display: 'grid', placeItems: 'center' }}>
        {clip.status === 'rendered' ? (
          <video
            controls
            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
            src={`/api/projects/${projectId}/clips/${clip.id}/video?v=${renderVersion}`}
          />
        ) : (
          <div style={{ padding: 16, textAlign: 'center', fontSize: '0.82rem', color: 'var(--muted)' }}>
            {(clip.end - clip.start).toFixed(1)}s vertical preview renders here
          </div>
        )}
      </div>
    </div>
  )
}
