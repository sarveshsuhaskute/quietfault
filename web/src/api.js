async function call(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = data.detail
    throw new Error(typeof d === 'string' ? d : 'The server refused these settings.')
  }
  return data
}

export const api = {
  info: () => call('/api/info'),
  results: () => call('/api/results'),
  result: (id) => call(`/api/results/${id}`),
  search: (body) => call('/api/search', body),
  confirm: (id) => call(`/api/results/${id}/confirm`, {}),
  tryFault: (body) => call('/api/try', body),
  map: (body) => call('/api/map', body),
  falseAlarms: (body) => call('/api/false-alarms', body),
}

/** Polls a background job until it ends. */
export async function follow(job, onProgress) {
  for (;;) {
    const j = await call(`/api/jobs/${job}`)
    onProgress?.(j)
    if (j.state === 'done') return j.result
    if (j.state === 'failed') throw new Error(j.error)
    await new Promise((r) => setTimeout(r, 300))
  }
}
