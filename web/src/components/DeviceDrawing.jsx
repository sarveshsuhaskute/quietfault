import { indexAt, num } from '../util.js'

const clamp = (v, a, b) => Math.max(a, Math.min(b, v))

/** What the device looks like at time t, drawn from the recorded true state. */
export default function DeviceDrawing({ device, info, time }) {
  const s = info.series
  const k = indexAt(s.t, time)
  const state = Object.fromEntries(Object.entries(s.states).map(([n, v]) => [n, v[k]]))
  const on = device.actuators.map((a) => s.actuators[a.name][k] > 0)
  const sensor = device.sensors[0]
  const view = {
    value: s.sensors[sensor.name].true[k], reading: s.sensors[sensor.name].reading[k], alarm: s.alarm[k] > 0,
    on, state, phase: (time * 3) % 24, sensors: s.sensors, k, device,
  }
  const Draw = { tank: Tank, incubator: Incubator, fridge: Fridge, irrigation: Irrigation, stc1000: Chamber }[device.name] ?? Gauge
  const hazard = info.markers.find((m) => m.kind === 'hazard')
  return (
    <div className="drawing">
      <svg viewBox="0 0 320 260" role="img" aria-label={`${device.title} at ${num(time)} seconds`}>
        <Draw {...view} />
        <g transform="translate(238 20)">
          <circle r="8" className={view.alarm ? 'lamp on' : 'lamp'} /><text x="14" y="4">{view.alarm ? 'Alarm on' : 'Alarm off'}</text>
        </g>
      </svg>
      <dl>
        <div><dt>True value</dt><dd>{num(view.value)} {sensor.unit}</dd></div>
        <div><dt>Firmware reads</dt><dd>{num(view.reading)} {sensor.unit}</dd></div>
        <div><dt>{device.actuators[0].title}</dt><dd>{on[0] ? 'On' : 'Off'}</dd></div>
        <div><dt>Firmware state</dt><dd>{device.fw_states[s.fw_state[k]]}</dd></div>
        <div><dt>Danger</dt><dd>{hazard && time >= hazard.t ? hazard.label : 'None so far'}</dd></div>
      </dl>
    </div>
  )
}

const Flow = ({ d, phase, on }) => (
  <><path d={d} className="pipe" />{on && <path d={d} className="flow" style={{ strokeDashoffset: -phase }} />}</>
)

function Level({ x, y, w, h, share, cls = 'water' }) {
  const fill = clamp(share, 0, 1) * h
  return <rect x={x} y={y + h - fill} width={w} height={fill} className={cls} />
}

function ReadMark({ x, y, h, share, w }) {
  const yy = y + h - clamp(share, 0, 1) * h
  return <g className="readmark"><line x1={x} x2={x + w} y1={yy} y2={yy} /><text x={x + w + 6} y={yy + 4}>reading</text></g>
}

function Tank({ value, reading, state, on, phase }) {
  return (
    <>
      <Level x={110} y={50} w={110} h={100} share={value / 100} />
      <path d="M110 50V150H220V50" className="wall" />
      <ReadMark x={110} y={50} h={100} w={110} share={reading / 100} />
      {value > 100 && <path d="M112 50C104 70 104 100 102 150M218 50C226 70 226 100 228 150" className="spill" />}
      <Level x={60} y={205} w={160} h={40} share={state.sump / 100} />
      <path d="M60 205V245H220V205" className="wall" /><text x="140" y="256" textAnchor="middle" className="small">sump</text>
      <Flow d="M80 215V30H130V48" phase={phase} on={on[0] && state.sump > 0.3} />
      <circle cx="80" cy="180" r="13" className={on[0] ? 'motor on' : 'motor'} /><text x="60" y="184" textAnchor="end">pump</text>
      <circle cx="205" cy={state.float_closed ? 58 : 66} r="5" className={state.float_closed ? 'float on' : 'float'} />
    </>
  )
}

function Thermo({ x, y, h, value, reading, lo, hi }) {
  return (
    <>
      <rect x={x} y={y} width="14" height={h} rx="7" className="glass" />
      <Level x={x + 4} y={y + 4} w={6} h={h - 8} share={(value - lo) / (hi - lo)} cls="hot" />
      <ReadMark x={x - 3} y={y + 4} h={h - 8} w={20} share={(reading - lo) / (hi - lo)} />
    </>
  )
}

