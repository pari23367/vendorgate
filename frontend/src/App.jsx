import { useEffect, useMemo, useRef, useState } from 'react'
import { BrowserRouter, Routes, Route, NavLink, Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from './api'

const SLOTS = [
  ['incorporation_certificate', 'Certificate of incorporation'],
  ['tax_certificate', 'Tax registration (GST / VAT / EIN)'],
  ['bank_proof', 'Bank proof (letter or cancelled cheque)'],
]
const EMPTY = {
  legal_name: '', entity_type: 'private_limited', country: 'IN', address: '', city: '', state: '', postal_code: '',
  tax_id: '', pan: '', contact_name: '', contact_email: '', contact_phone: '', category: '', annual_spend_inr: '',
  bank_account_holder: '', bank_account_number: '', bank_code: '',
}
function Mark({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" className="markSvg">
      <circle cx="32" cy="32" r="31" fill="var(--accent-soft)" />
      <g fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path d="M11 42 L25 30" stroke="#9cc0ff" strokeWidth="10" />
        <path d="M53 42 L39 30" stroke="var(--accent)" strokeWidth="10" />
        <path d="M23 29 L32 37 L41 29" stroke="var(--accent-deep)" strokeWidth="10" />
      </g>
    </svg>
  )
}

const OWNER = { vendor: 'Waiting on vendor', procurement: 'Procurement review', compliance: 'Compliance', none: '-' }
const ago = (t) => {
  const s = Math.floor(Date.now() / 1000 - t)
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return new Date(t * 1000).toLocaleDateString()
}
const secs = (ms) => (ms == null ? '' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

function Badge({ status, owner, big }) {
  if (!status) return <span className={`badge running ${big ? 'big' : ''}`}><i className="spin" />Running</span>
  return <span className={`badge ${status} ${big ? 'big' : ''}`}>{status}{owner && status === 'pending' ? ` · ${owner}` : ''}</span>
}

function Shell({ children, gemini }) {
  return (
    <div className="app">
      <header className="top">
        <Link to="/" className="brand"><Mark size={24} /> VendorGate<span className="sub">vendor onboarding</span></Link>
        <nav>
          <NavLink to="/" end>Home</NavLink>
          <NavLink to="/new">New submission</NavLink>
          <NavLink to="/runs">Runs</NavLink>
          <NavLink to="/reference">Rules &amp; reference</NavLink>
        </nav>
        <span className={`chip ${gemini ? 'on' : ''}`} title="Document extraction engine">{gemini ? 'Gemini on' : 'Rules + OCR mode'}</span>
      </header>
      <main>{children}</main>
    </div>
  )
}

/* ------------------------------------------------------------------ New submission */
function NewSubmission() {
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [samples, setSamples] = useState([])
  const [form, setForm] = useState(EMPTY)
  const [files, setFiles] = useState({})
  const [scenario, setScenario] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const parent = params.get('from')

  useEffect(() => { api.samples().then(setSamples) }, [])
  useEffect(() => {
    if (!parent) return
    api.run(parent).then(async (r) => {
      setForm({ ...EMPTY, ...r.form })
      const f = {}
      for (const [slot] of SLOTS) f[slot] = await api.runFile(parent, slot)
      setFiles(f); setScenario({ title: `Resubmission of ${r.vendor_name}` })
    })
  }, [parent])

  const load = async (s) => {
    setScenario(s); setForm({ ...EMPTY, ...s.form }); setErr('')
    const f = {}
    for (const [slot, name] of Object.entries(s.documents)) f[slot] = await api.sampleFile(s.id, slot, name)
    setFiles(f)
  }
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const src = parent ? `resubmission of ${parent}` : scenario?.id ? 'supplier portal' : 'manual entry'
      const { id } = await api.submit({ ...form, annual_spend_inr: Number(form.annual_spend_inr) || 0 }, files, src, parent)
      nav(`/runs/${id}`)
    } catch (x) { setErr(String(x.message || x)); setBusy(false) }
  }
  const F = ({ k, label, ph, w, type }) => (
    <label className={`field ${w || ''}`}><span>{label}</span>
      <input type={type || 'text'} value={form[k] ?? ''} onChange={set(k)} placeholder={ph} /></label>
  )

  return (
    <div className="split">
      <aside className="scenarios">
        <h3>Incoming submissions</h3>
        <p className="muted">Received through the supplier portal and waiting to be processed. Open one to review and run it, or enter a new vendor below.</p>
        {samples.map((s) => (
          <button key={s.id} className={`scenario ${scenario?.id === s.id ? 'active' : ''}`} onClick={() => load(s)}>
            <div className="row"><span className="cc">{s.form?.country}</span>
              <span className="muted small">{s.form?.category}</span></div>
            <strong>{s.title}</strong>
            <small>{s.blurb}</small>
            {s.fix && <a className="fixlink" href={`/api/fixes/${s.fix.file}`} download onClick={(e) => e.stopPropagation()} title={s.fix.hint}>↓ Corrected bank letter from vendor</a>}
          </button>
        ))}
        <button className="ghost" onClick={() => { setScenario(null); setForm(EMPTY); setFiles({}) }}>Clear form</button>
      </aside>

      <form className="card form" onSubmit={submit}>
        <div className="formhead">
          <div><h2>Vendor submission</h2>
            <p className="muted">{scenario ? `Reviewing: ${scenario.title}` : 'What a vendor would submit through the supplier portal.'}</p></div>
          <button className="primary" disabled={busy}>{busy ? 'Starting…' : 'Run onboarding →'}</button>
        </div>
        {err && <div className="error">{err}</div>}

        <fieldset><legend>Company</legend>
          <div className="grid">
            {F({ k: "legal_name", label: "Legal name", w: "w2" })}
            <label className="field"><span>Entity type</span>
              <select value={form.entity_type} onChange={set('entity_type')}>
                <option value="private_limited">Private limited</option><option value="public_limited">Public limited</option>
                <option value="llp">LLP</option><option value="partnership">Partnership</option><option value="proprietorship">Proprietorship</option>
              </select></label>
            <label className="field"><span>Country</span>
              <select value={form.country} onChange={set('country')}>
                <option value="IN">India</option><option value="GB">United Kingdom</option><option value="US">United States</option>
              </select></label>
            {F({ k: "address", label: "Address", w: "w2" })}{F({ k: "city", label: "City" })}{F({ k: "state", label: "State / region" })}
            {F({ k: "postal_code", label: "Postal code" })}{F({ k: "category", label: "Category" })}{F({ k: "annual_spend_inr", label: "Expected annual spend (₹)", type: "number" })}
          </div>
        </fieldset>
        <fieldset><legend>Tax</legend>
          <div className="grid">
            {F({ k: "tax_id", label: form.country === 'IN' ? 'GSTIN' : form.country === 'GB' ? 'VAT number' : 'EIN', w: "w2" })}
            {form.country === 'IN' && F({ k: "pan", label: "PAN" })}
          </div>
        </fieldset>
        <fieldset><legend>Bank</legend>
          <div className="grid">
            {F({ k: "bank_account_holder", label: "Account holder name", w: "w2" })}
            {F({ k: "bank_account_number", label: form.country === 'GB' ? 'IBAN' : 'Account number' })}
            {F({ k: "bank_code", label: form.country === 'IN' ? 'IFSC' : 'SWIFT / BIC' })}
          </div>
        </fieldset>
        <fieldset><legend>Contact</legend>
          <div className="grid">{F({ k: "contact_name", label: "Name" })}{F({ k: "contact_email", label: "Email", w: "w2" })}{F({ k: "contact_phone", label: "Phone" })}</div>
        </fieldset>
        <fieldset><legend>Documents</legend>
          <div className="docs">
            {SLOTS.map(([slot, label]) => (
              <label key={slot} className={`drop ${files[slot] ? 'has' : ''}`}>
                <span className="dl">{label}</span>
                <span className="fn">{files[slot] ? files[slot].name : 'Click to upload a PDF or image'}</span>
                {files[slot] && <span className="sz">{(files[slot].size / 1024).toFixed(0)} KB</span>}
                <input type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={(e) => setFiles({ ...files, [slot]: e.target.files[0] })} />
                {files[slot] && <button type="button" className="x" onClick={(e) => { e.preventDefault(); setFiles({ ...files, [slot]: null }) }}>remove</button>}
              </label>
            ))}
          </div>
        </fieldset>
      </form>
    </div>
  )
}

