import React, { useEffect, useState } from 'react'
import { Trash2, RefreshCw, BookmarkPlus, HardDrive, Sparkles } from 'lucide-react'
import { api } from '../api'
import { StorageReport, StreamSetSummary } from '../types'

function fmtBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`
  return `${bytes} B`
}

interface Props {
  onProjectsChanged: () => void
}

export const StoragePanel: React.FC<Props> = ({ onProjectsChanged }) => {
  const [report, setReport] = useState<StorageReport | null>(null)
  const [sets, setSets] = useState<StreamSetSummary[]>([])
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)

  const refresh = async () => {
    try {
      const [rep, setList] = await Promise.all([api.getStorage(), api.listStreamSets()])
      setReport(rep)
      setSets(setList)
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err))
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  const runCleanup = async (opts: {
    remove_orphans?: boolean
    remove_temp_wavs?: boolean
    remove_errored_projects?: boolean
    remove_rendered_clips?: boolean
    delete_project_ids?: string[]
  }) => {
    setBusy(true)
    setMsg(null)
    try {
      const res = await api.cleanupStorage(opts)
      setReport(res.report)
      setMsg(`Freed ${fmtBytes(res.freed_bytes)} (${res.removed_items.length} item(s) cleaned).`)
      onProjectsChanged()
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const bloatBytes = (report?.orphan_bytes || 0) + (report?.temp_wav_bytes || 0)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem', display: 'flex', alignItems: 'center', gap: 8 }}>
            <HardDrive size={18} /> Disk Usage &amp; Bloat Cleanup
          </h2>
          <button type="button" className="btn btn-secondary" onClick={refresh} disabled={busy}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
          <div className="card" style={{ padding: 14 }}>
            <div className="label">Active Project Data</div>
            <strong style={{ fontSize: '1.2rem' }}>{fmtBytes(report?.total_project_bytes || 0)}</strong>
          </div>
          <div className="card" style={{ padding: 14 }}>
            <div className="label">Orphaned Folders</div>
            <strong style={{ fontSize: '1.2rem', color: report?.orphan_bytes ? '#fcd34d' : undefined }}>
              {fmtBytes(report?.orphan_bytes || 0)}
            </strong>
          </div>
          <div className="card" style={{ padding: 14 }}>
            <div className="label">Temp WAVs / Render Cache</div>
            <strong style={{ fontSize: '1.2rem', color: report?.temp_wav_bytes ? '#fcd34d' : undefined }}>
              {fmtBytes(report?.temp_wav_bytes || 0)}
            </strong>
          </div>
          <div className="card" style={{ padding: 14 }}>
            <div className="label">Saved Stream Sets</div>
            <strong style={{ fontSize: '1.2rem', color: '#6ee7b7' }}>
              {fmtBytes(report?.stream_sets_bytes || 0)}
            </strong>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn"
            disabled={busy || bloatBytes === 0}
            onClick={() => runCleanup({ remove_orphans: true, remove_temp_wavs: true })}
          >
            <Sparkles size={15} /> Clean Bloat ({fmtBytes(bloatBytes)})
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy}
            onClick={() => runCleanup({ remove_orphans: false, remove_temp_wavs: false, remove_errored_projects: true })}
          >
            Delete Errored Projects
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy || !(report?.rendered_clips_bytes)}
            onClick={() => runCleanup({ remove_orphans: false, remove_temp_wavs: false, remove_rendered_clips: true })}
          >
            Clear Rendered Clips ({fmtBytes(report?.rendered_clips_bytes || 0)})
          </button>
        </div>

        {msg && <div style={{ color: '#6ee7b7', fontSize: '0.88rem' }}>{msg}</div>}
      </div>

      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <h3 style={{ margin: 0, fontSize: '1.05rem' }}>
          Project Folders ({report?.projects.length || 0})
        </h3>
        <div style={{ fontSize: '0.8rem', color: 'var(--muted)' }}>
          Location: <code>{report?.projects_dir}</code>
        </div>

        {!report?.projects.length ? (
          <div style={{ color: 'var(--muted)' }}>No project folders on disk.</div>
        ) : (
          report.projects.map((item) => (
            <div
              key={item.id}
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
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <strong>{item.title}</strong>
                  {item.orphaned && <span className="pill warn">ORPHAN</span>}
                  {!item.orphaned && <span className="pill">{item.status}</span>}
                </div>
                <div style={{ fontSize: '0.8rem', color: 'var(--muted)', marginTop: 3 }}>
                  Total: <strong>{fmtBytes(item.total_bytes)}</strong> • Source: {fmtBytes(item.source_bytes)} • Temp: {fmtBytes(item.temp_bytes)} • Clips: {fmtBytes(item.clips_bytes)}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                {!item.orphaned && item.source_bytes > 0 && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true)
                      try {
                        const saved = await api.saveStreamSet(item.id, { name: item.title })
                        setMsg(`Saved "${saved.name}" to ~/Movies/ClipForgeSets!`)
                        await refresh()
                      } catch (err) {
                        setMsg(err instanceof Error ? err.message : String(err))
                      } finally {
                        setBusy(false)
                      }
                    }}
                  >
                    <BookmarkPlus size={14} /> Save Set
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={() => runCleanup({ remove_orphans: false, remove_temp_wavs: false, delete_project_ids: [item.id] })}
                >
                  <Trash2 size={14} /> Delete
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <h3 style={{ margin: 0, fontSize: '1.05rem' }}>
          Saved Reusable Stream Sets ({sets.length})
        </h3>
        <div style={{ fontSize: '0.8rem', color: 'var(--muted)' }}>
          Stored outside iCloud Drive at: <code>{report?.stream_sets_dir || '~/Movies/ClipForgeSets'}</code> (never touched by Bloat Cleanup)
        </div>

        {!sets.length ? (
          <div style={{ color: 'var(--muted)' }}>
            No Stream Sets saved yet. Click <strong>Save Set</strong> on a project above to keep it permanently for testing across future app iterations.
          </div>
        ) : (
          sets.map((s) => (
            <div
              key={s.id}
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
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <strong>{s.name}</strong>
                  {s.has_cached_analysis && <span className="pill ok">Cached Transcript</span>}
                  {s.has_heatmap && <span className="pill">Heatmap/Chat</span>}
                </div>
                <div style={{ fontSize: '0.8rem', color: 'var(--muted)', marginTop: 3 }}>
                  {fmtBytes(s.size_bytes)} • {Math.round(s.duration)}s • {s.width}x{s.height}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-danger"
                disabled={busy}
                onClick={async () => {
                  await api.deleteStreamSet(s.id)
                  await refresh()
                }}
              >
                <Trash2 size={14} /> Delete Set
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
