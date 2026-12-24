import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { Empty, Problem } from './components/ui.jsx'
import Fix from './pages/Fix.jsx'
import Home from './pages/Home.jsx'
import MapPage from './pages/MapPage.jsx'
import ReplayPage from './pages/ReplayPage.jsx'
import Report from './pages/Report.jsx'
import Try from './pages/Try.jsx'

const PAGES = { home: 'Home', map: 'Fault map', replay: 'Replay', try: 'Try it yourself', fix: 'Fix', report: 'Report' }
const fromHash = () => {
  const [page, id] = window.location.hash.replace(/^#\/?/, '').split('/')
  return { page: PAGES[page] ? page : 'home', id }
}

export default function App() {
  const [info, setInfo] = useState(null)
  const [error, setError] = useState('')
  const [{ page, id }, setPlace] = useState(fromHash())
  const [result, setResult] = useState(null)
  const [pick, setPick] = useState(0)

  useEffect(() => {
    api.info().then(setInfo).catch(() => setError('The QuietFault server does not answer. Start it with: quietfault dashboard'))
    const on = () => setPlace(fromHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])

  const load = useCallback((rid) => api.result(rid).then((r) => { setResult(r); return r }), [])
  useEffect(() => {
    if (id && id !== result?.id) load(id).then(() => setPick(0)).catch((e) => setError(e.message))
  }, [id])
  useEffect(() => { // open the newest result on a fresh start
    if (!id) api.results().then((l) => l[0] && load(l[0].id)).catch(() => {})
  }, [])

  const go = (p, rid = result?.id) => { window.location.hash = rid ? `/${p}/${rid}` : `/${p}` }
  if (!info) return <main><Problem text={error} />{!error && <p>Loading</p>}</main>

  const device = result && info.devices.find((d) => d.name === result.device)
  const props = { info, result, device, go, load, pick, setPick }
  const needs = ['map', 'replay', 'fix', 'report'].includes(page)
  const View = { home: Home, map: MapPage, replay: ReplayPage, try: Try, fix: Fix, report: Report }[page]
  return (
    <>
      <header>
        <a className="brand" href="#/home"><img src="/icon.svg" alt="" width="28" height="28" />QuietFault</a>
        <nav aria-label="Pages">{Object.entries(PAGES).map(([k, v]) => (
          <a key={k} href={result ? `#/${k}/${result.id}` : `#/${k}`} aria-current={k === page ? 'page' : undefined}>{v}</a>))}</nav>
      </header>
      <main>
        <Problem text={error} />
        {needs && result && <p className="context">{result.device_title} · result {result.id} · checks in firmware: {result.guards_label}</p>}
        {needs && !result ? <Empty go={go} /> : <View key={needs ? result.id : page} {...props} />}
      </main>
      <footer>{info.disclaimer}</footer>
    </>
  )
}
