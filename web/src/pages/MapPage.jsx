import { useEffect, useState } from 'react'
import { api } from '../api.js'
import MapChart from '../components/MapChart.jsx'
import { Field, Problem } from '../components/ui.jsx'
import { num } from '../util.js'

export default function MapPage({ result, device }) {
  const best = result.findings[0]?.faults[0]
  const [scenario, setScenario] = useState(result.findings[0]?.scenario ?? device.scenarios[0].name)
  const [kind, setKind] = useState(best ? `${best.sensor}/${best.type}` : `${device.sensors[0].name}/offset`)
  const [start, setStart] = useState(best?.start_s ?? 0)
  const [map, setMap] = useState(null)
  const [chosen, setChosen] = useState(null)
  const [error, setError] = useState('')
  const [sensor, type] = kind.split('/')
  const length = device.scenarios.find((s) => s.name === scenario).length_s

  useEffect(() => {
    let live = true
    const id = setTimeout(() => {
      api.map({ device: device.name, scenario, sensor, type, start_s: start, guards: result.guards, seed: result.seed })
        .then((m) => { if (live) { setMap(m); setChosen(null); setError('') } })
        .catch((e) => live && setError(e.message))
    }, 200)
    return () => { live = false; clearTimeout(id) }
  }, [scenario, kind, start])

  const choose = (k) => {
    setKind(k)
    const f = result.findings.find((x) => `${x.faults[0].sensor}/${x.faults[0].type}` === k)
    if (f) { setScenario(f.scenario); setStart(f.faults[0].start_s) }
  }

  return (
    <>
      <h1>Fault map</h1>
      <p className="lead">Every cell is one simulation run. A bigger fault is not always worse: a large one may trigger the
        alarm while a small one stays silent.</p>
      <section className="panel">
        <div className="row">
          <Field label="Fault type"><select value={kind} onChange={(e) => choose(e.target.value)}>
            {device.sensors.map((s) => (
              <optgroup key={s.name} label={s.title}>{s.types.map((t) => (
                <option key={t.type} value={`${s.name}/${t.type}`}>{t.title}</option>))}</optgroup>))}</select></Field>
          <Field label="Scenario"><select value={scenario} onChange={(e) => setScenario(e.target.value)}>
            {device.scenarios.map((s) => <option key={s.name} value={s.name}>{s.title}</option>)}</select></Field>
          {map && !map.by_start && (
            <Field label={`Fault starts at ${num(start, 0)} s`}><input type="range" min="0" max={length * 0.95}
              step={device.start_step_s} value={start} onChange={(e) => setStart(Number(e.target.value))} /></Field>)}
        </div>
        <Problem text={error} />
        {map && (
          <>
            <h2>{map.row_title} against duration</h2>
            {map.by_start && <p>This fault type has no size, so the map shows when the fault starts instead.</p>}
            <MapChart map={map} chosen={chosen} onPick={setChosen} />
          </>)}
      </section>
      <Tradeoff result={result} device={device} />
    </>
  )
}

/** Duration against magnitude of the silent faults no other one beats. */
function Tradeoff({ result, device }) {
  const pts = result.search.tradeoff
  if (!pts.length) return null
  return (
    <section className="panel">
      <h2>Trade-off between size and duration</h2>
      <p>No silent fault that was found is both weaker and shorter than one of these. The size is the largest reading error,
        as a share of the sensor range.</p>
      <div className="scroll"><table>
        <thead><tr><th>Fault</th><th>Duration</th><th>Size</th><th>Severity</th></tr></thead>
        <tbody>{pts.map((p, i) => (
          <tr key={i}><td>{p.text}</td><td><Bar v={p.duration_s / device.max_duration_s} text={`${num(p.duration_s, 0)} s`} /></td>
            <td><Bar v={p.magnitude} text={`${num(p.magnitude * 100)} %`} /></td><td className="n">{num(p.severity, 3)}</td></tr>))}</tbody>
      </table></div>
    </section>
  )
}

const Bar = ({ v, text }) => <span className="bar"><i style={{ width: `${Math.min(100, v * 100)}%` }} /><b>{text}</b></span>
