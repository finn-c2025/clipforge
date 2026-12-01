import React, { useEffect, useRef, useState } from 'react'
import { ScanFace, Save, Trash2 } from 'lucide-react'
import { api } from '../api'
import { LayoutConfig, LayoutMode, NormalizedRect, Project, StreamerProfile } from '../types'

interface Props {
  project: Project
  onProjectUpdate: (p: Project) => void
}

type DragTarget = {
  which: 'facecam_rect' | 'gameplay_rect'
  action: 'move' | 'resize'
  startX: number
  startY: number
  orig: NormalizedRect
}

export const LayoutEditor: React.FC<Props> = ({ project, onProjectUpdate }) => {
  const [layout, setLayout] = useState<LayoutConfig>(project.layout)
  const [profiles, setProfiles] = useState<StreamerProfile[]>([])
  const [profileName, setProfileName] = useState('')
  const [saving, setSaving] = useState(false)
  const [detecting, setDetecting] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const stageRef = useRef<HTMLDivElement | null>(null)
  const dragRef = useRef<DragTarget | null>(null)

  useEffect(() => {
    setLayout(project.layout)
  }, [project.id, project.layout])

  useEffect(() => {
    api.listProfiles().then(setProfiles).catch(() => {})
  }, [])

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      const drag = dragRef.current
      const stage = stageRef.current
      if (!drag || !stage) return
      const rect = stage.getBoundingClientRect()
      const dx = (e.clientX - drag.startX) / rect.width
      const dy = (e.clientY - drag.startY) / rect.height

      setLayout((prev) => {
        const cur = drag.orig
        let next: NormalizedRect
        if (drag.action === 'move') {
          next = {
            ...cur,
            x: Math.max(0, Math.min(1 - cur.w, cur.x + dx)),
            y: Math.max(0, Math.min(1 - cur.h, cur.y + dy)),
          }
        } else {
          next = {
            ...cur,
            w: Math.max(0.08, Math.min(1 - cur.x, cur.w + dx)),
            h: Math.max(0.08, Math.min(1 - cur.y, cur.h + dy)),
          }
        }
        return { ...prev, [drag.which]: next }
      })
    }

    const onUp = () => {
      dragRef.current = null
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
  }, [])

  const startDrag = (
    e: React.PointerEvent,
    which: 'facecam_rect' | 'gameplay_rect',
    action: 'move' | 'resize'
  ) => {
    e.stopPropagation()
    dragRef.current = {
      which,
      action,
      startX: e.clientX,
      startY: e.clientY,
      orig: { ...layout[which] },
    }
  }

  const handleSaveLayout = async () => {
    setSaving(true)
    setMsg(null)
    try {
      const updated = await api.updateLayout(project.id, layout)
      onProjectUpdate(updated)
      setMsg('Layout saved.')
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  const handleDetect = async () => {
    setDetecting(true)
    setMsg(null)
    try {
      const updated = await api.detectFacecam(project.id)
      onProjectUpdate(updated)
      setLayout(updated.layout)
      setMsg('Face cam detected automatically.')
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err))
    } finally {
      setDetecting(false)
    }
  }

  const handleSaveProfile = async () => {
    if (!profileName.trim()) return
    const created = await api.createProfile(profileName.trim(), layout)
    setProfiles((p) => [...p, created])
    setProfileName('')
  }

  const frameUrl = project.sample_frame_path ? `/api/projects/${project.id}/media/frame?t=${project.duration}` : null

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr', gap: 20 }}>
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>2. Crop Face Cam & Gameplay</h2>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn-secondary" onClick={handleDetect} disabled={detecting}>
              <ScanFace size={15} /> {detecting ? 'Detecting...' : 'Auto-Detect Face Cam'}
            </button>
            <button type="button" className="btn" onClick={handleSaveLayout} disabled={saving}>
              <Save size={15} /> {saving ? 'Saving...' : 'Save Layout'}
            </button>
          </div>
        </div>

        <div className="crop-stage" ref={stageRef}>
          {frameUrl ? (
            <img src={frameUrl} alt="Stream sample frame" />
          ) : (
            <div style={{ display: 'grid', placeItems: 'center', height: '100%', color: 'var(--muted)' }}>
              Sample frame will appear once analysis completes.
            </div>
          )}

          <div
            className="crop-box gameplay"
            style={{
              left: `${layout.gameplay_rect.x * 100}%`,
              top: `${layout.gameplay_rect.y * 100}%`,
              width: `${layout.gameplay_rect.w * 100}%`,
              height: `${layout.gameplay_rect.h * 100}%`,
            }}
            onPointerDown={(e) => startDrag(e, 'gameplay_rect', 'move')}
          >
            <span className="crop-tag">GAMEPLAY</span>
            <div className="resize-handle" onPointerDown={(e) => startDrag(e, 'gameplay_rect', 'resize')} />
          </div>

          {layout.mode !== 'blurred_bg' && (
            <div
              className="crop-box facecam"
              style={{
                left: `${layout.facecam_rect.x * 100}%`,
                top: `${layout.facecam_rect.y * 100}%`,
                width: `${layout.facecam_rect.w * 100}%`,
                height: `${layout.facecam_rect.h * 100}%`,
              }}
              onPointerDown={(e) => startDrag(e, 'facecam_rect', 'move')}
            >
              <span className="crop-tag">FACE CAM</span>
              <div className="resize-handle" onPointerDown={(e) => startDrag(e, 'facecam_rect', 'resize')} />
            </div>
          )}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div>
            <label className="label">Vertical Layout Mode</label>
            <select
              className="select"
              value={layout.mode}
              onChange={(e) => setLayout({ ...layout, mode: e.target.value as LayoutMode })}
            >
              <option value="split_screen">Split-Screen (Face Cam Top + Gameplay Bottom)</option>
              <option value="pip">Picture-in-Picture (Full Gameplay + Top Cam)</option>
              <option value="blurred_bg">Blurred Background (No Face Cam)</option>
            </select>
          </div>
          <div>
            <label className="label">Face Cam Height Ratio: {Math.round(layout.facecam_ratio * 100)}%</label>
            <input
              type="range"
              min={0.22}
              max={0.48}
              step={0.02}
              disabled={layout.mode !== 'split_screen'}
              value={layout.facecam_ratio}
              onChange={(e) => setLayout({ ...layout, facecam_ratio: Number(e.target.value) })}
              style={{ width: '100%' }}
            />
          </div>
        </div>

        {msg && <div style={{ fontSize: '0.88rem', color: '#6ee7b7' }}>{msg}</div>}
      </div>

      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <h3 style={{ margin: 0, fontSize: '1rem' }}>9:16 Vertical Composition Preview</h3>
        <div className="phone-preview">
          {layout.mode === 'split_screen' && (
            <>
              <div
                style={{
                  height: `${layout.facecam_ratio * 100}%`,
                  background: 'linear-gradient(135deg, rgba(16,185,129,0.35), rgba(16,185,129,0.1))',
                  borderBottom: '2px dashed #10b981',
                  display: 'grid',
                  placeItems: 'center',
                  fontSize: '0.78rem',
                  fontWeight: 700,
                }}
              >
                FACE CAM ({Math.round(layout.facecam_ratio * 100)}%)
              </div>
              <div
                style={{
                  height: `${(1 - layout.facecam_ratio) * 100}%`,
                  background: 'linear-gradient(135deg, rgba(59,130,246,0.3), rgba(59,130,246,0.08))',
                  display: 'grid',
                  placeItems: 'center',
                  fontSize: '0.78rem',
                  fontWeight: 700,
                }}
              >
                GAMEPLAY ({Math.round((1 - layout.facecam_ratio) * 100)}%)
              </div>
            </>
          )}
          {layout.mode === 'pip' && (
            <div
              style={{
                height: '100%',
                background: 'linear-gradient(135deg, rgba(59,130,246,0.3), rgba(59,130,246,0.08))',
                position: 'relative',
                display: 'grid',
                placeItems: 'center',
                fontSize: '0.78rem',
                fontWeight: 700,
              }}
            >
              <div
                style={{
                  position: 'absolute',
                  top: 20,
                  left: '50%',
                  transform: 'translateX(-50%)',
                  width: 95,
                  height: 60,
                  borderRadius: 8,
                  background: 'rgba(16,185,129,0.45)',
                  border: '2px solid #10b981',
                  display: 'grid',
                  placeItems: 'center',
                  fontSize: '0.68rem',
                }}
              >
                FACE CAM
              </div>
              FULL GAMEPLAY
            </div>
          )}
          {layout.mode === 'blurred_bg' && (
            <div
              style={{
                height: '100%',
                background: 'radial-gradient(circle, rgba(59,130,246,0.22), #05070a)',
                display: 'grid',
                placeItems: 'center',
              }}
            >
              <div
                style={{
                  width: '100%',
                  height: '38%',
                  background: 'rgba(59,130,246,0.35)',
                  borderTop: '1px solid #3b82f6',
                  borderBottom: '1px solid #3b82f6',
                  display: 'grid',
                  placeItems: 'center',
                  fontSize: '0.76rem',
                  fontWeight: 700,
                }}
              >
                CENTERED GAMEPLAY
              </div>
            </div>
          )}

          <div
            style={{
              position: 'absolute',
              left: 10,
              right: 10,
              top: `${project.caption_style.y_position * 100}%`,
              transform: 'translateY(-50%)',
              textAlign: 'center',
              fontSize: '0.75rem',
              fontWeight: 800,
              color: project.caption_style.highlight_color,
              textShadow: '0 2px 4px #000',
              pointerEvents: 'none',
            }}
          >
            CAPTIONS SAFE ZONE
          </div>
        </div>

        <div>
          <label className="label">Saved Streamer Profiles</label>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {profiles.map((prof) => (
              <div
                key={prof.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '7px 10px',
                  borderRadius: 8,
                  background: 'var(--bg)',
                  border: '1px solid var(--border)',
                }}
              >
                <button
                  type="button"
                  style={{ background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left', flex: 1 }}
                  onClick={() => setLayout(prof.layout)}
                >
                  {prof.name}
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  style={{ padding: '4px 8px' }}
                  onClick={async () => {
                    await api.deleteProfile(prof.id)
                    setProfiles((p) => p.filter((x) => x.id !== prof.id))
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <input
              className="input"
              placeholder="New preset name..."
              value={profileName}
              onChange={(e) => setProfileName(e.target.value)}
            />
            <button type="button" className="btn btn-secondary" onClick={handleSaveProfile}>
              Save Preset
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
