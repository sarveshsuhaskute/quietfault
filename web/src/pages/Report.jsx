import { useState } from 'react'
import { api, follow } from '../api.js'
import { Problem, Progress, Tile } from '../components/ui.jsx'
import { num } from '../util.js'

export default function Report({ info, result, load }) {
  const [job, setJob] = useState(null)
  const [error, setError] = useState('')
  const c = result.confirm
  const s = result.search
  const confirm = async () => {
    setError('')
    setJob({ share: 0, stage: 'starting' })
    try {
      const { job: n } = await api.confirm(result.id)
      await load(await follow(n, setJob))
    } catch (e) { setError(e.message) }
    setJob(null)
  }
  const items = c?.done ? ['original', 'fixed'].flatMap((p) => (c[p]?.items ?? []).map((i) => ({ ...i, part: p }))) : []
  return (
    <>
      <h1>Report</h1>
      <section className="panel">
        <div className="row">
          <a className="button primary" href={`/api/report/${result.id}.html?download=true`}>Download HTML</a>
          <a className="button" href={`/api/report/${result.id}.json`}>Download JSON</a>
          <a className="button" href={`/api/report/${result.id}.html`} target="_blank" rel="noreferrer">Open the report</a>
        </div>
        <div className="tiles">
          <Tile label="Runs" value={num(s.runs, 0)} sub={`on a grid of ${num(s.grid_size, 0)} faults`} />
          <Tile label="Silent failures" value={num(s.counts.silent, 0)} sub={`${s.region_count} separate regions`} />
          <Tile label="False alarms, shipped firmware" value={`${result.false_alarms.alarms} of ${result.false_alarms.runs}`} sub="healthy runs" />
        </div>
      </section>
      <section className="panel">
        <h2>Confirmation on real AVR machine code</h2>
        <p>The same firmware source is compiled for the ATmega328P and run in the simavr simulator, wired to the same
          physical model. Both backends should give the same result.</p>
        {info.confirm_missing ? <p className="problem">Not available: {info.confirm_missing}</p>
          : <button className="primary" disabled={!!job} onClick={confirm}>{c?.done ? 'Run again' : 'Run on simavr'}</button>}
        <Progress job={job} /><Problem text={error} />
        {!c && !job && <p>Not done yet for this result.</p>}
        {c && !c.done && <p className="problem">Not done: {c.reason}</p>}
        {c?.done && (
          <>
            <p className="verdictbox">Backends agree on {c.agreed} of {c.total} runs. The firmware uses {num(c.original.flash_bytes, 0)} bytes
              of flash and {c.original.ram_bytes} bytes of RAM.</p>
            <div className="scroll"><table>
              <thead><tr><th>Firmware</th><th>Scenario</th><th>Fault</th><th>Native</th><th>AVR</th><th>Agree</th></tr></thead>
              <tbody>{items.map((i, k) => (
                <tr key={k}><td>{i.part === 'fixed' ? 'With the fix' : 'Shipped'}</td><td>{i.scenario}</td>
                  <td>{i.faults[0]?.type.replace('_', ' ') ?? 'healthy'}</td>
                  <td>{i.native.verdict}{i.native.hazard_s >= 0 && `, ${num(i.native.hazard_s)} s`}</td>
                  <td>{i.avr.verdict}{i.avr.hazard_s >= 0 && `, ${num(i.avr.hazard_s)} s`}</td>
                  <td>{i.agree ? 'Yes. ' : 'No. '}{i.note}</td></tr>))}</tbody>
            </table></div>
          </>)}
      </section>
    </>
  )
}
