import { useEffect, useState, type FormEvent } from 'react'
import { ClipboardList, Clock3, CookingPot, RefreshCw, Search, SlidersHorizontal } from 'lucide-react'
import {
  api,
  json,
  money,
  statuses,
  transitions,
  type Item,
  type Menu,
  type Order,
  type Status,
} from './data'
import { StatusPill } from './components'
import { t } from './i18n'

const actionText: Record<Status, string> = {
  NEW: 'New',
  ACCEPTED: 'Accept',
  PREPARING: 'Start preparing',
  READY: 'Mark ready',
  COMPLETED: 'Complete',
  CANCELLED: 'Cancel order',
}
const date = (text: string) =>
  new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(text))
const message = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong.')

function StaffHeader({ kitchen, refresh }: { kitchen?: boolean; refresh: () => void }) {
  const Icon = kitchen ? CookingPot : SlidersHorizontal
  return (
    <div className="staff-head">
      <div className="section-title">
        <span className="tile">
          <Icon size={24} />
        </span>
        <div>
          <h1>{kitchen ? 'Kitchen dashboard' : 'Restaurant management'}</h1>
          <p>The Bengaluru Kitchen · Local prototype staff access</p>
        </div>
      </div>
      <button type="button" className="secondary" onClick={refresh}>
        <RefreshCw size={16} /> Refresh
      </button>
    </div>
  )
}

