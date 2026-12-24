import { useEffect, useRef, useState } from 'react'
import { indexAt, num, ticks } from '../util.js'

const NAMES = { fault_start: 'Fault starts', fault_end: 'Fault ends', wrong_decision: 'Wrong decision',
  hazard: 'Hazard', warning: 'Warning' }

/** True value and sensor reading on one time axis, with the event markers. */
export default function Timeline({ info, device, time, onSeek }) {
  const box = useRef(null)
  const [W, setW] = useState(900)
  const [hover, setHover] = useState(null)
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, e.contentRect.width)))
    ro.observe(box.current)
    return () => ro.disconnect()
  }, [])

  const s = device.sensors[0]
  const { t, sensors, actuators, alarm } = info.series
  const truth = sensors[s.name].true
  const read = sensors[s.name].reading
  const act = device.actuators[0]
  const markers = info.markers
  const lanes = Math.max(1, markers.length) // one row per label, so they never collide
  const L = 50, R = 14, T = 12 + lanes * 16, plot = 240, B = 74
  const H = T + plot + B
  let lo = Math.min(...truth, ...read)
  let hi = Math.max(...truth, ...read)
  const pad = (hi - lo) * 0.06 || 1
  lo -= pad
  hi += pad
  const end = t[t.length - 1]
  const X = (v) => L + (Math.min(v, end) / end) * (W - L - R)
  const Y = (v) => T + ((hi - v) / (hi - lo)) * plot
  const path = (ys) => t.map((a, i) => `${i ? 'L' : 'M'}${X(a).toFixed(1)},${Y(ys[i]).toFixed(1)}`).join('')
  const spans = (flags) => {
    const out = []
    let from = null
    flags.forEach((f, i) => {
      if (f && from === null) from = t[i]
      if (!f && from !== null) { out.push([from, t[i]]); from = null }
    })
    if (from !== null) out.push([from, end])
    return out
  }
  const timeAt = (e) => {
    const r = box.current.getBoundingClientRect()
    return Math.max(0, Math.min(end, ((e.clientX - r.left - L) / (W - L - R)) * end))
  }
  const cursor = hover ?? time
  const k = cursor == null ? null : indexAt(t, cursor)
  const start = markers.find((m) => m.kind === 'fault_start')
  const stop = markers.find((m) => m.kind === 'fault_end')

  return (
    <div className="timeline" ref={box}>
      <div className="legend">
        <span><i className="line true" />True {s.title.toLowerCase().replace(' sensor', '')} [{s.unit}]</span>
        <span><i className="line read" />What the firmware reads</span>
        <span><i className="block act" />{act.title} on</span>
        <span><i className="block alarm" />Alarm on</span>
      </div>
      <svg width={W} height={H} role="img" aria-label="True value and sensor reading over time"
        onMouseMove={(e) => setHover(timeAt(e))} onMouseLeave={() => setHover(null)}
        onClick={(e) => onSeek?.(timeAt(e))}>
        {start && stop && <rect x={X(start.t)} width={Math.max(1, X(stop.t) - X(start.t))} y={T} height={plot} className="faultband" />}
        {ticks(lo, hi).map((v) => (
          <g key={v}><line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} className="grid" />
            <text x={L - 7} y={Y(v) + 4} textAnchor="end">{num(v, 2)}</text></g>
        ))}
        {ticks(0, end, W < 640 ? 4 : 8).map((v) => (
          <text key={v} x={X(v)} y={T + plot + 58} textAnchor="middle">{num(v, 0)} s</text>
        ))}
        {device.hazards.filter((h) => h.main && h.limit > lo && h.limit < hi).map((h) => (
          <g key={h.name}><line x1={L} x2={W - R} y1={Y(h.limit)} y2={Y(h.limit)} className="limit" />
            <text x={L + 6} y={Y(h.limit) + (h.above ? -5 : 14)}>Danger {h.above ? 'above' : 'below'} {num(h.limit)} {s.unit}</text></g>
        ))}
        {markers.map((m, i) => {
          const x = X(m.t)
          const y = 14 + (i % lanes) * 16
          const left = x > W * 0.62
          return (
            <g key={m.kind + i} className={`marker ${m.kind}`}>
              <line x1={x} x2={x} y1={y - 4} y2={T + plot} />
              <circle cx={x} cy={y - 4} r="4" />
              <text x={x + (left ? -8 : 8)} y={y} textAnchor={left ? 'end' : 'start'}>{NAMES[m.kind]}, {num(m.t, 0)} s</text>
            </g>
          )
        })}
        <path d={path(read)} className="read" />
        <path d={path(truth)} className="true" />
        {spans(actuators[act.name]).map(([a, b]) => (
          <rect key={a} x={X(a)} width={Math.max(1, X(b) - X(a))} y={T + plot + 8} height="10" className="act" />))}
        {spans(alarm).map(([a, b]) => (
          <rect key={a} x={X(a)} width={Math.max(1, X(b) - X(a))} y={T + plot + 24} height="10" className="alarm" />))}
        <text x={L - 7} y={T + plot + 17} textAnchor="end">{act.title.length > 7 ? 'Act.' : act.title}</text>
        <text x={L - 7} y={T + plot + 33} textAnchor="end">Alarm</text>
        {cursor != null && <line x1={X(cursor)} x2={X(cursor)} y1={T} y2={T + plot + 36} className="cursor" />}
      </svg>
      <p className="readout" aria-live="off">
        {k === null ? 'Point at the chart to read values.' : (
          <>At {num(t[k])} s: true {num(truth[k], 2)} {s.unit}, reading {num(read[k], 2)} {s.unit},{' '}
            {act.title.toLowerCase()} {actuators[act.name][k] ? 'on' : 'off'}, state: {device.fw_states[info.series.fw_state[k]]}</>
        )}
      </p>
    </div>
  )
}
