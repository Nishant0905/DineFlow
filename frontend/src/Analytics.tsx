import { useEffect, useState, type ReactNode } from 'react'
import { BarChart3, Eye, Lightbulb, RefreshCw } from 'lucide-react'
import { api, money } from './data'

/** Owner analytics (docs/ANALYTICS.md). Every figure comes from GET /admin/analytics, computed by the server from
 * recorded data; this component only lays it out. Preview mode shows a labelled sample that is never stored. */

type Dish = { item_id: string; name: string; quantity: number; value_paise: number; orders: number }
type Share = { code: string; name: string; turns?: number; orders?: number; share: number | null }
type Service = { service: string; name: string; requests: number; failures: number; cost_rupees: number }
export type Analytics = {
  range: { kind: string; from: string; to: string; timezone: string; today: string }
  preview: boolean
  sales: {
    confirmed_value_paise: number
    today_confirmed_value_paise: number
    all_time_confirmed_value_paise: number
    all_time_confirmed_orders: number
    confirmed_orders: number
    placed_orders: number
    completed_orders: number
    cancelled_orders: number
    cancellation_rate: number | null
    average_order_value_paise: number | null
    average_items_per_order: number | null
    top_by_quantity: Dish[]
    top_by_value: Dish[]
    categories: { category: string; name: string; value_paise: number; quantity: number }[]
    daily: { date: string; orders: number; value_paise: number }[]
    hourly: { hour: number; orders: number }[]
    peak_hour: number | null
    status_counts: Record<string, number>
  }
  operations: {
    active_sessions: number
    awaiting_preparation: number
    preparing: number
    ready: number
    completed_in_range: number
    staff_requests: number
    staff_requests_open: number
    preparation_minutes: number | null
    preparation_samples: number
    allergy_checks: Record<string, number>
  }
  voice: {
    recording_since: string | null
    covers_range: boolean
    partial_range: boolean
    turns: number
    voice_turns: number
    voice_sessions: number
    voice_sessions_with_order: number
    languages: Share[]
    routes: { local: number; cloud: number; local_after_cloud_unavailable: number }
    clarifications: number
    dietary_recommendations: number
    nutrition_enquiries: number
    preparation_requests: number
    group_recommendations: number
    group_orders_added: number
    orders_by_session_language: Share[]
  }
  ai: {
    months: string[]
    services: Service[]
    total_rupees: number
    current_month: string
    current_month_rupees: number
    allowance_rupees: number | null
    remaining_rupees: number | null
    basis: string
    per_session_note: string
  }
  insights: { kind: string; text: string }[]
}

