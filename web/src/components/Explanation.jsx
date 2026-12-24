import { VERDICT, num } from '../util.js'
import { Verdict } from './ui.jsx'

export default function Explanation({ info, device }) {
  const unit = device.sensors[0].unit
  const w = info.wrong_decision
  return (
    <div className="explain">
      <p><Verdict v={info.verdict} /> {VERDICT[info.verdict].text}</p>
      {info.chain.length > 0 && <ol className="chain">{info.chain.map((c, i) => <li key={i}>{c}</li>)}</ol>}
      {w && <p><b>Wrong decision at {num(w.t)} s.</b> The firmware {w.text}. It read {num(w.reading)} {unit}, but the
        true value was {num(w.true_value)} {unit}. Firmware state: {w.fw_state}.</p>}
      {info.hazard && <p><b>Hazard at {num(info.hazard.t)} s.</b> {info.hazard.title}: {info.hazard.state}{' '}
        {info.hazard.above ? 'above' : 'below'} {info.hazard.limit} for {info.hazard.hold_s} s.</p>}
      {info.warning && <p><b>Warning at {num(info.warning.t)} s</b> by {info.warning.channel}
        {info.warning.code_text ? `: ${info.warning.code_text}` : ''}{info.warning.late ? '. This was too late to count.' : '.'}</p>}
      {info.checks.length > 0 && (
        <details open={info.verdict === 'silent'}>
          <summary>{info.verdict === 'silent' ? 'Why no check fired' : 'What each check measured'}</summary>
          <div className="scroll"><table>
            <thead><tr><th>Check</th><th>In this firmware</th><th>Measured in this run</th><th>Limit</th></tr></thead>
            <tbody>{info.checks.map((c) => (
              <tr key={c.title} className={c.present ? '' : 'absent'}>
                <td>{c.title}</td><td>{c.present ? 'Yes' : 'No'}</td><td>{c.measured || 'Not measured'}</td><td>{c.limit}</td>
              </tr>))}</tbody>
          </table></div>
        </details>)}
    </div>
  )
}
