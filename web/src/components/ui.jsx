import { VERDICT } from '../util.js'

export const Verdict = ({ v }) => (
  <span className={`verdict ${v}`}><span className="mark" aria-hidden="true" />{VERDICT[v].title}</span>
)

export const Problem = ({ text }) => (text ? <p className="problem" role="alert">{text}</p> : null)

export function Tile({ label, value, sub }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

export function Field({ label, children, hint }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}

export function Progress({ job }) {
  if (!job) return null
  return (
    <div className="progress" role="status">
      <progress max="1" value={job.share} />
      <span>{Math.round(job.share * 100)} % · {job.stage}</span>
    </div>
  )
}

export const Empty = ({ go }) => (
  <div className="panel empty">
    <h2>No result selected</h2>
    <p>Run a search first, or open an earlier result.</p>
    <button className="primary" onClick={() => go('home')}>Go to Home</button>
  </div>
)
