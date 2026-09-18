import { useEffect, useRef, useState } from 'react'
import { getTeamColor } from '../teamColors'

const CANVAS_W = 720
const CANVAS_H = 480
const PADDING = 30
const PLAYBACK_SPEED = 40 // sim-seconds advanced per real second

function fmtTime(seconds) {
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

export default function ReplayView({ replay }) {
  const canvasRef = useRef(null)
  const [frameIndex, setFrameIndex] = useState(0)
  const [playing, setPlaying] = useState(false)
  const rafRef = useRef(null)
  const lastTsRef = useRef(null)

  const { trackXY, frameTimes, drivers, positions } = replay
  const lastFrame = frameTimes.length - 1

  // Fit the track's bounding box into the canvas, preserving aspect ratio.
  const bounds = getBounds(trackXY)
  const project = (x, y) => projectPoint(x, y, bounds)

  useEffect(() => {
    if (!playing) {
      if (rafRef.current) cancelAnimationFrame(rafRef.current)
      lastTsRef.current = null
      return
    }

    const step = (ts) => {
      if (lastTsRef.current == null) lastTsRef.current = ts
      const dt = (ts - lastTsRef.current) / 1000
      lastTsRef.current = ts

      setFrameIndex((prev) => {
        const advanceFrames = Math.round((dt * PLAYBACK_SPEED) / avgFrameStep(frameTimes))
        const next = prev + Math.max(1, advanceFrames)
        if (next >= lastFrame) {
          setPlaying(false)
          return lastFrame
        }
        return next
      })
      rafRef.current = requestAnimationFrame(step)
    }
    rafRef.current = requestAnimationFrame(step)
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    ctx.clearRect(0, 0, CANVAS_W, CANVAS_H)

    // Track outline
    ctx.strokeStyle = '#3A4048'
    ctx.lineWidth = 6
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.beginPath()
    trackXY.forEach(([x, y], i) => {
      const [px, py] = project(x, y)
      if (i === 0) ctx.moveTo(px, py)
      else ctx.lineTo(px, py)
    })
    ctx.stroke()

    // Cars
    drivers.forEach((d) => {
      const pos = positions[d.code]?.[frameIndex]
      if (!pos) return
      const [px, py] = project(pos[0], pos[1])
      ctx.beginPath()
      ctx.fillStyle = d.color || getTeamColor(d.team)
      ctx.arc(px, py, 6, 0, Math.PI * 2)
      ctx.fill()
      ctx.strokeStyle = '#00000066'
      ctx.lineWidth = 1
      ctx.stroke()

      ctx.font = '10px monospace'
      ctx.fillStyle = '#EDEFF2'
      ctx.fillText(d.code, px + 8, py + 3)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [frameIndex, replay])

  return (
    <div className="replay-wrap">
      <div className="replay-canvas-wrap">
        <canvas ref={canvasRef} className="replay-canvas" width={CANVAS_W} height={CANVAS_H} />
      </div>
      <div className="replay-controls">
        <button onClick={() => setPlaying(p => !p)}>{playing ? 'Pause' : 'Play'}</button>
        <span>{fmtTime(frameTimes[frameIndex])} / {fmtTime(frameTimes[lastFrame])}</span>
        <input
          type="range"
          min={0}
          max={lastFrame}
          value={frameIndex}
          onChange={(e) => { setPlaying(false); setFrameIndex(Number(e.target.value)) }}
        />
      </div>
      <div className="legend">
        {drivers.map(d => (
          <span className="legend-item" key={d.code}>
            <span className="legend-swatch" style={{ background: d.color || getTeamColor(d.team) }} />
            {d.code}
          </span>
        ))}
      </div>
    </div>
  )
}

function getBounds(trackXY) {
  const xs = trackXY.map(p => p[0])
  const ys = trackXY.map(p => p[1])
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) }
}

function projectPoint(x, y, bounds) {
  const w = bounds.maxX - bounds.minX || 1
  const h = bounds.maxY - bounds.minY || 1
  const scale = Math.min((CANVAS_W - 2 * PADDING) / w, (CANVAS_H - 2 * PADDING) / h)
  const px = PADDING + (x - bounds.minX) * scale
  const py = CANVAS_H - (PADDING + (y - bounds.minY) * scale) // flip Y for screen space
  return [px, py]
}

function avgFrameStep(frameTimes) {
  if (frameTimes.length < 2) return 0.5
  return frameTimes[1] - frameTimes[0]
}