/* ------------------------------------------------------------------ Home */
function Landing() {
  const [stats, setStats] = useState(null)
  useEffect(() => { api.runs().then((d) => setStats(d.stats)).catch(() => {}) }, [])
  const done = stats ? stats.approved + stats.pending + stats.rejected : 0
  return (
    <div className="landing">
      <section className="hero">
        <Mark size={92} />
        <h1>Vendor onboarding, from submission to decision</h1>
        <p className="lede">A vendor sends a form and three documents. VendorGate reads them, validates them,
          cross-checks them against the form, screens for risk, and returns approved, pending or rejected,
          with every check visible and the reply to the vendor already drafted.</p>
        <div className="cta">
          <Link className="primary" to="/new">New submission &rarr;</Link>
          <Link className="ghost" to="/runs">View runs</Link>
        </div>
        {stats && (
          <div className="herostats">
            <div><b>{stats.total}</b><span>submissions processed</span></div>
            <div><b>{secs(stats.avg_ms)}</b><span>average decision time</span></div>
            <div><b>{done ? Math.round((stats.auto_resolved / done) * 100) : 0}%</b><span>resolved without AP touching it</span></div>
          </div>
        )}
      </section>
      <section className="features">
        <div className="feat"><h3>Reads what vendors actually send</h3>
          <p>Digital PDFs, scans and photos. It takes the text layer where there is one, falls back to OCR
            where there isn&rsquo;t, and checks each file is the document it claims to be.</p></div>
        <div className="feat"><h3>Rules decide, never the model</h3>
          <p>The AI reads and writes. Approved, pending and rejected come from deterministic checks you can
            read on the rules page, so every outcome can be explained to an auditor.</p></div>
        <div className="feat"><h3>Every check is visible</h3>
          <p>Seven stages, each showing what it looked at and what it found, including the checks that
            passed. Nothing is decided in a black box.</p></div>
      </section>
    </div>
  )
}