export function Kitchen() {
  const [orders, setOrders] = useState<Order[]>([])
  const [error, setError] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [busy, setBusy] = useState('')
  const [version, setVersion] = useState(0)
  const [time, setTime] = useState(Date.now())
  const [changeError, setChangeError] = useState('')
  useEffect(() => {
    let alive = true
    let active = false
    const refresh = async () => {
      if (active) return
      active = true
      try {
        const result = await api<Order[]>('/orders')
        if (alive) {
          setOrders(result)
          setError('')
          setLoaded(true)
          setTime(Date.now())
        }
      } catch (error) {
        if (alive) setError(message(error))
      } finally {
        active = false
      }
    }
    void refresh()
    const timer = setInterval(refresh, 2500)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [version])

  async function change(order: Order, status: Status) {
    if (busy || (status === 'CANCELLED' && !window.confirm(`Cancel ${order.number}?`))) return
    setBusy(order.id)
    setChangeError('')
    try {
      const updated = await api<Order>(`/orders/${order.id}/status`, json('PATCH', { status }))
      setOrders((current) => current.map((o) => (o.id === updated.id ? updated : o)))
    } catch (error) {
      setChangeError(message(error))
    } finally {
      setBusy('')
      setVersion((v) => v + 1)
    }
  }

  return (
    <main className="shell standalone">
      <StaffHeader kitchen refresh={() => setVersion((v) => v + 1)} />
      <p className="staff-live" role="status">
        <span className={!error ? 'online' : ''} />
        {loaded && !error ? 'Live updates · refreshes every few seconds' : 'Connecting to orders'}
      </p>
      {(error || changeError) && (
        <p role="alert" className="notice">
          {changeError || error}
        </p>
      )}
      <div className="board">
        {statuses.map((status) => {
          const group = orders.filter((o) => o.status === status)
          return (
            <section
              className="board-column"
              data-status={status.toLowerCase()}
              key={status}
              aria-label={t('en-IN', status)}
            >
              <header>
                <StatusPill status={status} />
                <span className="count">{group.length}</span>
              </header>
              {group.length === 0 && <p className="no-orders">No orders</p>}
              {group.map((order) => (
                <article className="ticket" key={order.id}>
                  <div className="ticket-top">
                    <h2>{order.number}</h2>
                    <strong>Table {order.table_number}</strong>
                  </div>
                  <p className="ticket-time">
                    <Clock3 size={14} />
                    {Math.max(0, Math.floor((time - Date.parse(order.created_at)) / 60000))} min ·{' '}
                    <time dateTime={order.created_at}>{date(order.created_at)}</time>
                  </p>
                  <ul>
                    {order.items.map((line) => (
                      <li key={line.id}>
                        <strong>
                          {line.quantity} × {line.names['en-IN']}
                        </strong>
                        {line.instruction && <small>{t('en-IN', line.instruction)}</small>}
                      </li>
                    ))}
                  </ul>
                  <div className="ticket-actions">
                    {transitions[status].map((next) => (
                      <button
                        type="button"
                        className={next === 'CANCELLED' ? 'plain' : 'primary'}
                        key={next}
                        disabled={Boolean(busy)}
                        onClick={() => void change(order, next)}
                      >
                        {actionText[next]}
                      </button>
                    ))}
                  </div>
                </article>
              ))}
            </section>
          )
        })}
      </div>
    </main>
  )
}

type Summary = {
  status_counts: Partial<Record<Status, number>>
  confirmed_count: number
  confirmed_value_paise: number
  recent_orders: Order[]
}
function EditItem({
  item,
  save,
  cancel,
  busy,
}: {
  item: Item
  save: (id: string, fields: Partial<Item>) => void
  cancel: () => void
  busy: boolean
}) {
  const [names, setNames] = useState(item.names)
  const [description, setDescription] = useState(item.description)
  const [price, setPrice] = useState((item.price_paise / 100).toFixed(2))
  function submit(event: FormEvent) {
    event.preventDefault()
    if (!/^\d{1,5}(?:\.\d{1,2})?$/.test(price)) return
    const [rupees, paise = ''] = price.split('.')
    save(item.id, { names, description, price_paise: Number(rupees) * 100 + Number(paise.padEnd(2, '0')) })
  }
  return (
    <form className="edit-form" onSubmit={submit}>
      {(['en-IN', 'hi-IN', 'kn-IN'] as const).map((code, index) => (
        <label key={code}>
          {['English name', 'Hindi name', 'Kannada name'][index]}
          <input
            lang={code}
            required
            maxLength={100}
            value={names[code]}
            onChange={(e) => setNames({ ...names, [code]: e.target.value })}
          />
        </label>
      ))}
      <label>
        Price in rupees
        <input
          required
          type="number"
          min=".01"
          max="10000"
          step=".01"
          value={price}
          onChange={(e) => setPrice(e.target.value)}
        />
      </label>
      <label className="edit-description">
        Description
        <textarea
          required
          maxLength={300}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </label>
      <div className="edit-actions">
        <button className="primary" disabled={busy}>
          Save changes
        </button>
        <button type="button" className="plain" onClick={cancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

export function Admin() {
  const [menu, setMenu] = useState<Menu | null>(null)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [category, setCategory] = useState('')
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')
  const [edit, setEdit] = useState('')
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let alive = true
    Promise.all([api<Menu>('/admin/menu'), api<Summary>('/admin/summary')])
      .then(([items, stats]) => {
        if (alive) {
          setMenu(items)
          setSummary(stats)
          setError('')
        }
      })
      .catch((e) => {
        if (alive) setError(message(e))
      })
    return () => {
      alive = false
    }
  }, [version])
  async function save(id: string, fields: Partial<Item>) {
    setBusy(true)
    setError('')
    try {
      const updated = await api<Item>(`/admin/menu/${id}`, json('PATCH', fields))
      setMenu(
        (current) => current && { ...current, items: current.items.map((i) => (i.id === id ? updated : i)) },
      )
      if (fields.names) setEdit('')
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const items =
    menu?.items.filter(
      (i) =>
        (!category || i.category === category) &&
        [...Object.values(i.names), i.description].some((value) =>
          value.toLowerCase().includes(search.toLowerCase().trim()),
        ),
    ) ?? []
  return (
    <main className="shell standalone">
      <StaffHeader refresh={() => setVersion((v) => v + 1)} />
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {summary && (
        <>
          <div className="metrics">
            <article className="panel">
              <p>Confirmed orders</p>
              <strong>{summary.confirmed_count}</strong>
            </article>
            <article className="panel">
              <p>Confirmed order value</p>
              <strong>{money(summary.confirmed_value_paise)}</strong>
              <small>Excludes cancelled orders</small>
            </article>
            <article className="panel">
              <p>Order status overview</p>
              <div className="status-counts">
                {statuses.map((status) => (
                  <span key={status}>
                    <StatusPill status={status} /> {summary.status_counts[status] ?? 0}
                  </span>
                ))}
              </div>
            </article>
          </div>
          <section className="panel staff-panel">
            <h2>Recent orders</h2>
            {summary.recent_orders.length ? (
              <ul className="recent">
                {summary.recent_orders.map((order) => (
                  <li key={order.id}>
                    <strong>{order.number}</strong>
                    <span>Table {order.table_number}</span>
                    <span>{money(order.total_paise)}</span>
                    <StatusPill status={order.status} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Confirmed orders will appear here.</p>
            )}
          </section>
        </>
      )}
      <section className="panel staff-panel">
        <h2>Menu management</h2>
        <div className="admin-filters">
          <label>
            <Search size={17} />
            <input
              aria-label="Search menu"
              placeholder="Search menu"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          <select aria-label="Menu category" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {menu?.categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.names['en-IN']}
              </option>
            ))}
          </select>
        </div>
        {!items.length && <p className="muted">{menu ? 'No items match these filters.' : 'Loading menu…'}</p>}
        {items.map((item) => (
          <article className="admin-item" key={item.id}>
            <div>
              <h3>{item.names['en-IN']}</h3>
              <p>{item.description}</p>
            </div>
            <strong>{money(item.price_paise)}</strong>
            <label className="availability">
              <input
                type="checkbox"
                checked={item.available}
                disabled={busy}
                onChange={(e) => void save(item.id, { available: e.target.checked })}
              />{' '}
              Available
            </label>
            <button
              type="button"
              className="secondary"
              onClick={() => setEdit(edit === item.id ? '' : item.id)}
            >
              Edit<span className="sr-only"> {item.names['en-IN']}</span>
            </button>
            {edit === item.id && (
              <EditItem
                item={item}
                save={(id, fields) => void save(id, fields)}
                cancel={() => setEdit('')}
                busy={busy}
              />
            )}
          </article>
        ))}
      </section>
    </main>
  )
}

export function About() {
  return (
    <main className="shell standalone">
      <article className="panel about">
        <span className="tile">
          <ClipboardList size={23} />
        </span>
        <h1>About DineFlow</h1>
        <p className="subheading">Speak. Order. Enjoy.</p>
        <p>
          DineFlow is an automated voice ordering assistant for Indian restaurants, cafés and small eateries.
          Team Tempest built this Round 2 prototype for the Livelihoods and Small Business theme.
        </p>
        <h2>Try the demo</h2>
        <p>
          The Bengaluru Kitchen is fictional. Choose English, Hindi or Kannada, speak to build an order, and
          review it before sending it to the kitchen. The demo has no payment or registration.
        </p>
        <h2>Speech and privacy</h2>
        <p>
          Whisper processes microphone recordings locally. Recordings are deleted after processing. Responses
          can be read aloud using a matching installed voice. Optional browser speech may use an external
          service and requires your opt-in.
        </p>
        <h2>Prototype limits</h2>
        <p>
          Noise, accents and code-mixing can affect transcription. Check the visible transcript and edit it if
          needed. For allergies, verify ingredients and cross-contact with staff. The kitchen and management
          screens are open for local demonstrations.
        </p>
      </article>
    </main>
  )
}