type RangeKind = 'today' | '7d' | '30d' | 'custom'
const RANGES: [RangeKind, string][] = [
  ['today', 'Today'],
  ['7d', 'Last 7 days'],
  ['30d', 'Last 30 days'],
  ['custom', 'Custom'],
]
const PALETTE = ['#174d39', '#d4a963', '#5f8f73', '#a8c3a0', '#8a6a33', '#3d6b55', '#c9b48a', '#7aa08a']
const rupees = (value: number) => `₹${value.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
const hourName = (h: number) => `${h % 12 === 0 ? 12 : h % 12}${h < 12 ? 'am' : 'pm'}`

export function AnalyticsSection() {
  const [kind, setKind] = useState<RangeKind>('today')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [preview, setPreview] = useState(false)
  const [data, setData] = useState<Analytics | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    if (kind === 'custom' && (!from || !to)) return
    let alive = true
    const query = new URLSearchParams({ range: kind, ...(kind === 'custom' ? { from, to } : {}) })
    if (preview) query.set('preview', 'true')
    setLoading(true)
    api<Analytics>(`/admin/analytics?${query}`)
      .then((result) => {
        if (alive) {
          setData(result)
          setError('')
        }
      })
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : 'Analytics could not be loaded.'))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [kind, from, to, preview, version])
  return (
    <section className="panel staff-panel analytics" aria-labelledby="analytics-title">
      <div className="analytics-head">
        <div className="section-title">
          <BarChart3 size={22} aria-hidden />
          <div>
            <h2 id="analytics-title">Analytics</h2>
            <p>
              Calculated from recorded orders and events
              {data ? ` · ${data.range.timezone} · ${data.range.from === data.range.to ? data.range.from : `${data.range.from} to ${data.range.to}`}` : ''}
            </p>
          </div>
        </div>
        <div className="analytics-controls">
          <div className="segmented" role="group" aria-label="Date range">
            {RANGES.map(([value, label]) => (
              <button key={value} type="button" aria-pressed={kind === value} onClick={() => setKind(value)}>
                {label}
              </button>
            ))}
          </div>
          {kind === 'custom' && (
            <span className="custom-range">
              <label>
                From <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
              </label>
              <label>
                To <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
              </label>
            </span>
          )}
          <button type="button" className={preview ? 'preview-toggle on' : 'preview-toggle'} aria-pressed={preview}
            onClick={() => setPreview((p) => !p)}>
            <Eye size={15} aria-hidden /> {preview ? 'Showing preview' : 'Preview sample'}
          </button>
          <button type="button" className="icon-button" aria-label="Refresh analytics" onClick={() => setVersion((v) => v + 1)}>
            <RefreshCw size={16} aria-hidden className={loading ? 'spin' : ''} />
          </button>
        </div>
      </div>
      {preview && (
        <p className="preview-banner" role="status">
          PREVIEW — sample data generated for demonstration from your current menu. It is not your restaurant's
          data and is never saved.
        </p>
      )}
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {kind === 'custom' && (!from || !to) && <p className="muted">Choose a start and end date.</p>}
      {data && <Dashboard data={data} />}
    </section>
  )
}

function Dashboard({ data }: { data: Analytics }) {
  const { sales: s, operations: o, voice: v, ai } = data
  const none = s.confirmed_orders === 0
  return (
    <div className={data.preview ? 'analytics-body is-preview' : 'analytics-body'}>
      <div className="kpis">
        <Kpi label="Confirmed order value" value={money(s.confirmed_value_paise)} note="Excludes cancelled orders · not payments collected" />
        <Kpi label="Today's confirmed value" value={money(s.today_confirmed_value_paise)} />
        <Kpi label="Confirmed orders" value={String(s.confirmed_orders)} note={`${s.completed_orders} completed · ${s.cancelled_orders} cancelled`} />
        <Kpi label="Average order value" value={s.average_order_value_paise == null ? '—' : money(s.average_order_value_paise)}
          note={s.average_items_per_order == null ? 'No orders yet' : `${s.average_items_per_order} items per order`} />
        <Kpi label="Cancellation rate" value={s.cancellation_rate == null ? '—' : `${s.cancellation_rate}%`} note={`of ${s.placed_orders} placed`} />
        <Kpi label="All-time confirmed value" value={money(s.all_time_confirmed_value_paise)} note={`${s.all_time_confirmed_orders} ${s.all_time_confirmed_orders === 1 ? 'order' : 'orders'}`} />
      </div>

      <section className="insights" aria-label="Insights">
        <h3>
          <Lightbulb size={16} aria-hidden /> Insights
        </h3>
        <ul>
          {data.insights.map((i, n) => (
            <li key={n} className={i.kind === 'insufficient' ? 'muted' : ''}>
              {i.text}
            </li>
          ))}
        </ul>
      </section>

      <div className="chart-grid">
        <Card title="Sales trend" note="Confirmed order value per day">
          {none ? <Empty /> : <LineChart points={s.daily.map((d) => ({ label: d.date.slice(5), value: d.value_paise / 100 }))} unit="₹" />}
        </Card>
        <Card title="Orders by hour" note={s.peak_hour == null ? 'Restaurant time' : `Busiest: ${hourName(s.peak_hour)}–${hourName((s.peak_hour + 1) % 24)}`}>
          {none ? <Empty /> : <Columns values={s.hourly.map((h) => ({ label: hourName(h.hour), value: h.orders }))} highlight={s.peak_hour} />}
        </Card>
        <Card title="Most ordered dishes" note="Servings, at the prices recorded on each order">
          {none ? <Empty /> : <Bars rows={s.top_by_quantity.map((d) => ({ label: d.name, value: d.quantity, detail: money(d.value_paise) }))} />}
        </Card>
        <Card title="Highest-value dishes" note="Recorded sales value">
          {none ? <Empty /> : <Bars rows={s.top_by_value.map((d) => ({ label: d.name, value: d.value_paise / 100, detail: `${d.quantity} sold`, text: money(d.value_paise) }))} />}
        </Card>
        <Card title="Sales by category" note="Category of each dish on today's menu">
          {none ? <Empty /> : <Stacked parts={s.categories.map((c) => ({ label: c.name, value: c.value_paise / 100, text: money(c.value_paise) }))} />}
        </Card>
        <Card title="Order status" note="Orders placed in this period">
          <StatusSummary counts={s.status_counts} />
          <dl className="ops">
            <div><dt>Open table sessions</dt><dd>{o.active_sessions}</dd></div>
            <div><dt>Awaiting preparation</dt><dd>{o.awaiting_preparation}</dd></div>
            <div><dt>Being prepared</dt><dd>{o.preparing}</dd></div>
            <div><dt>Ready</dt><dd>{o.ready}</dd></div>
            <div><dt>Staff assistance requests</dt><dd>{o.staff_requests}{o.staff_requests_open ? ` (${o.staff_requests_open} open)` : ''}</dd></div>
            <div><dt>Average preparation time</dt><dd>{o.preparation_minutes == null ? 'Not enough data' : `${o.preparation_minutes} min (${o.preparation_samples} ${o.preparation_samples === 1 ? 'order' : 'orders'})`}</dd></div>
          </dl>
        </Card>
      </div>

      <div className="chart-grid">
        <Card title="Voice and language" note={telemetryNote(v)}>
          {v.turns === 0 ? (
            <Empty text="No conversation telemetry recorded for this period." />
          ) : (
            <>
              <Bars rows={v.languages.map((l) => ({ label: l.name, value: l.turns ?? 0, text: `${l.share}%` }))} />
              <dl className="ops">
                <div><dt>Voice-assisted sessions</dt><dd>{v.voice_sessions} ({v.voice_sessions_with_order} with an order)</dd></div>
                <div><dt>Processing</dt><dd>{v.routes.local} local · {v.routes.cloud} cloud-assisted{v.routes.local_after_cloud_unavailable ? ` · ${v.routes.local_after_cloud_unavailable} local fallback` : ''}</dd></div>
                <div><dt>Clarification questions</dt><dd>{v.clarifications}</dd></div>
                <div><dt>Dietary recommendations</dt><dd>{v.dietary_recommendations}</dd></div>
                <div><dt>Nutrition enquiries</dt><dd>{v.nutrition_enquiries}</dd></div>
                <div><dt>Preparation requests</dt><dd>{v.preparation_requests}</dd></div>
                <div><dt>Group meal suggestions</dt><dd>{v.group_recommendations} ({v.group_orders_added} added)</dd></div>
              </dl>
            </>
          )}
          {v.orders_by_session_language.length > 0 && (
            <p className="muted small">
              Orders by session language: {v.orders_by_session_language.map((l) => `${l.name} ${l.orders}`).join(' · ')}
            </p>
          )}
        </Card>
        <Card title="AI operating cost" note={ai.months.join(', ')}>
          {ai.services.length === 0 ? (
            <Empty text="No Sarvam usage recorded for these months." />
          ) : (
            <Stacked parts={ai.services.map((x) => ({ label: x.name, value: x.cost_rupees, text: rupees(x.cost_rupees) }))} />
          )}
          <dl className="ops">
            <div><dt>Recorded total</dt><dd>{rupees(ai.total_rupees)}</dd></div>
            <div><dt>This month ({ai.current_month})</dt><dd>{rupees(ai.current_month_rupees)}</dd></div>
            <div><dt>Monthly allowance</dt><dd>{ai.allowance_rupees == null ? 'Not configured' : rupees(ai.allowance_rupees)}</dd></div>
            <div><dt>Remaining</dt><dd>{ai.remaining_rupees == null ? '—' : rupees(ai.remaining_rupees)}</dd></div>
            <div><dt>Per ordering session</dt><dd>Not attributed</dd></div>
          </dl>
          <p className="muted small">{ai.basis} {ai.per_session_note}</p>
        </Card>
      </div>
    </div>
  )
}

function telemetryNote(v: Analytics['voice']) {
  if (!v.recording_since) return 'Recording starts with this release'
  const since = new Date(v.recording_since).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
  return v.partial_range ? `Recorded since ${since} (part of this period)` : `Recorded since ${since}`
}

function Kpi({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <article className="kpi">
      <p>{label}</p>
      <strong>{value}</strong>
      {note && <small>{note}</small>}
    </article>
  )
}

function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <article className="chart-card">
      <header>
        <h3>{title}</h3>
        {note && <small>{note}</small>}
      </header>
      {children}
    </article>
  )
}

function Empty({ text = 'Not enough data for this period.' }: { text?: string }) {
  return <p className="chart-empty">{text}</p>
}

function LineChart({ points, unit }: { points: { label: string; value: number }[]; unit: string }) {
  const W = 520, H = 190, P = 34
  const max = Math.max(1, ...points.map((p) => p.value))
  const x = (i: number) => P + (points.length === 1 ? (W - 2 * P) / 2 : (i * (W - 2 * P)) / (points.length - 1))
  const y = (v: number) => H - 24 - (v / max) * (H - 44)
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  const every = Math.max(1, Math.ceil(points.length / 7))
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Daily confirmed order value: ${points.map((p) => `${p.label} ${unit}${p.value}`).join(', ')}`}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={P} x2={W - P} y1={y(max * f)} y2={y(max * f)} className="grid" />
            <text x={P - 6} y={y(max * f) + 4} className="axis" textAnchor="end">{`${unit}${Math.round(max * f)}`}</text>
          </g>
        ))}
        <path d={`${path} L${x(points.length - 1)},${H - 24} L${x(0)},${H - 24} Z`} className="area" />
        <path d={path} className="line" />
        {points.map((p, i) => (
          <g key={p.label}>
            <circle cx={x(i)} cy={y(p.value)} r={points.length > 20 ? 2 : 3.5} className="dot">
              <title>{`${p.label}: ${unit}${p.value.toLocaleString('en-IN')}`}</title>
            </circle>
            {i % every === 0 && <text x={x(i)} y={H - 6} className="axis" textAnchor="middle">{p.label}</text>}
          </g>
        ))}
      </svg>
    </figure>
  )
}

