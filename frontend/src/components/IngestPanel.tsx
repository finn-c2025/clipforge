import React, { useEffect, useState } from 'react'
import { Link2, Upload, Sparkles, Clock, HardDrive, BookmarkPlus } from 'lucide-react'
import { api } from '../api'
import { HealthInfo, Project, StreamSetSummary } from '../types'

function fmtBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(0)} MB`
  return `${Math.round(bytes / 1024)} KB`
}

interface Props {
  health: HealthInfo | null
  activeProject: Project | null
  onCreated: (project: Project) => void
}

export const IngestPanel: React.FC<Props> = ({ health, activeProject, onCreated }) => {
  const [sourceMode, setSourceMode] = useState<'url' | 'file' | 'set'>('url')
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [sectionStart, setSectionStart] = useState('')
  const [sectionEnd, setSectionEnd] = useState('')
  const [maxClips, setMaxClips] = useState(8)
  const [whisperModel, setWhisperModel] = useState<'tiny' | 'base' | 'small'>('base')
  const [maxHeight, setMaxHeight] = useState(1080)
  const [useLocalLlm, setUseLocalLlm] = useState(true)
  const [llmModel, setLlmModel] = useState('mlx-community/gemma-3-1b-it-4bit')
  const [file, setFile] = useState<File | null>(null)
  const [streamSets, setStreamSets] = useState<StreamSetSummary[]>([])
  const [selectedSetId, setSelectedSetId] = useState('')
  const [setMode, setSetMode] = useState<'fast_rescore' | 'full_reanalyze'>('fast_rescore')
  const [saveSetName, setSaveSetName] = useState('')
  const [savingSet, setSavingSet] = useState(false)
  const [saveSetMsg, setSaveSetMsg] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .listStreamSets()
      .then((list) => {
        setStreamSets(list)
        if (list.length > 0 && !selectedSetId) setSelectedSetId(list[0].id)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    setSaveSetMsg(null)
    setSaveSetName(activeProject?.title || '')
  }, [activeProject?.id])

  const LLM_LABELS: Record<string, string> = {
    'mlx-community/gemma-3-1b-it-4bit': 'Gemma 3 1B (Fast, ~650MB)',
    'mlx-community/gemma-2-2b-it-4bit': 'Gemma 2 2B (Balanced, ~1.5GB)',
    'mlx-community/gemma-3-4b-it-4bit': 'Gemma 3 4B (Best Quality, ~2.3GB)',
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      let proj: Project
      if (sourceMode === 'url') {
        proj = await api.createFromUrl({
          url,
          title: title || undefined,
          max_clips: maxClips,
          whisper_model: whisperModel,
          section_start: sectionStart || undefined,
          section_end: sectionEnd || undefined,
          max_height: maxHeight,
          use_local_llm: useLocalLlm && Boolean(health?.local_llm),
          llm_model: llmModel,
        })
      } else if (sourceMode === 'file') {
        if (!file) {
          throw new Error('Please choose a video file first.')
        }
        const fd = new FormData()
        fd.append('file', file)
        if (title) fd.append('title', title)
        fd.append('max_clips', String(maxClips))
        fd.append('whisper_model', whisperModel)
        fd.append('use_local_llm', String(useLocalLlm && Boolean(health?.local_llm)))
        fd.append('llm_model', llmModel)
        proj = await api.createFromFile(fd)
      } else {
        if (!selectedSetId) {
          throw new Error('Select a saved Stream Set first.')
        }
        proj = await api.createFromStreamSet({
          set_id: selectedSetId,
          title: title || undefined,
          mode: setMode,
          max_clips: maxClips,
          whisper_model: whisperModel,
          use_local_llm: useLocalLlm && Boolean(health?.local_llm),
          llm_model: llmModel,
        })
      }
      onCreated(proj)
      setUrl('')
      setTitle('')
      setFile(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSubmitting(false)
    }
  }

  const isRunning =
    activeProject && (activeProject.status === 'downloading' || activeProject.status === 'analyzing')

  return (
    <div className="grid-2">
      <form className="card" onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>1. Load Stream</h2>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              type="button"
              className={`tab-btn ${sourceMode === 'url' ? 'active' : ''}`}
              onClick={() => setSourceMode('url')}
            >
              <Link2 size={15} /> VOD URL
            </button>
            <button
              type="button"
              className={`tab-btn ${sourceMode === 'file' ? 'active' : ''}`}
              onClick={() => setSourceMode('file')}
            >
              <Upload size={15} /> Local File
            </button>
            <button
              type="button"
              className={`tab-btn ${sourceMode === 'set' ? 'active' : ''}`}
              onClick={() => {
                setSourceMode('set')
                api.listStreamSets().then(setStreamSets).catch(() => {})
              }}
            >
              <HardDrive size={15} /> Saved Sets ({streamSets.length})
            </button>
          </div>
        </div>

        {sourceMode === 'url' ? (
          <>
            <div>
              <label className="label">Twitch / YouTube / Kick Stream or VOD URL</label>
              <input
                className="input"
                type="url"
                required
                placeholder="https://www.twitch.tv/videos/... or https://www.youtube.com/watch?v=..."
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
              <div>
                <label className="label">
                  <Clock size={12} style={{ verticalAlign: 'middle' }} /> Optional Start
                </label>
                <input
                  className="input"
                  placeholder="00:10:00"
                  value={sectionStart}
                  onChange={(e) => setSectionStart(e.target.value)}
                />
              </div>
              <div>
                <label className="label">Optional End</label>
                <input
                  className="input"
                  placeholder="00:30:00"
                  value={sectionEnd}
                  onChange={(e) => setSectionEnd(e.target.value)}
                />
              </div>
              <div>
                <label className="label">Max Quality</label>
                <select
                  className="select"
                  value={maxHeight}
                  onChange={(e) => setMaxHeight(Number(e.target.value))}
                >
                  <option value={720}>720p (Faster)</option>
                  <option value={1080}>1080p (Best)</option>
                </select>
              </div>
            </div>
          </>
        ) : sourceMode === 'file' ? (
          <div>
            <label className="label">Select Local Recording (.mp4, .mkv, .mov)</label>
            <input
              className="input"
              type="file"
              accept="video/*"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div>
              <label className="label">Choose Saved Stream Set (from ~/Movies/ClipForgeSets)</label>
              {streamSets.length === 0 ? (
                <div style={{ fontSize: '0.86rem', color: 'var(--muted)', padding: 10, borderRadius: 8, background: 'var(--bg)' }}>
                  No saved Stream Sets yet. Save any project on the right (or in Storage &amp; Cleanup) so you can re-test on it across app iterations with 0 duplicated bytes!
                </div>
              ) : (
                <select
                  className="select"
                  value={selectedSetId}
                  onChange={(e) => setSelectedSetId(e.target.value)}
                >
                  {streamSets.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} — {fmtBytes(s.size_bytes)}
                      {s.duration ? ` (${Math.round(s.duration / 60)}m)` : ''}
                      {s.has_cached_analysis ? ' [Cached Transcript]' : ''}
                    </option>
                  ))}
                </select>
              )}
            </div>
            <div>
              <label className="label">Iteration Test Mode</label>
              <select
                className="select"
                value={setMode}
                onChange={(e) => setSetMode(e.target.value as 'fast_rescore' | 'full_reanalyze')}
              >
                <option value="fast_rescore">Fast Re-Test (Uses Cached Transcript & Audio — ~5s)</option>
                <option value="full_reanalyze">Full Re-Analyze (Re-runs Face Cam + Whisper)</option>
              </select>
            </div>
          </div>
        )}

        <div>
          <label className="label">Project Title (optional)</label>
          <input
            className="input"
            placeholder="Auto-detected from VOD or filename"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div>
            <label className="label">Max Clips to Detect: {maxClips}</label>
            <input
              type="range"
              min={3}
              max={15}
              value={maxClips}
              onChange={(e) => setMaxClips(Number(e.target.value))}
              style={{ width: '100%' }}
            />
          </div>
          <div>
            <label className="label">Local Whisper Model</label>
            <select
              className="select"
              value={whisperModel}
              onChange={(e) => setWhisperModel(e.target.value as 'tiny' | 'base' | 'small')}
            >
              <option value="tiny">Tiny (Fastest)</option>
              <option value="base">Base (Balanced)</option>
              <option value="small">Small (Most Accurate)</option>
            </select>
          </div>
        </div>

        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
            padding: '10px 12px',
            borderRadius: 10,
            background: 'var(--bg)',
            border: '1px solid var(--border)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.88rem' }}>
              <input
                type="checkbox"
                disabled={!health?.local_llm}
                checked={useLocalLlm && Boolean(health?.local_llm)}
                onChange={(e) => setUseLocalLlm(e.target.checked)}
              />
              <span>Use built-in Gemma AI for clip titles &amp; virality scoring</span>
            </label>
            {health?.local_llm ? (
              <select
                className="select"
                style={{ width: 235 }}
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
              >
                {(health.local_llm_models.length
                  ? health.local_llm_models
                  : ['mlx-community/gemma-3-1b-it-4bit']
                ).map((m) => (
                  <option key={m} value={m}>
                    {LLM_LABELS[m] || m}
                  </option>
                ))}
              </select>
            ) : (
              <span className="pill warn">Gemma MLX unavailable</span>
            )}
          </div>
          <div style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
            Runs 100% locally inside ClipForge on Apple Silicon GPU. Model weights auto-download once on first run — no external apps needed.
          </div>
        </div>

        {error && (
          <div style={{ color: '#fca5a5', fontSize: '0.88rem', background: 'rgba(239,68,68,0.12)', padding: 10, borderRadius: 8 }}>
            {error}
          </div>
        )}

        <button className="btn" type="submit" disabled={submitting}>
          <Sparkles size={16} />
          {submitting ? 'Starting...' : 'Analyze Stream & Find Best Bits'}
        </button>
      </form>

      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Pipeline Status</h2>
        {!activeProject ? (
          <p style={{ color: 'var(--muted)', lineHeight: 1.6, margin: 0 }}>
            Paste a Twitch/YouTube VOD URL (or upload a local OBS recording) on the left. ClipForge will:
            <br />1. Download the stream + YouTube heatmap & live chat replay (when available).
            <br />2. Detect your face cam position automatically.
            <br />3. Analyze audio hype spikes & transcribe speech locally with Faster-Whisper.
            <br />4. Extract top 20–55s highlight windows snapped to natural sentence pauses.
          </p>
        ) : (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong>{activeProject.title}</strong>
              <span className={`pill ${activeProject.status === 'ready' ? 'ok' : isRunning ? 'warn' : ''}`}>
                {activeProject.status.toUpperCase()}
              </span>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${activeProject.progress}%` }} />
            </div>
            <div style={{ fontSize: '0.9rem', color: 'var(--muted)' }}>
              {activeProject.stage_message} ({activeProject.progress.toFixed(0)}%)
            </div>
            {activeProject.error && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div style={{ color: '#fca5a5', background: 'rgba(239,68,68,0.12)', padding: 10, borderRadius: 8, fontSize: '0.86rem' }}>
                  {activeProject.error}
                </div>
                {activeProject.status === 'error' && activeProject.source_path && (
                  <button
                    type="button"
                    className="btn"
                    disabled={submitting}
                    onClick={async () => {
                      setError(null)
                      setSubmitting(true)
                      try {
                        const resumed = await api.reanalyzeProject(activeProject.id, {
                          max_clips: maxClips,
                          whisper_model: whisperModel,
                          use_local_llm: useLocalLlm && Boolean(health?.local_llm),
                          llm_model: llmModel,
                        })
                        onCreated(resumed)
                      } catch (err) {
                        setError(err instanceof Error ? err.message : String(err))
                      } finally {
                        setSubmitting(false)
                      }
                    }}
                  >
                    <Sparkles size={15} />
                    {submitting ? 'Resuming...' : 'Retry Analysis (Keep Downloaded Video)'}
                  </button>
                )}
              </div>
            )}
            {activeProject.status === 'ready' && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10, marginTop: 6 }}>
                <div className="card" style={{ padding: 12 }}>
                  <div className="label">Duration</div>
                  <strong>{Math.round(activeProject.duration)}s</strong>
                </div>
                <div className="card" style={{ padding: 12 }}>
                  <div className="label">Resolution</div>
                  <strong>
                    {activeProject.width}x{activeProject.height}
                  </strong>
                </div>
                <div className="card" style={{ padding: 12 }}>
                  <div className="label">Clips Found</div>
                  <strong>{activeProject.clips.length}</strong>
                </div>
              </div>
            )}

            {activeProject.source_path && (
              <div
                style={{
                  marginTop: 8,
                  padding: 12,
                  borderRadius: 10,
                  background: 'var(--bg)',
                  border: '1px solid var(--border)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 8,
                }}
              >
                <div className="label" style={{ margin: 0 }}>
                  Save Reusable Stream Set to Disk (~/Movies/ClipForgeSets)
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <input
                    className="input"
                    placeholder="Stream Set name..."
                    value={saveSetName}
                    onChange={(e) => setSaveSetName(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={savingSet}
                    onClick={async () => {
                      setSavingSet(true)
                      setSaveSetMsg(null)
                      try {
                        const saved = await api.saveStreamSet(activeProject.id, {
                          name: saveSetName || activeProject.title,
                        })
                        setStreamSets((prev) => [saved, ...prev])
                        setSelectedSetId(saved.id)
                        setSaveSetMsg(`Saved "${saved.name}" (${fmtBytes(saved.size_bytes)}) to ~/Movies/ClipForgeSets`)
                      } catch (err) {
                        setSaveSetMsg(err instanceof Error ? err.message : String(err))
                      } finally {
                        setSavingSet(false)
                      }
                    }}
                  >
                    <BookmarkPlus size={15} /> {savingSet ? 'Saving...' : 'Save Set'}
                  </button>
                </div>
                {saveSetMsg && <div style={{ fontSize: '0.82rem', color: '#6ee7b7' }}>{saveSetMsg}</div>}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
