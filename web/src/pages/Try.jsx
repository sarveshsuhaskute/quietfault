import { useEffect, useState } from 'react'
import { api } from '../api.js'
import Explanation from '../components/Explanation.jsx'
import Replay from '../components/Replay.jsx'
import { Field, Problem, Verdict } from '../components/ui.jsx'
import { num, paramText, typeOf } from '../util.js'

export default function Try({ info, result }) {
  const [name, setName] = useState(result?.device ?? 'tank')
  const device = info.devices.find((d) => d.name === name)
  return (
    <>
      <h1>Try it yourself</h1>
      <p className="lead">Build a fault with the sliders and see at once what the device does.</p>
      <Bench key={name} info={info} device={device} setName={setName} />
    </>
  )
}

function Bench({ info, device, setName }) {
  const [scenario, setScenario] = useState(device.scenarios[0].name)
  const length = device.scenarios.find((s) => s.name === scenario).length_s
  const [kind, setKind] = useState(`${device.sensors[0].name}/stuck_last`)
  const [start, setStart] = useState(Math.round(length * 0.25))
  const [duration, setDuration] = useState(Math.round(device.max_duration_s * 0.3))
  const [param, setParam] = useState(0)
  const [out, setOut] = useState(null)
  const [error, setError] = useState('')
  const [sensor, type] = kind.split('/')
  const t = typeOf(device, sensor, type)

  useEffect(() => {
    let live = true
    const id = setTimeout(() => {
      api.tryFault({ device: device.name, scenario, faults: [{ type, sensor, start_s: start, duration_s: duration, param }] })
        .then((r) => { if (live) { setOut(r); setError('') } })
        .catch((e) => live && setError(e.message))
    }, 150)
    return () => { live = false; clearTimeout(id) }
  }, [scenario, kind, start, duration, param])

  return (
    <>
      <section className="panel">
        <div className="row">
          <Field label="Device"><select value={device.name} onChange={(e) => setName(e.target.value)}>
            {info.devices.map((d) => <option key={d.name} value={d.name}>{d.title}</option>)}</select></Field>
          <Field label="Scenario"><select value={scenario} onChange={(e) => setScenario(e.target.value)}>
            {device.scenarios.map((s) => <option key={s.name} value={s.name}>{s.title}</option>)}</select></Field>
          <Field label="Fault"><select value={kind} onChange={(e) => {
            const [s, k] = e.target.value.split('/')
            setKind(e.target.value)
            setParam(typeOf(device, s, k).default)
          }}>{device.sensors.map((s) => (
              <optgroup key={s.name} label={s.title}>{s.types.map((x) => (
                <option key={x.type} value={`${s.name}/${x.type}`}>{x.title}</option>))}</optgroup>))}</select></Field>
        </div>
        <div className="row sliders">
          <Field label={`Starts at ${num(start, 0)} s`}><input type="range" min="0" max={length} step={device.dt_s}
            value={start} onChange={(e) => setStart(Number(e.target.value))} /></Field>
          <Field label={`Lasts ${num(duration, 0)} s`}><input type="range" min="0" max={Math.min(length, device.max_duration_s)}
            step={device.dt_s} value={duration} onChange={(e) => setDuration(Number(e.target.value))} /></Field>
          {t.param_title && <Field label={`${t.param_title}: ${paramText(t, param)}`}><input type="range" min={t.min} max={t.max}
            step={t.step} value={param} onChange={(e) => setParam(Number(e.target.value))} /></Field>}
        </div>
        <Problem text={error} />
        {out && (
          <p className="outcome"><Verdict v={out.verdict} /> {out.hazard ? `${out.hazard.title} at ${num(out.hazard.t, 0)} s.` : 'No hazard.'}{' '}
            {out.warning ? `Warning at ${num(out.warning.t, 0)} s.` : 'No warning.'} Severity {num(out.severity, 3)}.</p>)}
        {out?.firmware_bug && <p className="problem">This scenario is dangerous even without a fault, so this is an ordinary firmware bug.</p>}
      </section>
      {out && <section className="panel"><Replay info={out} device={device} /></section>}
      {out && <section className="panel"><h2>What happened</h2><Explanation info={out} device={device} /></section>}
    </>
  )
}