function Incubator({ value, reading, on, phase }) {
  return (
    <>
      <path d="M60 170V95Q60 60 95 60H195Q230 60 230 95V170Z" className="wall thin" />
      <rect x="50" y="170" width="190" height="50" rx="6" className="body" />
      <ellipse cx="135" cy="155" rx="42" ry="10" className="soft" /><circle cx="105" cy="143" r="11" className="soft" />
      <path d="M118 150Q140 128 172 152Z" className="soft" />
      <path d="M75 195q8 -10 16 0t16 0t16 0t16 0" className={on[0] ? 'heater on' : 'heater'} />
      <g transform={`translate(205 195) rotate(${on[1] ? phase * 30 : 0})`} className={on[1] ? 'fan on' : 'fan'}>
        <path d="M0 0L0 -13M0 0L11 7M0 0L-11 7" /></g>
      <text x="107" y="215" textAnchor="middle" className="small">heater</text><text x="205" y="216" textAnchor="middle" className="small">fan</text>
      <Thermo x={200} y={75} h={80} value={value} reading={reading} lo={30} hi={42} />
    </>
  )
}

function Fridge({ value, reading, state, on, sensors, k }) {
  const open = sensors.door.true[k] > 0.5
  return (
    <>
      <rect x="80" y="45" width="130" height="180" rx="8" className="body" />
      <rect x="90" y="55" width="110" height="130" className="inside" />
      {[95, 135, 175].map((y) => <line key={y} x1="90" x2="200" y1={y} y2={y} className="shelf" />)}
      {[100, 118, 136].map((x) => <rect key={x} x={x} y="77" width="11" height="18" rx="2" className="vial" />)}
      {[100, 118].map((x) => <rect key={x} x={x} y="117" width="11" height="18" rx="2" className="vial" />)}
      {open ? <path d="M210 45L262 62V212L210 225" className="wall thin" /> : <rect x="80" y="45" width="130" height="180" rx="8" className="wall thin" />}
      <text x="268" y="140" className="small">{open ? 'door open' : ''}</text>
      <circle cx="145" cy="205" r="11" className={on[0] ? 'motor on' : 'motor'} /><text x="72" y="209" textAnchor="end">compressor</text>
      <text x="145" y="170" textAnchor="middle" className="small">medicine {num(state.medicine)} °C</text>
      <Thermo x={180} y={62} h={95} value={value} reading={reading} lo={-8} hi={18} />
    </>
  )
}

function Irrigation({ value, reading, on, phase, state }) {
  const sad = value < 22 || value > 88
  return (
    <>
      <Level x={70} y={150} w={180} h={80} share={value / 100} cls="moist" />
      <path d="M70 150V230H250V150" className="wall" />
      <ReadMark x={70} y={150} h={80} w={180} share={reading / 100} />
      {state.surface > 0.3 && <rect x="70" y="146" width="180" height="4" className="water" />}
      {[110, 160, 210].map((x) => (
        <path key={x} className={sad ? 'plant sad' : 'plant'}
          d={sad ? `M${x} 150V120Q${x} 105 ${x + 16} 118M${x} 130Q${x - 12} 122 ${x - 16} 136`
            : `M${x} 150V105M${x} 125Q${x + 16} 122 ${x + 18} 106M${x} 132Q${x - 16} 130 ${x - 18} 113`} />))}
      <Flow d="M20 70H200V88" phase={phase} on={on[0]} />
      <path d="M100 58L124 82V58L100 82Z" className={on[0] ? 'motor on' : 'motor'} /><text x="112" y="48" textAnchor="middle">valve</text>
    </>
  )
}

function Chamber({ value, reading, state, on }) {
  return (
    <>
      <rect x="80" y="45" width="150" height="180" rx="8" className="body" />
      <rect x="90" y="55" width="130" height="135" className="inside" />
      <path d="M108 185V110Q108 98 122 96V84H138V96Q152 98 152 110V185Z" className="wall thin" />
      <rect x="110" y="118" width="40" height="66" className="beer" />
      <text x="130" y="156" textAnchor="middle" className="small">{num(state.beer)} °C</text>
      <Thermo x={158} y={62} h={95} value={value} reading={reading} lo={0} hi={40} />
      <circle cx="115" cy="208" r="9" className={on[0] ? 'cooler on' : 'motor'} /><text x="72" y="212" textAnchor="end">cooling</text>
      <circle cx="195" cy="208" r="9" className={on[1] ? 'warmer on' : 'motor'} /><text x="238" y="212">heating</text>
    </>
  )
}

/** Used for any device that has no drawing of its own. */
function Gauge({ value, reading, device }) {
  const s = device.sensors[0]
  return <Thermo x={150} y={40} h={190} value={value} reading={reading} lo={s.lo} hi={s.hi} />
}
