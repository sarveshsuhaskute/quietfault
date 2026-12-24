import Explanation from '../components/Explanation.jsx'
import Replay from '../components/Replay.jsx'
import { Field } from '../components/ui.jsx'
import { num } from '../util.js'

export default function ReplayPage({ result, device, pick, setPick }) {
  if (!result.findings.length) return <div className="panel"><h1>Replay</h1><p>This result has no silent failure to replay.</p></div>
  const f = result.findings[Math.min(pick, result.findings.length - 1)]
  return (
    <>
      <h1>Replay</h1>
      <section className="panel">
        <Field label="Silent failure"><select value={pick} onChange={(e) => setPick(Number(e.target.value))}>
          {result.findings.map((x, i) => <option key={i} value={i}>{i + 1}. {x.text[0]} (severity {num(x.severity, 3)})</option>)}
        </select></Field>
        <p>Scenario: {f.scenario_title}. Silent with {f.reproduction.silent} of {f.reproduction.seeds} noise seeds.</p>
        <Replay info={f.explain} device={device} />
      </section>
      <section className="panel"><h2>What happened</h2><Explanation info={f.explain} device={device} /></section>
    </>
  )
}
