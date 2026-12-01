import React, { useEffect, useState } from 'react'
import { Scissors, Plus, Trash2, Layout, Film, Share2, UploadCloud, HardDrive } from 'lucide-react'
import { api } from './api'
import { HealthInfo, Project } from './types'
import { IngestPanel } from './components/IngestPanel'
import { LayoutEditor } from './components/LayoutEditor'
import { ClipQueue } from './components/ClipQueue'
import { PublishPanel } from './components/PublishPanel'
import { StoragePanel } from './components/StoragePanel'

type Tab = 'ingest' | 'layout' | 'clips' | 'publish' | 'storage'

export const App: React.FC = () => {
  const [health, setHealth] = useState<HealthInfo | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('ingest')

  useEffect(() => {
    let cancelled = false
    let retryTimer: ReturnType<typeof setInterval> | null = null
    const fetchHealth = () => {
      api
        .health()
        .then((h) => {
          if (!cancelled) {
            setHealth(h)
            if (retryTimer) {
              clearInterval(retryTimer)
              retryTimer = null
            }
          }
        })
        .catch(() => {})
    }
    fetchHealth()
    api.listProjects().then((list) => {
      if (!cancelled) {
        setProjects(list)
        if (list.length > 0) setActiveId(list[0].id)
      }
    }).catch(() => {})

    retryTimer = setInterval(() => {
      if (!cancelled) fetchHealth()
    }, 2500)
    return () => {
      cancelled = true
      if (retryTimer) clearInterval(retryTimer)
    }
  }, [])

  const activeProject = projects.find((p) => p.id === activeId) || null

  // Poll while active project is downloading, analyzing, or rendering any clip
  useEffect(() => {
    if (!activeProject) return
    const busy =
      activeProject.status === 'downloading' ||
      activeProject.status === 'analyzing' ||
      activeProject.clips.some((c) => c.status === 'rendering')
    if (!busy) return

    const timer = setInterval(async () => {
      try {
        const fresh = await api.getProject(activeProject.id)
        setProjects((prev) => prev.map((p) => (p.id === fresh.id ? fresh : p)))
      } catch {
        // ignore transient polling error
      }
    }, 1500)

    return () => clearInterval(timer)
  }, [activeProject])

  const upsertProject = (proj: Project) => {
    setProjects((prev) => {
      const exists = prev.some((p) => p.id === proj.id)
      return exists ? prev.map((p) => (p.id === proj.id ? proj : p)) : [proj, ...prev]
    })
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-badge">
            <Scissors size={18} />
          </div>
          <span>ClipForge</span>
        </div>

        <button
          type="button"
          className="btn"
          onClick={() => {
            setActiveId(null)
            setTab('ingest')
          }}
        >
          <Plus size={16} /> New Stream Project
        </button>

        <div style={{ fontSize: '0.78rem', color: 'var(--muted)', fontWeight: 600, marginTop: 4 }}>
          SAVED PROJECTS
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, overflowY: 'auto', flex: 1 }}>
          {projects.length === 0 && (
            <div style={{ color: 'var(--muted)', fontSize: '0.85rem' }}>No projects yet.</div>
          )}
          {projects.map((p) => (
            <div
              key={p.id}
              className={`project-item ${p.id === activeId ? 'selected' : ''}`}
              onClick={() => setActiveId(p.id)}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                <strong style={{ fontSize: '0.88rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {p.title}
                </strong>
                <button
                  type="button"
                  style={{ background: 'none', border: 'none', color: 'var(--muted)', cursor: 'pointer', padding: 2 }}
                  onClick={async (e) => {
                    e.stopPropagation()
                    await api.deleteProject(p.id)
                    setProjects((prev) => prev.filter((x) => x.id !== p.id))
                    if (activeId === p.id) setActiveId(null)
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
              <div style={{ fontSize: '0.76rem', color: 'var(--muted)' }}>
                {p.status} • {p.clips.length} clips
              </div>
            </div>
          ))}
        </div>

        <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span className={`pill ${health?.ffmpeg ? 'ok' : 'warn'}`}>
            FFmpeg {health?.ffmpeg ? (health.videotoolbox ? '+ VideoToolbox' : 'CPU') : 'Missing'}
          </span>
          <span className={`pill ${health?.local_llm ? 'ok' : 'warn'}`}>
            Gemma MLX {health?.local_llm ? 'Built-In' : 'Unavailable'}
          </span>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="tabs">
            <button type="button" className={`tab-btn ${tab === 'ingest' ? 'active' : ''}`} onClick={() => setTab('ingest')}>
              <UploadCloud size={15} /> 1. Stream Ingest
            </button>
            <button
              type="button"
              className={`tab-btn ${tab === 'layout' ? 'active' : ''}`}
              disabled={!activeProject || activeProject.status !== 'ready'}
              onClick={() => setTab('layout')}
            >
              <Layout size={15} /> 2. Face Cam & Layout
            </button>
            <button
              type="button"
              className={`tab-btn ${tab === 'clips' ? 'active' : ''}`}
              disabled={!activeProject || activeProject.status !== 'ready'}
              onClick={() => setTab('clips')}
            >
              <Film size={15} /> 3. Clips & Captions ({activeProject?.clips.length ?? 0})
            </button>
            <button
              type="button"
              className={`tab-btn ${tab === 'publish' ? 'active' : ''}`}
              onClick={() => setTab('publish')}
            >
              <Share2 size={15} /> 4. Publish & Accounts
            </button>
            <button
              type="button"
              className={`tab-btn ${tab === 'storage' ? 'active' : ''}`}
              onClick={() => setTab('storage')}
            >
              <HardDrive size={15} /> 5. Storage & Cleanup
            </button>
          </div>
          {activeProject && (
            <span className="pill">
              Active: {activeProject.title}
            </span>
          )}
        </header>

        <div className="content">
          {tab === 'ingest' && (
            <IngestPanel
              health={health}
              activeProject={activeProject}
              onCreated={(proj) => {
                upsertProject(proj)
                setActiveId(proj.id)
              }}
            />
          )}

          {tab === 'layout' && activeProject && (
            <LayoutEditor project={activeProject} onProjectUpdate={upsertProject} />
          )}

          {tab === 'clips' && activeProject && (
            <ClipQueue project={activeProject} health={health} onProjectUpdate={upsertProject} />
          )}

          {tab === 'publish' && (
            <PublishPanel project={activeProject} onProjectUpdate={upsertProject} />
          )}

          {tab === 'storage' && (
            <StoragePanel
              onProjectsChanged={() => {
                api.listProjects().then((list) => {
                  setProjects(list)
                  if (activeId && !list.some((p) => p.id === activeId)) {
                    setActiveId(list[0]?.id || null)
                  }
                }).catch(() => {})
              }}
            />
          )}
        </div>
      </main>
    </div>
  )
}
export default App
