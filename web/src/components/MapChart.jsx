import { useState } from 'react'
import { VERDICT, num } from '../util.js'

/** Duration (right) against fault size (up). Every verdict has its own
 *  pattern as well as its own colour. */
export default function MapChart({ map, chosen, onPick, id = 'm' }) {
  const [over, setOver] = useState(null)
  const nd = map.durations.length
  const nr = map.rows.length
  const L = 92, T = 8, cw = 20
  const ch = Math.max(9, Math.min(34, Math.floor(360 / nr)))
  const W = L + nd * cw + 8
  const H = T + nr * ch + 44
  const label = (i) => (typeof map.row_labels[i] === 'number'
    ? `${num(map.row_labels[i], 2)} ${map.row_unit}` : map.row_labels[i])
  const every = Math.max(1, Math.ceil(nr / 11))
  const pick = over ?? chosen
  const cell = pick && map.cells[pick.i]?.[pick.j]

  return (
    <figure className="mapchart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img"
        aria-label={`Fault map: ${map.row_title} against duration`} onMouseLeave={() => setOver(null)}>
        <defs>
          <pattern id={`${id}-loud`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" className="fill-loud" /><rect width="2" height="6" className="ink-loud" />
          </pattern>
        </defs>
        {map.cells.map((row, i) => {
          const y = T + (nr - 1 - i) * ch
          return (
            <g key={i}>
              {i % every === 0 && <text x={L - 8} y={y + ch / 2 + 4} textAnchor="end">{label(i)}</text>}
              {row.map((c, j) => {
                const x = L + j * cw
                const on = pick && pick.i === i && pick.j === j
                return (
                  <g key={j} onMouseEnter={() => setOver({ i, j })} onClick={() => onPick?.({ i, j })}
                    className={onPick ? 'click' : ''}>
                    <rect x={x} y={y} width={cw} height={ch} fill="transparent" />
                    <rect x={x} y={y} width={cw - 2} height={ch - 2} rx="1"
                      className={c.v === 'loud' ? '' : `fill-${c.v}`}
                      fill={c.v === 'loud' ? `url(#${id}-loud)` : undefined} />
                    {c.v === 'silent' && <circle cx={x + cw / 2 - 1} cy={y + ch / 2 - 1} r={ch < 11 ? 1.8 : 2.4} fill="#fff" />}
                    {on && <rect x={x - 1} y={y - 1} width={cw} height={ch} className="pick" />}
                  </g>
                )
              })}
            </g>
          )
        })}
        {map.durations.map((d, j) => (j % 4 === 3 || j === 0) && (
          <text key={d} x={L + j * cw + cw / 2 - 1} y={T + nr * ch + 15} textAnchor="middle">{num(d, 0)}</text>
        ))}
        <text x={L + (nd * cw) / 2} y={T + nr * ch + 34} textAnchor="middle">Fault duration in seconds</text>
      </svg>
      <figcaption>
        <span className="legend">
          {['safe', 'loud', 'silent'].map((v) => (
            <span key={v}>
              <svg width="16" height="16" aria-hidden="true">
                <rect width="16" height="16" rx="2" className={v === 'loud' ? '' : `fill-${v}`}
                  fill={v === 'loud' ? `url(#${id}-loud)` : undefined} />
                {v === 'silent' && <circle cx="8" cy="8" r="2.4" fill="#fff" />}
              </svg>
              {VERDICT[v].title}
            </span>
          ))}
        </span>
        <span className="readout">
          {cell
            ? `${VERDICT[cell.v].title}: ${label(pick.i)}, ${num(map.durations[pick.j], 1)} s, severity ${num(cell.s, 3)}`
            : 'Point at a cell to read it.'}
        </span>
      </figcaption>
    </figure>
  )
}