/* ------------------------------------------------------------------ Run view */
const ICON = { queued: '', running: '', done: '✓', warn: '!', fail: '✕', error: '✕' }

function Check({ c }) {
  return (
    <li className={`check ${c.result}`}>
      <span className="pill">{c.result}</span>
      <div><b>{c.label}</b><span>{c.detail}</span>
        {c.result === 'fail' && c.severity && <em className={c.severity}>{c.severity === 'critical' ? 'critical: blocks onboarding' : 'fixable by vendor'}</em>}
        {c.result === 'warn' && c.review && <em className="review">flag for human review</em>}
      </div>
    </li>
  )
}

function DocCard({ d, runId }) {
  const m = { text_layer: 'Digital PDF', ocr: 'Scanned → OCR', image_ocr: 'Image → OCR', failed: 'Unreadable' }
  return (
    <div className="doccard">
      <div className="dh"><b>{d.filename}</b>
        <a href={`/api/runs/${runId}/files/${d.slot}`} target="_blank" rel="noreferrer">view ↗</a></div>
      <div className="chips"><span>{m[d.text_method] || d.text_method}</span><span>{d.extractor}</span>
        <span className={d.doc_type === d.slot ? 'ok' : 'bad'}>detected: {d.doc_type?.replaceAll('_', ' ')}</span></div>
      <table><tbody>{Object.entries(d.fields || {}).filter(([k]) => k !== 'issuer').map(([k, v]) => (
        <tr key={k}><td>{k.replaceAll('_', ' ')}</td><td>{v}</td></tr>))}</tbody></table>
    </div>
  )
}

function Stage({ s, i, run, open, toggle }) {
  return (
    <div className={`stage ${s.status} ${open ? 'open' : ''}`}>
      <button className="sh" onClick={toggle}>
        <span className="dot">{s.status === 'running' ? <i className="spin" /> : ICON[s.status] || i + 1}</span>
        <span className="st"><b>{s.name}</b><small>{s.desc}</small></span>
        <span className="meta">
          {s.checks.length > 0 && <span className="counts">
            {['pass', 'warn', 'fail'].map((r) => { const n = s.checks.filter((c) => c.result === r).length; return n ? <i key={r} className={r}>{n}</i> : null })}
          </span>}
          <span className="ms">{secs(s.ms)}</span>
        </span>
      </button>
      {open && (s.checks.length > 0 || s.log.length > 0) && (
        <div className="sb">
          {s.key === 'documents' && run.docs && <div className="docgrid">{Object.values(run.docs).map((d) => <DocCard key={d.slot} d={d} runId={run.id} />)}</div>}
          <ul className="checks">{s.checks.map((c) => <Check key={c.id} c={c} />)}</ul>
          {s.log.length > 0 && <div className="log">{s.log.map((l, k) => <div key={k}>› {l}</div>)}</div>}
        </div>
      )}
    </div>
  )
}

