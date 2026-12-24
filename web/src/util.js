export const VERDICT = {
  safe: { title: 'Safe', text: 'No hazard happened.' },
  loud: { title: 'Loud', text: 'The hazard happened, but a warning was given.' },
  silent: { title: 'Silent', text: 'The hazard happened and nobody was warned in time.' },
}

export const num = (v, d = 1) => {
  const r = Number(v.toFixed(d))
  return r.toLocaleString('en-US')
}

export function ticks(lo, hi, count = 5) {
  const raw = (hi - lo) / count || 1
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw)
  const out = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step) out.push(Number(v.toPrecision(10)))
  return out
}

/** Index of the last sample at or before time t. */
export function indexAt(times, t) {
  let a = 0
  let b = times.length - 1
  while (a < b) {
    const m = (a + b + 1) >> 1
    if (times[m] <= t) a = m
    else b = m - 1
  }
  return a
}

export const typeOf = (device, sensor, type) =>
  device.sensors.find((s) => s.name === sensor)?.types.find((t) => t.type === type)

export function paramText(info, value) {
  if (!info || info.param_title === null) return ''
  if (info.choices) return info.choices[value >= 0.5 ? 1 : 0]
  return `${num(info.shift + value * info.scale, 2)} ${info.unit}`
}
