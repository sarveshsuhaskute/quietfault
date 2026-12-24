import { useEffect, useRef, useState } from 'react'
import DeviceDrawing from './DeviceDrawing.jsx'
import Timeline from './Timeline.jsx'
import { num } from '../util.js'

const LENGTH = 20 // seconds of real time for a whole scenario at speed 1

/** Animated device plus timeline, both driven by the same clock. */
export default function Replay({ info, device }) {
  const end = info.series.t[info.series.t.length - 1]
  const first = info.markers.find((m) => m.kind === 'fault_start')?.t ?? 0
  const [time, setTime] = useState(first)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const last = useRef(0)

  useEffect(() => { setTime(first); setPlaying(false) }, [info]) // a new run starts at its fault
  useEffect(() => {
    if (!playing) return undefined
    let id
    last.current = performance.now()
    const step = (now) => {
      const dt = ((now - last.current) / 1000) * (end / LENGTH) * speed
      last.current = now
      setTime((t) => {
        if (t + dt >= end) { setPlaying(false); return end }
        return t + dt
      })
      id = requestAnimationFrame(step)
    }
    id = requestAnimationFrame(step)
    return () => cancelAnimationFrame(id)
  }, [playing, speed, end])

  return (
    <div className="replay">
      <DeviceDrawing device={device} info={info} time={time} />
      <div className="controls">
        <button className="primary" onClick={() => { if (time >= end) setTime(0); setPlaying(!playing) }}>
          {playing ? 'Pause' : 'Play'}</button>
        <button onClick={() => { setPlaying(false); setTime(0) }}>Restart</button>
        <input type="range" min="0" max={end} step={end / 1000} value={time} aria-label="Time"
          onChange={(e) => { setPlaying(false); setTime(Number(e.target.value)) }} />
        <span className="clock">{num(time, 0)} of {num(end, 0)} s</span>
        <label>Speed <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
          <option value="0.5">Half</option><option value="1">Normal</option><option value="3">Fast</option></select></label>
      </div>
      <Timeline info={info} device={device} time={time} onSeek={(t) => { setPlaying(false); setTime(t) }} />
      <div className="jump">
        Jump to: {info.markers.map((m, i) => (
          <button key={i} onClick={() => { setPlaying(false); setTime(Math.min(m.t, end)) }}>{m.label}</button>))}
      </div>
    </div>
  )
}
