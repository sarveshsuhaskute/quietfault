import { useEffect, useState } from 'react'
import { api } from '../api.js'
import MapChart from '../components/MapChart.jsx'
import { Field, Problem, Verdict } from '../components/ui.jsx'
import { num } from '../util.js'

export default function Fix({ result, device, pick, setPick }) {
  const n = Math.min(pick, Math.max(0, result.findings.length - 1))
  if (!result.findings.length) return <div className="panel"><h1>Fix</h1><p>This result has no silent failure to fix.</p></div>
  return (
    <>
      <h1>Fix</h1>
      <p className="lead">Switch safety checks on and off. The map on the right is simulated again with the new firmware.</p>
      <Bench key={n} result={result} device={device} n={n} setPick={setPick} />
    </>
  )
}

const count = (map) => map.cells.flat().filter((c) => c.v === 'silent').length

function Bench({ result, device, n, setPick }) {
  const f = result.findings[n]
  const fault = f.faults[0]
  const shipped = result.guards
  const [guards, setGuards] = useState(() => ({ ...shipped,
    ...Object.fromEntries((f.guards?.recommended ?? []).map((g) => [g, {}])) }))
  const [before, setBefore] = useState(null)
  const [after, setAfter] = useState(null)
  const [verdict, setVerdict] = useState(null)
  const [alarms, setAlarms] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const ask = (g) => api.map({ device: device.name, scenario: f.scenario, sensor: fault.sensor, type: fault.type,
    start_s: fault.start_s, guards: g, seed: result.seed })

  useEffect(() => { ask(shipped).then(setBefore).catch((e) => setError(e.message)) }, [])
  useEffect(() => {
    let live = true
    setBusy(true)
    Promise.all([ask(guards), api.falseAlarms({ device: device.name, guards }),
      api.tryFault({ device: device.name, scenario: f.scenario, faults: f.faults, guards, seed: result.seed })])
      .then(([m, a, t]) => { if (live) { setAfter(m); setAlarms(a); setVerdict(t); setError('') } })
      .catch((e) => live && setError(e.message)).finally(() => live && setBusy(false))
    return () => { live = false }
  }, [guards])

  const mode = (g) => (!(g in guards) ? 'off' : Object.keys(guards[g]).length ? 'shipped' : 'on')
  const set = (g, m) => setGuards((old) => {
    const next = { ...old }
    if (m === 'off') delete next[g]
    else next[g] = m === 'shipped' ? shipped[g] : {}
    return next
  })
  const rows = f.guards?.rows ?? []
  const fix = result.fix

  return (
    <>
      <section className="panel">
        <Field label="Silent failure"><select value={n} onChange={(e) => setPick(Number(e.target.value))}>
          {result.findings.map((x, i) => <option key={i} value={i}>{i + 1}. {x.text[0]}</option>)}</select></Field>
        <p className="verdictbox">{f.guards?.text}</p>
        <div className="guards">
          {device.guards.map((g) => {
            const loose = shipped[g.name] && Object.keys(shipped[g.name]).length > 0
            return (
              <div key={g.name} className="guard"><b>{g.title}</b>
                <span className="seg" role="group" aria-label={g.title}>
                  <button aria-pressed={mode(g.name) === 'off'} onClick={() => set(g.name, 'off')}>Off</button>
                  {loose && <button aria-pressed={mode(g.name) === 'shipped'} onClick={() => set(g.name, 'shipped')}>As shipped</button>}
                  <button aria-pressed={mode(g.name) === 'on'} onClick={() => set(g.name, 'on')}>{loose ? 'Tight' : 'On'}</button>
                </span></div>)
          })}
        </div>
        <Problem text={error} />
        {verdict && <p className="outcome" aria-busy={busy}>This fault is now: <Verdict v={verdict.verdict} />{' '}
          {verdict.warning ? `Warning at ${num(verdict.warning.t, 0)} s${verdict.warning.code_text ? ` (${verdict.warning.code_text})` : ''}.` : 'No warning.'}{' '}
          {alarms && `False alarms: ${alarms.alarms} of ${alarms.runs} healthy runs.`}</p>}
      </section>
      <div className="two">
        <section className="panel"><h2>Before</h2>{before && <><p>{count(before)} silent cells with the shipped firmware</p><MapChart map={before} id="b" /></>}</section>
        <section className="panel"><h2>After</h2>{after && <><p>{count(after)} silent cells with your checks</p><MapChart map={after} id="a" /></>}</section>
      </div>
      {fix?.search && (
        <section className="panel"><h2>Whole search repeated with: {fix.title}</h2>
          <p>{fix.change.text}</p>
          {fix.search.best && <p>Smallest silent fault now: {fix.search.best.text[0]}, scenario {fix.search.best.scenario_title}.</p>}
        </section>)}
      {rows.length > 0 && (
        <section className="panel"><h2>All tested checks</h2>
          <p>Each check was tested on this fault, on longer versions of it and under several noise seeds.</p>
          <div className="scroll"><table>
            <thead><tr><th>Check</th><th>Works</th><th>Runs no longer silent</th><th>False alarms</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.title} className={r.works ? '' : 'absent'}><td>{r.title}{r.tightened.length > 0 && ' (tighter limit)'}</td>
                <td>{r.works ? 'Yes' : 'No'}</td><td className="n">{r.fixed} of {r.tested}</td>
                <td className="n">{r.false_alarms.alarms} of {r.false_alarms.runs}</td></tr>))}</tbody>
          </table></div>
        </section>)}
    </>
  )
}
