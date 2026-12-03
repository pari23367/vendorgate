const j = async (r) => {
  if (!r.ok) throw new Error((await r.text()) || r.statusText)
  return r.json()
}
export const api = {
  meta: () => fetch('/api/meta').then(j),
  samples: () => fetch('/api/samples').then(j),
  runs: () => fetch('/api/runs').then(j),
  run: (id) => fetch(`/api/runs/${id}`).then(j),
  reference: () => fetch('/api/reference').then(j),
  sendEmail: (id) => fetch(`/api/runs/${id}/send`, { method: 'POST' }).then(j),
  sampleFile: async (sid, slot, name) => {
    const b = await fetch(`/api/samples/${sid}/${slot}`).then((r) => r.blob())
    return new File([b], name, { type: 'application/pdf' })
  },
  runFile: async (rid, slot) => {
    const r = await fetch(`/api/runs/${rid}/files/${slot}`)
    if (!r.ok) return null
    const name = (r.headers.get('content-disposition') || '').match(/filename="?([^"]+)/)?.[1] || `${slot}.pdf`
    const b = await r.blob()
    return new File([b], name.replace(/^.*?__/, ''), { type: b.type })
  },
  submit: (form, files, source, parentId) => {
    const fd = new FormData()
    fd.append('submission', JSON.stringify(form))
    fd.append('source', source)
    if (parentId) fd.append('parent_id', parentId)
    Object.entries(files).forEach(([slot, f]) => f && fd.append(slot, f))
    return fetch('/api/runs', { method: 'POST', body: fd }).then(j)
  },
}