function Columns({ values, highlight }: { values: { label: string; value: number }[]; highlight: number | null }) {
  const W = 520, H = 170, P = 10
  const max = Math.max(1, ...values.map((v) => v.value))
  const bw = (W - 2 * P) / values.length
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Orders by hour: ${values.filter((v) => v.value).map((v) => `${v.label} ${v.value}`).join(', ') || 'none'}`}>
        {values.map((v, i) => {
          const h = (v.value / max) * (H - 40)
          return (
            <g key={v.label}>
              <rect x={P + i * bw + 2} y={H - 22 - h} width={bw - 4} height={Math.max(h, v.value ? 2 : 0)} rx={3}
                className={i === highlight ? 'bar peak' : 'bar'}>
                <title>{`${v.label}: ${v.value} orders`}</title>
              </rect>
              {i % 3 === 0 && <text x={P + i * bw + bw / 2} y={H - 6} className="axis" textAnchor="middle">{v.label}</text>}
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

function Bars({ rows }: { rows: { label: string; value: number; detail?: string; text?: string }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  if (!rows.length) return <Empty />
  return (
    <ul className="hbars">
      {rows.map((r) => (
        <li key={r.label}>
          <span className="hbar-label">{r.label}</span>
          <span className="hbar-track" aria-hidden>
            <span className="hbar-fill" style={{ width: `${(100 * r.value) / max}%` }} />
          </span>
          <span className="hbar-value">
            {r.text ?? r.value}
            {r.detail && <small> · {r.detail}</small>}
          </span>
        </li>
      ))}
    </ul>
  )
}

function Stacked({ parts }: { parts: { label: string; value: number; text: string }[] }) {
  const sum = parts.reduce((a, p) => a + p.value, 0) || 1
  return (
    <div className="stacked">
      <div className="stacked-bar" role="img" aria-label={parts.map((p) => `${p.label} ${p.text}`).join(', ')}>
        {parts.map((p, i) => (
          <span key={p.label} style={{ width: `${(100 * p.value) / sum}%`, background: PALETTE[i % PALETTE.length] }} title={`${p.label}: ${p.text}`} />
        ))}
      </div>
      <ul className="legend">
        {parts.map((p, i) => (
          <li key={p.label}>
            <i style={{ background: PALETTE[i % PALETTE.length] }} aria-hidden />
            {p.label} <strong>{p.text}</strong> <small>{Math.round((100 * p.value) / sum)}%</small>
          </li>
        ))}
      </ul>
    </div>
  )
}

const STATUS_ORDER = ['NEW', 'ACCEPTED', 'PREPARING', 'READY', 'COMPLETED', 'CANCELLED']
const STATUS_LABEL: Record<string, string> = { NEW: 'New', ACCEPTED: 'Accepted', PREPARING: 'Preparing', READY: 'Ready', COMPLETED: 'Completed', CANCELLED: 'Cancelled' }

function StatusSummary({ counts }: { counts: Record<string, number> }) {
  const parts = STATUS_ORDER.filter((s) => counts[s]).map((s) => ({ label: STATUS_LABEL[s], value: counts[s], text: String(counts[s]) }))
  return parts.length ? <Stacked parts={parts} /> : <Empty text="No orders placed in this period." />
}

/**
 * API usage and budget: this month's Sarvam usage from the same analytics endpoint (DineFlow's own meter of this
 * deployment's provider_usage rows), with the configured monthly allowance. Spending made outside this deployment
 * (other stacks, direct scripts) is not visible to the meter.
 */
export function ApiUsageSection() {
  const [ai, setAi] = useState<Analytics['ai'] | null>(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let alive = true
    api<Analytics>('/admin/analytics?range=today')
      .then((result) => {
        if (alive) {
          setAi(result.ai)
          setError('')
        }
      })
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : 'Usage could not be loaded.'))
    return () => {
      alive = false
    }
  }, [version])
  return (
    <section className="panel staff-panel api-usage" aria-labelledby="api-usage-title">
      <div className="analytics-head">
        <div className="section-title">
          <BarChart3 size={22} aria-hidden />
          <div>
            <h2 id="api-usage-title">API usage and budget</h2>
            <p>Sarvam speech and language services · {ai ? ai.current_month : 'this month'} (UTC)</p>
          </div>
        </div>
        <button type="button" className="icon-button" aria-label="Refresh usage" onClick={() => setVersion((v) => v + 1)}>
          <RefreshCw size={16} aria-hidden />
        </button>
      </div>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {!ai && !error && <p className="muted">Loading usage…</p>}
      {ai && (
        <>
          <div className="kpis">
            <Kpi label="Spent this month" value={rupees(ai.current_month_rupees)} note="DineFlow meter · estimate" />
            <Kpi label="Monthly allowance" value={ai.allowance_rupees == null ? 'Not configured' : rupees(ai.allowance_rupees)}
              note={ai.allowance_rupees == null ? 'No Sarvam key or no cap on this deployment' : 'SARVAM_MONTHLY_BUDGET_RUPEES'} />
            <Kpi label="Remaining" value={ai.remaining_rupees == null ? '—' : rupees(ai.remaining_rupees)}
              note="Cloud requests stop at the allowance; local processing continues" />
          </div>
          {ai.services.length === 0 ? (
            <Empty text="No Sarvam usage recorded this month." />
          ) : (
            <table className="usage-table">
              <caption className="sr-only">Usage by service this month</caption>
              <thead>
                <tr>
                  <th scope="col">Service</th>
                  <th scope="col">Requests</th>
                  <th scope="col">Failures</th>
                  <th scope="col">Cost</th>
                </tr>
              </thead>
              <tbody>
                {ai.services.map((x) => (
                  <tr key={x.service}>
                    <th scope="row">{x.name}</th>
                    <td>{x.requests}</td>
                    <td>{x.failures}</td>
                    <td>{rupees(x.cost_rupees)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted small">
            {ai.basis} Spending by other deployments or scripts on the same Sarvam account is not included; check the
            provider dashboard for the account total.
          </p>
        </>
      )}
    </section>
  )
}
