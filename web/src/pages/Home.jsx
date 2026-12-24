import { useEffect, useState } from 'react'
import { api, follow } from '../api.js'
import { Field, Problem, Progress, Tile } from '../components/ui.jsx'
import { num } from '../util.js'

export default function Home({ info, result, go, load, setPick }) {
  const [name, setName] = useState(result?.device ?? 'tank')
  const [scenario, setScenario] = useState('')
  const [runs, setRuns] = useState(info.default_runs)
  const [seed, setSeed] = useState(1)
  const [job, setJob] = useState(null)
  const [error, setError] = useState('')
  const [old, setOld] = useState([])
  const device = info.devices.find((d) => d.name === name)
  const refresh = () => api.results().then(setOld).catch(() => {})
  useEffect(() => { refresh() }, [])

  const start = async () => {
    setError('')
    setJob({ share: 0, stage: 'starting' })
    try {
      const { job: n } = await api.search({ device: name, scenario: scenario || null, runs: Number(runs), seed: Number(seed) })
      const rid = await follow(n, setJob)
      await load(rid)
      setPick(0)
      refresh()
      go('home', rid)
    } catch (e) { setError(e.message) }
    setJob(null)
  }

  return (
    <>
      <h1>Find the smallest fault that nobody notices</h1>
      <p className="lead">QuietFault breaks the simulated sensors of a small device in many ways and looks for the smallest
        fault that is dangerous without any warning. Then it tests which safety check would have caught it.</p>
      <section className="panel">
        <h2>1. Choose a device</h2>
        <div className="cards" role="radiogroup" aria-label="Device">
          {info.devices.map((d) => (
            <button key={d.name} role="radio" aria-checked={d.name === name} className="card"
              onClick={() => { setName(d.name); setScenario('') }}><b>{d.title}</b><span>{d.summary}</span></button>))}
        </div>
        <h2>2. Start a search</h2>
        <div className="row">
          <Field label="Scenario"><select value={scenario} onChange={(e) => setScenario(e.target.value)}>
            <option value="">All scenarios</option>
            {device.scenarios.map((s) => <option key={s.name} value={s.name}>{s.title}</option>)}</select></Field>
          <Field label="Simulation runs"><input type="number" min="100" max="50000" step="100" value={runs}
            onChange={(e) => setRuns(e.target.value)} /></Field>
          <Field label="Random seed"><input type="number" min="0" value={seed} onChange={(e) => setSeed(e.target.value)} /></Field>
          <button className="primary big" disabled={!!job} onClick={start}>{job ? 'Searching' : 'Start search'}</button>
        </div>
        <Progress job={job} />
        <Problem text={error} />
      </section>

      {result && <Summary result={result} go={go} />}

      {old.length > 0 && (
        <section className="panel">
          <h2>Earlier results</h2>
          <div className="scroll"><table>
            <thead><tr><th>Result</th><th>Device</th><th>Checks in firmware</th><th>Smallest silent fault found</th><th>Severity</th></tr></thead>
            <tbody>{old.map((r) => (
              <tr key={r.id}><td><a href={`#/home/${r.id}`}>{r.id}</a></td><td>{r.device_title}</td><td>{r.guards_label}</td>
                <td>{r.best ?? 'None found'}</td><td className="n">{r.severity === null ? '' : num(r.severity, 3)}</td></tr>))}</tbody>
          </table></div>
        </section>)}
    </>
  )
}

function Summary({ result, go }) {
  const { search, findings, fix } = result
  const f = findings[0]
  const c = search.counts
  return (
    <section className="panel">
      <h2>Result for {result.device_title}</h2>
      {search.bugs.map((b) => (
        <p key={b.scenario} className="problem"><b>Firmware bug:</b> {b.hazard} in scenario {b.scenario} without any fault.</p>))}
      {!f ? <p>No silent failure was found in {num(search.runs, 0)} runs.</p> : (
        <>
          <p className="headline">{f.text[0]}</p>
          <ol className="chain">{f.explain.chain.slice(1).map((x, i) => <li key={i}>{x}</li>)}</ol>
          <div className="tiles">
            <Tile label={`Severity, ${search.wording}`} value={num(f.severity, 3)} sub="0 is nothing, 1 is the worst fault allowed" />
            <Tile label="Silent failures" value={num(c.silent, 0)} sub={`of ${num(search.runs, 0)} runs; ${num(c.loud, 0)} loud, ${num(c.safe, 0)} safe`} />
            <Tile label="Reproduces with other noise" value={`${f.reproduction.silent} of ${f.reproduction.seeds}`}
              sub={f.robust && !f.robust.same ? `Smallest robust one: severity ${num(f.robust.severity, 3)}` : 'noise seeds'} />
          </div>
          <p className="verdictbox">{f.guards?.text}{fix?.change ? ` ${fix.change.text}` : ''}</p>
          <div className="row">
            <button className="primary" onClick={() => go('replay')}>Watch the replay</button>
            <button onClick={() => go('map')}>Open the fault map</button>
            <button onClick={() => go('fix')}>See the fix</button>
          </div>
        </>)}
    </section>
  )
}