function RunView() {
  const { id } = useParams()
  const [run, setRun] = useState(null)
  const [openSet, setOpenSet] = useState({})
  const [copied, setCopied] = useState(false)
  const [sending, setSending] = useState(false)
  const [sendErr, setSendErr] = useState('')
  const timer = useRef()

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const r = await api.run(id)
        if (!alive) return
        setRun(r)
        if (r.status !== 'complete') timer.current = setTimeout(tick, 350)
      } catch { timer.current = setTimeout(tick, 1000) }
    }
    tick()
    return () => { alive = false; clearTimeout(timer.current) }
  }, [id])

  const running = run?.stages?.find((s) => s.status === 'running')?.key
  useEffect(() => {
    if (running) document.querySelector('.stage.running')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [running])

  const markSent = async () => {
    setSending(true); setSendErr('')
    try {
      const { email } = await api.sendEmail(run.id)
      setRun((r) => ({ ...r, email }))
    } catch (x) {
      setSendErr(String(x.message || x))
    } finally { setSending(false) }
  }

  if (!run) return <div className="loading">Loading run…</div>
  const d = run.decision, e = run.email, done = run.status === 'complete'
  const autoOpen = (s) => s.status === 'running' || s.status === 'warn' || s.status === 'fail' || s.key === 'documents' && s.status !== 'queued'
  const isOpen = (s) => (openSet[s.key] ?? autoOpen(s))
  const progress = run.stages.filter((s) => !['queued', 'running'].includes(s.status)).length

  return (
    <div className="runview">
      <div className="runhead">
        <div>
          <div className="crumbs"><Link to="/runs">Runs</Link> / {run.id}</div>
          <h1>{run.vendor_name || 'Unnamed vendor'} <span className="cc">{run.country}</span></h1>
          <div className="muted">{run.source} · started {ago(run.created_at)} · {done ? `finished in ${secs(run.duration_ms)}` : `stage ${Math.min(progress + 1, 7)} of 7`}</div>
        </div>
        <div className="actions">
          <Badge status={done ? d?.status : null} owner={d?.owner} big />
          {done && <Link className="ghost" to={`/new?from=${run.id}`}>Edit &amp; resubmit</Link>}
        </div>
      </div>
      <div className="progress"><i style={{ width: `${(progress / 7) * 100}%` }} /></div>

      <div className="rungrid">
        <section className="pipeline">
          {run.stages.map((s, i) => <Stage key={s.key} s={s} i={i} run={run} open={isOpen(s)}
            toggle={() => setOpenSet({ ...openSet, [s.key]: !isOpen(s) })} />)}
        </section>

        <aside className="side">
          {!done && <div className="card waiting"><i className="spin" /> Running… the decision appears here when the pipeline finishes.</div>}
          {done && d && (
            <div className={`card decision ${d.status}`}>
              <div className="dlabel">Decision</div>
              <div className="dstatus">{d.status}</div>
              <div className="dhead">{d.headline}</div>
              <div className="kv"><span>Owner</span><b>{OWNER[d.owner]}</b></div>
              {d.vendor_id && <div className="kv"><span>Vendor ID</span><b>{d.vendor_id}</b></div>}
              <div className="kv"><span>Risk score</span><b>{d.risk_score}/100</b></div>
              <div className="risk"><i style={{ width: `${d.risk_score}%` }} /></div>
              <div className="dsec">Why</div>
              <ul>{d.reasons.map((r, k) => <li key={k}>{r}</li>)}</ul>
              {d.internal_notes?.length > 0 && <><div className="dsec">Internal notes</div><ul className="int">{d.internal_notes.map((r, k) => <li key={k}>{r}</li>)}</ul></>}
            </div>
          )}
          {done && e && (
            <div className={`card email ${e.sent_at ? 'sent' : ''}`}>
              <div className="eh"><b>Draft to vendor</b><span className="muted">{e.drafted_by} · {e.sent_at ? 'released' : 'not sent'}</span></div>
              <div className="kv"><span>To</span><b>{e.vendor.to}</b></div>
              <div className="kv"><span>Subject</span><b>{e.vendor.subject}</b></div>
              <pre>{e.vendor.body}</pre>
              <div className="row">
                <button className="ghost" onClick={() => { navigator.clipboard.writeText(e.vendor.body); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>{copied ? 'Copied ✓' : 'Copy'}</button>
                <a className="ghost sm" href={`mailto:${e.vendor.to}?subject=${encodeURIComponent(e.vendor.subject)}&body=${encodeURIComponent(e.vendor.body)}`}>Open in mail client ↗</a>
                {e.sent_at
                  ? <span className="sentmark">✓ Released {new Date(e.sent_at * 1000).toLocaleTimeString()} by {e.sent_by}</span>
                  : <button className="primary sm" disabled={sending} onClick={markSent}>{sending ? 'Recording…' : 'Review & send'}</button>}
              </div>
              {sendErr && <div className="error">{sendErr}</div>}
              {e.internal && <div className="internal"><div className="eh"><b>Internal alert</b><span className="muted">→ {e.internal.to}</span></div>
                <div className="kv"><span>Subject</span><b>{e.internal.subject}</b></div><pre>{e.internal.body}</pre></div>}
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ Dashboard */
function Dashboard() {
  const [data, setData] = useState(null)
  const [filter, setFilter] = useState('all')
  const [q, setQ] = useState('')
  const nav = useNavigate()
  useEffect(() => {
    const load = () => api.runs().then(setData)
    load(); const t = setInterval(load, 4000); return () => clearInterval(t)
  }, [])
  const rows = useMemo(() => (data?.runs || []).filter((r) =>
    (filter === 'all' || r.outcome === filter) && (!q || (r.vendor_name || '').toLowerCase().includes(q.toLowerCase()))), [data, filter, q])
  if (!data) return <div className="loading">Loading…</div>
  const s = data.stats
  const done = s.approved + s.pending + s.rejected
  return (
    <div className="dash">
      <div className="formhead"><div><h2>Runs</h2><p className="muted">Every submission processed, newest first. Click a row to open its full trace.</p></div>
        <Link className="primary" to="/new">New submission</Link></div>
      <div className="kpis">
        <div className="kpi"><span>Total runs</span><b>{s.total}</b></div>
        <div className="kpi approved"><span>Approved</span><b>{s.approved}</b></div>
        <div className="kpi pending"><span>Pending</span><b>{s.pending}</b></div>
        <div className="kpi rejected"><span>Rejected</span><b>{s.rejected}</b></div>
        <div className="kpi"><span>Resolved without AP touching it</span><b>{done ? Math.round((s.auto_resolved / done) * 100) : 0}%</b><small>approved, or sent back to vendor automatically</small></div>
        <div className="kpi"><span>Avg time per run</span><b>{secs(s.avg_ms)}</b></div>
      </div>
      <div className="filters">
        {['all', 'approved', 'pending', 'rejected'].map((f) => <button key={f} className={filter === f ? 'on' : ''} onClick={() => setFilter(f)}>{f}</button>)}
        <input placeholder="Search vendor…" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="card tablewrap">
        <table className="runs">
          <thead><tr><th>When</th><th>Vendor</th><th>Outcome</th><th>Owner</th><th>Checks</th><th>Risk</th><th>Duration</th><th>Source</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id} onClick={() => nav(`/runs/${r.id}`)}>
              <td className="muted nowrap">{ago(r.created_at)}</td>
              <td><b>{r.vendor_name}</b> <span className="cc">{r.country}</span><div className="muted small">{r.headline}</div></td>
              <td>{r.status === 'complete' ? <Badge status={r.outcome} /> : <Badge />}</td>
              <td className="small">{OWNER[r.owner] || '-'}</td>
              <td>{r.counts && <span className="counts"><i className="pass">{r.counts.pass}</i>{r.counts.warn > 0 && <i className="warn">{r.counts.warn}</i>}{r.counts.fail > 0 && <i className="fail">{r.counts.fail}</i>}</span>}</td>
              <td><div className="risk sm"><i style={{ width: `${r.risk || 0}%` }} /></div></td>
              <td className="muted">{secs(r.duration_ms)}</td>
              <td className="muted small">{r.source}</td>
            </tr>))}
            {rows.length === 0 && <tr><td colSpan="8" className="muted center">No runs match.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ Reference */
const RULES = [
  ['Intake', 'Required fields depend on the country (India also needs a PAN). All three documents must be uploaded.'],
  ['Documents', 'Use the PDF text layer when it exists, otherwise run OCR (or Gemini vision). Classify each document and reject the wrong type, e.g. an invoice uploaded as bank proof.'],
  ['Format', 'The tax ID must be the right kind for the country. GSTIN: checksum, state code must match the address, characters 3 to 12 must equal the PAN. PAN: 4th character must match the entity type. IFSC and IBAN (mod-97) are validated.'],
  ['Cross-check', 'Compare the form against the documents: names (fuzzy, after normalising "Pvt"↔"Private"), tax ID, state, account number, bank code. The bank account holder must be the legal entity. OCR-read IDs get a 2-character tolerance.'],
  ['Risk', 'Denylist (fuzzy ≥90%), bank account already used by another vendor (critical), tax ID already registered, name that looks like an existing vendor, entity under 180 days old, free email domain on a high-spend vendor.'],
  ['Decision', 'Any critical failure → REJECTED (compliance). Any fixable failure → PENDING (vendor). Only review flags, or spend above the auto-approve cap → PENDING (procurement). Otherwise → APPROVED.'],
  ['Communicate', 'One message per root cause, so the vendor isn\'t asked the same thing twice. Rejection emails never reveal the risk signals. Every email is a draft until a human sends it.'],
]
function Reference() {
  const [ref, setRef] = useState(null)
  useEffect(() => { api.reference().then(setRef) }, [])
  if (!ref) return <div className="loading">Loading…</div>
  return (
    <div className="refpage">
      <h2>Rules &amp; reference data</h2>
      <p className="muted">The decision is made by deterministic rules. The AI reads documents and writes emails, but it never decides.</p>
      <div className="card"><h3>Rules by stage</h3><dl className="rules">{RULES.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div>
      <div className="refgrid">
        <div className="card"><h3>Vendor master <span className="muted">({ref.vendor_master.length} active)</span></h3>
          <table className="mini"><thead><tr><th>ID</th><th>Name</th><th>Tax ID</th><th>Bank acct</th></tr></thead>
            <tbody>{ref.vendor_master.map((v) => <tr key={v.vendor_id}><td>{v.vendor_id}</td><td>{v.legal_name}</td><td className="mono">{v.tax_id}</td><td className="mono">{v.bank_account}</td></tr>)}</tbody></table></div>
        <div className="card"><h3>Denylist</h3>
          <table className="mini"><thead><tr><th>Name</th><th>Source</th><th>Reason</th></tr></thead>
            <tbody>{ref.denylist.map((v) => <tr key={v.name}><td>{v.name}</td><td>{v.source}</td><td>{v.reason}</td></tr>)}</tbody></table>
          <h3 style={{ marginTop: 20 }}>Policy thresholds</h3>
          <table className="mini"><tbody>
            <tr><td>Name match</td><td>≥ {ref.policy.name_match_threshold}% match · ≥ {ref.policy.name_near_threshold}% near (review)</td></tr>
            <tr><td>Auto-approve spend cap</td><td>₹{ref.policy.auto_approve_spend_limit_inr.toLocaleString('en-IN')}</td></tr>
            <tr><td>Free-email spend limit</td><td>₹{ref.policy.free_email_spend_limit_inr.toLocaleString('en-IN')}</td></tr>
          </tbody></table></div>
      </div>
    </div>
  )
}

export default function App() {
  const [meta, setMeta] = useState(null)
  useEffect(() => { api.meta().then(setMeta).catch(() => {}) }, [])
  return (
    <BrowserRouter>
      <Shell gemini={meta?.gemini}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/new" element={<NewSubmission />} />
          <Route path="/runs" element={<Dashboard />} />
          <Route path="/runs/:id" element={<RunView />} />
          <Route path="/reference" element={<Reference />} />
        </Routes>
      </Shell>
    </BrowserRouter>
  )
}
