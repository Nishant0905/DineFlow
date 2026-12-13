import { useEffect, useState, type FormEvent } from 'react'
import { ClipboardList, Clock3, CookingPot, RefreshCw, Search, SlidersHorizontal } from 'lucide-react'
import {
  api,
  json,
  money,
  statuses,
  transitions,
  preparations,
  type Diet,
  type Item,
  type Menu,
  type Preparation,
  type Order,
  type Status,
} from './data'
import { StatusPill } from './components'
import { StaffGate, type StaffUser } from './StaffAuth'
import { preparationLabel, t } from './i18n'
import { DietaryFields, type DietaryValue } from './DietaryFields'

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

export function StaffHeader({ kitchen, refresh }: { kitchen?: boolean; refresh?: () => void }) {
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
      {refresh && (
        <button type="button" className="secondary" onClick={refresh}>
          <RefreshCw size={16} /> Refresh
        </button>
      )}
    </div>
  )
}

type StaffRequest = {
  id: number
  table_number: number
  reason: 'assistance' | 'confirmation'
  created_at: string
  attended_at: string | null
  attended_by: string | null
  detail: string | null
}

export function Kitchen() {
  return <StaffGate roles={['admin', 'kitchen', 'service']}>{(user) => <KitchenBoard user={user} />}</StaffGate>
}

/** The kitchen board. ``embedded`` renders it inside the administrator workspace (no page landmark or page heading). */
export function KitchenBoard({ user, embedded = false }: { user: StaffUser; embedded?: boolean }) {
  const canChange = user.permissions.includes('orders:status')
  const [orders, setOrders] = useState<Order[]>([])
  const [error, setError] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [busy, setBusy] = useState('')
  const [version, setVersion] = useState(0)
  const [time, setTime] = useState(Date.now())
  const [changeError, setChangeError] = useState('')
  const [help, setHelp] = useState<StaffRequest[]>([])
  useEffect(() => {
    let alive = true
    let active = false
    const refresh = async () => {
      if (active) return
      active = true
      try {
        const [result, requests] = await Promise.all([
          api<Order[]>('/orders'),
          api<StaffRequest[]>('/staff-requests'),
        ])
        if (alive) {
          setOrders(result)
          setHelp(requests)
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

  async function attend(request: StaffRequest) {
    setChangeError('')
    try {
      const updated = await api<StaffRequest>(`/staff-requests/${request.id}/attend`, json('POST', {}))
      setHelp((current) => current.map((r) => (r.id === request.id ? updated : r)))
    } catch (error) {
      setChangeError(message(error))
    }
  }

  async function resolve(request: StaffRequest) {
    setChangeError('')
    try {
      await api<StaffRequest>(`/staff-requests/${request.id}/resolve`, json('POST', {}))
      setHelp((current) => current.filter((r) => r.id !== request.id))
    } catch (error) {
      setChangeError(message(error))
    }
  }

  async function verify(order: Order, checkId: number, outcome: 'VERIFIED' | 'REJECTED') {
    if (busy) return
    const note = outcome === 'REJECTED' ? window.prompt('Why can this not be made safely? (sent to service staff)') : ''
    if (note === null) return
    setBusy(order.id)
    setChangeError('')
    try {
      const updated = await api<Order>(`/orders/${order.id}/allergy-checks/${checkId}`, json('POST', { outcome, note }))
      setOrders((current) => current.map((o) => (o.id === updated.id ? updated : o)))
    } catch (error) {
      setChangeError(message(error))
    } finally {
      setBusy('')
      setVersion((v) => v + 1)
    }
  }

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

  const Wrapper = embedded ? 'div' : 'main'
  return (
    <Wrapper className={embedded ? 'workspace-kitchen' : 'shell standalone'}>
      {embedded ? (
        <SectionHeading title="Kitchen and order management" refresh={() => setVersion((v) => v + 1)} />
      ) : (
        <StaffHeader kitchen refresh={() => setVersion((v) => v + 1)} />
      )}
      <p className="staff-live" role="status">
        <span className={!error ? 'online' : ''} />
        {loaded && !error ? 'Live updates · refreshes every few seconds' : 'Connecting to orders'}
      </p>
      {(error || changeError) && (
        <p role="alert" className="notice">
          {changeError || error}
        </p>
      )}
      {help.length > 0 && (
        <StaffRequestList requests={help} time={time} attend={attend} resolve={resolve} />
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
                  {order.allergy_verification && (
                    <p className={`allergy-banner ${order.allergy_verification.toLowerCase()}`} role="status">
                      {order.allergy_verification === 'PENDING'
                        ? 'Allergy verification required before preparing'
                        : order.allergy_verification === 'REJECTED'
                          ? 'Allergy check failed: service staff alerted'
                          : 'Allergy verification recorded'}
                    </p>
                  )}
                  <ul>
                    {order.items.map((line) => (
                      <li key={line.id}>
                        <strong>
                          {line.quantity} × {line.names['en-IN']}
                        </strong>
                        {line.instruction && <small className="preparation-note">{preparationLabel('en-IN', line.instruction)}</small>}
                        {line.allergy_check && (
                          <span className={`allergy-check ${line.allergy_check.status.toLowerCase()}`}>
                            Allergy ({line.allergy_check.allergens.replace(/_/g, ' ')}):{' '}
                            {line.allergy_check.status === 'PENDING'
                              ? 'not yet verified'
                              : `${line.allergy_check.status.toLowerCase()} by ${line.allergy_check.decided_by ?? 'staff'}`}
                            {line.allergy_check.status === 'PENDING' && canChange && order.status !== 'CANCELLED' && (
                              <span className="allergy-actions">
                                <button type="button" className="primary" disabled={Boolean(busy)}
                                  onClick={() => void verify(order, line.allergy_check!.id, 'VERIFIED')}>
                                  Verified safe to prepare
                                </button>
                                <button type="button" className="plain" disabled={Boolean(busy)}
                                  onClick={() => void verify(order, line.allergy_check!.id, 'REJECTED')}>
                                  Cannot make safely
                                </button>
                              </span>
                            )}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                  <div className="ticket-actions">
                    {(canChange ? transitions[status] : []).map((next) => (
                      <button
                        type="button"
                        className={next === 'CANCELLED' ? 'plain' : 'primary'}
                        key={next}
                        disabled={Boolean(busy) || (order.allergy_verification === 'PENDING' &&
                          ['PREPARING', 'READY', 'COMPLETED'].includes(next))}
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
    </Wrapper>
  )
}

/** A section heading inside the administrator workspace, with the section's own refresh. */
export function SectionHeading({ title, note, refresh }: { title: string; note?: string; refresh?: () => void }) {
  return (
    <div className="workspace-section-head">
      <div>
        <h2>{title}</h2>
        {note && <p className="muted">{note}</p>}
      </div>
      {refresh && (
        <button type="button" className="secondary" onClick={refresh}>
          <RefreshCw size={16} /> Refresh
        </button>
      )}
    </div>
  )
}

function StaffRequestList({
  requests,
  time,
  attend,
  resolve,
}: {
  requests: StaffRequest[]
  time: number
  attend: (request: StaffRequest) => void
  resolve: (request: StaffRequest) => void
}) {
  return (
    <section className="staff-help" aria-label="Tables asking for staff">
      <h2>Tables asking for staff</h2>
      <ul>
        {requests.map((request) => (
          <li key={request.id} data-attended={request.attended_at ? 'yes' : 'no'}>
            <strong>Table {request.table_number}</strong>{' '}
            {request.reason === 'confirmation'
              ? 'wants help confirming their order (not placed yet)'
              : 'asked for a staff member'}{' '}
            · requested {Math.max(0, Math.floor((time - Date.parse(request.created_at)) / 60000))} min ago
            {request.detail && <q className="staff-detail">{request.detail}</q>}
            {request.attended_at ? (
              <span className="staff-attended">{request.attended_by ?? 'Staff'} is on the way</span>
            ) : (
              <button type="button" className="secondary" onClick={() => void attend(request)}>
                On my way
              </button>
            )}
            <button type="button" onClick={() => void resolve(request)}>
              Resolved
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Open staff assistance requests on their own (the same API and list the kitchen board shows). */
export function StaffRequestsSection() {
  const [help, setHelp] = useState<StaffRequest[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState('')
  const [time, setTime] = useState(Date.now())
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let alive = true
    const refresh = () =>
      api<StaffRequest[]>('/staff-requests')
        .then((requests) => {
          if (!alive) return
          setHelp(requests)
          setLoaded(true)
          setError('')
          setTime(Date.now())
        })
        .catch((e) => alive && setError(message(e)))
    void refresh()
    const timer = setInterval(refresh, 2500)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [version])
  async function act(request: StaffRequest, action: 'attend' | 'resolve') {
    setError('')
    try {
      const updated = await api<StaffRequest>(`/staff-requests/${request.id}/${action}`, json('POST', {}))
      setHelp((current) =>
        action === 'resolve' ? current.filter((r) => r.id !== request.id) : current.map((r) => (r.id === request.id ? updated : r)),
      )
    } catch (e) {
      setError(message(e))
    }
  }
  return (
    <div>
      <SectionHeading
        title="Staff assistance requests"
        note="Tables that asked for a person, including help confirming an order. Refreshes every few seconds."
        refresh={() => setVersion((v) => v + 1)}
      />
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {help.length > 0 ? (
        <StaffRequestList
          requests={help}
          time={time}
          attend={(r) => void act(r, 'attend')}
          resolve={(r) => void act(r, 'resolve')}
        />
      ) : (
        <p className="muted panel staff-panel">{loaded ? 'No table is waiting for staff.' : 'Loading requests…'}</p>
      )}
    </div>
  )
}

type Summary = {
  status_counts: Partial<Record<Status, number>>
  confirmed_count: number
  confirmed_value_paise: number
  recent_orders: Order[]
}
type DishFields = Partial<Item> & { name?: string; aliases?: string[] }
const list = (text: string) =>
  [...new Set(text.split(/[,\n]/).map((part) => part.trim()).filter(Boolean))]
const optionLabel = (code: Preparation) => t('en-IN', code)

/** Add a dish, or edit one: only the English name, category and price are required (docs/MENU_MANAGEMENT.md). A new
 * dish is understood by voice, searched, recommended and sent to the kitchen from the next request on. */
function DishForm({
  item,
  categories,
  save,
  cancel,
  busy,
}: {
  item?: Item
  categories: Menu['categories']
  save: (fields: DishFields) => void
  cancel: () => void
  busy: boolean
}) {
  const [names, setNames] = useState<Record<string, string>>({ ...(item?.names ?? {}) })
  const [category, setCategory] = useState(item?.category ?? '')
  const [price, setPrice] = useState(item ? (item.price_paise / 100).toFixed(2) : '')
  const [description, setDescription] = useState(item?.description ?? '')
  const [diet, setDiet] = useState<Diet | ''>(item?.diet ?? '')
  const [ingredients, setIngredients] = useState(item?.ingredients.join(', ') ?? '')
  const [allergens, setAllergens] = useState(item?.allergens.join(', ') ?? '')
  const [options, setOptions] = useState<Preparation[]>(item?.customizations ?? [])
  const [aliases, setAliases] = useState('')
  const [available, setAvailable] = useState(true)
  const [problem, setProblem] = useState('')
  const [dietary, setDietary] = useState<DietaryValue | null>(null)
  const id = item?.id ?? 'new'
  function submit(event: FormEvent) {
    event.preventDefault()
    if (!/^\d{1,5}(?:\.\d{1,2})?$/.test(price) || Number(price) < 1) {
      setProblem('Enter the price in rupees, for example 80 or 79.50.')
      return
    }
    if (dietary?.problem) {
      setProblem(dietary.problem)
      return
    }
    setProblem('')
    const [rupees, paise = ''] = price.split('.')
    const localNames = Object.fromEntries(
      Object.entries(names).filter(([code, value]) => code !== 'en-IN' && value.trim()),
    )
    const fields: DishFields = {
      category,
      price_paise: Number(rupees) * 100 + Number(paise.padEnd(2, '0')),
      ingredients: list(ingredients),
      allergens: list(allergens),
      customizations: options,
      ...(diet ? { diet } : {}),
      ...(list(aliases).length ? { aliases: list(aliases) } : {}),
      // Sent only when the section was changed: an untouched form keeps the stored facts as they are.
      ...(dietary ? { nutrition: dietary.nutrition, food_info: dietary.food_info } : {}),
    }
    if (item) {
      save({
        ...fields,
        names: { ...localNames, 'en-IN': names['en-IN'].trim() } as Item['names'],
        ...(description.trim() ? { description: description.trim() } : {}),
      })
    } else {
      save({ ...fields, name: (names['en-IN'] ?? '').trim(), names: localNames as Item['names'],
        description: description.trim(), available })
    }
  }
  return (
    <form className="edit-form dish-form" onSubmit={submit} aria-label={item ? `Edit ${item.names['en-IN']}` : 'New dish'}>
      {(['en-IN', 'hi-IN', 'kn-IN'] as const).map((code, index) => (
        <label key={code}>
          {['Dish name (English) *', 'Hindi name', 'Kannada name'][index]}
          <input
            id={`${id}-${code}`}
            lang={code}
            required={code === 'en-IN'}
            maxLength={80}
            value={names[code] ?? ''}
            onChange={(e) => setNames({ ...names, [code]: e.target.value })}
          />
        </label>
      ))}
      <label>
        Category *
        <select required value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">Choose a category</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.names['en-IN']}
            </option>
          ))}
        </select>
      </label>
      <label>
        Price in rupees (₹) *
        <input required inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
      </label>
      <fieldset className="diet">
        <legend>Food type</legend>
        {(
          [
            ['veg', 'Vegetarian'],
            ['non_veg', 'Non-vegetarian'],
            ['egg', 'Contains egg'],
            ['', 'Not stated'],
          ] as const
        ).map(([value, label]) => (
          <label key={value || 'none'}>
            <input type="radio" name={`${id}-diet`} checked={diet === value} onChange={() => setDiet(value)} /> {label}
          </label>
        ))}
      </fieldset>
      <label className="edit-description">
        Description
        <textarea maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <label>
        Ingredients (comma-separated)
        <input maxLength={600} value={ingredients} onChange={(e) => setIngredients(e.target.value)} />
      </label>
      <label>
        Allergens (comma-separated)
        <input maxLength={300} value={allergens} onChange={(e) => setAllergens(e.target.value)} />
      </label>
      <label className="edit-description">
        Other names customers use, any language (comma-separated)
        <input
          maxLength={1000}
          placeholder="e.g. lassi, आम लस्सी, ಮಾವಿನ ಲಸ್ಸಿ"
          value={aliases}
          onChange={(e) => setAliases(e.target.value)}
        />
        {item?.aliases?.length ? <small className="muted">Already recognised: {item.aliases.join(', ')}</small> : null}
      </label>
      <fieldset className="edit-description preparation-options">
        <legend>Preparation options customers may ask for</legend>
        {preparations.map((code) => (
          <label key={code}>
            <input
              type="checkbox"
              checked={options.includes(code)}
              onChange={(e) =>
                setOptions(e.target.checked ? [...options, code] : options.filter((option) => option !== code))
              }
            />{' '}
            {optionLabel(code)}
          </label>
        ))}
      </fieldset>
      <DietaryFields id={id} nutrition={item?.nutrition} foodInfo={item?.food_info} onChange={setDietary} />
      {!item && (
        <label className="availability">
          <input type="checkbox" checked={available} onChange={(e) => setAvailable(e.target.checked)} /> Available now
        </label>
      )}
      {problem && (
        <p role="alert" className="notice edit-description">
          {problem}
        </p>
      )}
      <div className="edit-actions">
        <button className="primary" disabled={busy}>
          {item ? 'Save changes' : 'Add dish'}
        </button>
        <button type="button" className="plain" onClick={cancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

/** Restaurant overview: the recorded order counts, confirmed value and recent orders (GET /admin/summary). */
export function OverviewSection() {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let alive = true
    api<Summary>('/admin/summary')
      .then((stats) => {
        if (alive) {
          setSummary(stats)
          setError('')
        }
      })
      .catch((e) => alive && setError(message(e)))
    return () => {
      alive = false
    }
  }, [version])
  return (
    <div>
      <SectionHeading
        title="Restaurant overview"
        note="Recorded orders in this restaurant's database"
        refresh={() => setVersion((v) => v + 1)}
      />
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {!summary && !error && <p className="muted">Loading overview…</p>}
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
    </div>
  )
}

/** Menu management: administrators add, edit, archive and restore dishes; kitchen staff change availability only. */
export function MenuSection({ user }: { user: StaffUser }) {
  const isAdmin = user.permissions.includes('menu:edit')
  const [menu, setMenu] = useState<Menu | null>(null)
  const [category, setCategory] = useState('')
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')
  const [edit, setEdit] = useState('')
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let alive = true
    api<Menu>('/admin/menu')
      .then((items) => {
        if (alive) {
          setMenu(items)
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
  const [adding, setAdding] = useState(false)
  const [showArchived, setShowArchived] = useState(false)
  const [notice, setNotice] = useState('')
  async function change(request: () => Promise<Item | null>, done?: string) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await request()
      if (updated) {
        setMenu(
          (current) =>
            current && {
              ...current,
              items: current.items.some((i) => i.id === updated.id)
                ? current.items.map((i) => (i.id === updated.id ? updated : i))
                : [...current.items, updated],
            },
        )
      }
      if (done) setNotice(done)
      return true
    } catch (e) {
      setError(message(e))
      return false
    } finally {
      setBusy(false)
    }
  }
  async function save(id: string, fields: DishFields) {
    const saved = await change(() => api<Item>(`/admin/menu/${id}`, json('PATCH', fields)))
    if (saved && fields.names) setEdit('')
  }
  async function create(fields: DishFields) {
    const created = await change(
      () => api<Item>('/admin/menu', json('POST', fields)),
      `${fields.name} was added. Customers can order it by voice right away.`,
    )
    if (created) setAdding(false)
  }
  const archive = (item: Item, restore: boolean) =>
    change(
      () => api<Item>(`/admin/menu/${item.id}/${restore ? 'restore' : 'archive'}`, json('POST', {})),
      restore
        ? `${item.names['en-IN']} is back on the menu.`
        : `${item.names['en-IN']} was archived. Past orders keep it; customers no longer see it.`,
    )
  const items =
    menu?.items.filter(
      (i) =>
        Boolean(i.archived) === showArchived &&
        (!category || i.category === category) &&
        [...Object.values(i.names), i.description].some((value) =>
          value.toLowerCase().includes(search.toLowerCase().trim()),
        ),
    ) ?? []
  return (
    <div>
      <SectionHeading
        title="Menu management"
        note={isAdmin ? undefined : 'Kitchen accounts can change availability; administrators edit dishes.'}
        refresh={() => setVersion((v) => v + 1)}
      />
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      <section className="panel staff-panel">
        <div className="menu-heading">
          <h3>Dishes</h3>
          {isAdmin && !adding && (
            <button type="button" className="primary add-dish" onClick={() => setAdding(true)} disabled={!menu}>
              + Add New Dish
            </button>
          )}
        </div>
        {notice && (
          <p role="status" className="notice success">
            {notice}
          </p>
        )}
        {adding && menu && (
          <DishForm categories={menu.categories} save={(fields) => void create(fields)} cancel={() => setAdding(false)} busy={busy} />
        )}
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
          <label className="availability">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Show
            archived dishes
          </label>
        </div>
        {!items.length && <p className="muted">{menu ? 'No items match these filters.' : 'Loading menu…'}</p>}
        {items.map((item) => (
          <article className="admin-item" key={item.id}>
            <div>
              <h3>
                {item.names['en-IN']}
                {item.archived && <span className="tag"> Archived</span>}
              </h3>
              <p>{item.description}</p>
              {item.customizations.length > 0 && (
                <small className="muted">Options: {item.customizations.map(optionLabel).join(', ')}</small>
              )}
            </div>
            <strong>{money(item.price_paise)}</strong>
            {!item.archived && (
              <label className="availability">
                <input
                  type="checkbox"
                  checked={item.available}
                  disabled={busy}
                  onChange={(e) => void save(item.id, { available: e.target.checked })}
                />{' '}
                Available
              </label>
            )}
            {isAdmin && (
              <button type="button" className="secondary" disabled={busy} onClick={() => void archive(item, Boolean(item.archived))}>
                {item.archived ? 'Restore' : 'Archive'}
                <span className="sr-only"> {item.names['en-IN']}</span>
              </button>
            )}
            {isAdmin && (
              <button
                type="button"
                className="secondary"
                onClick={() => setEdit(edit === item.id ? '' : item.id)}
              >
                Edit<span className="sr-only"> {item.names['en-IN']}</span>
              </button>
            )}
            {edit === item.id && (
              <DishForm
                item={item}
                categories={menu?.categories ?? []}
                save={(fields) => void save(item.id, fields)}
                cancel={() => setEdit('')}
                busy={busy}
              />
            )}
          </article>
        ))}
      </section>
    </div>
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
          The Bengaluru Kitchen is fictional. Just speak: the language is detected automatically, or you can pick
          one from the language menu. English, Hindi and Kannada work offline; with the optional enhanced profile,
          Malayalam, Tamil, Telugu, Gujarati, Marathi, Bengali, Punjabi and Odia are offered too, marked experimental.
          Review your order before sending it to the kitchen. The demo has no payment or registration.
        </p>
        <h2>Speech and privacy</h2>
        <p>
          By default, speech is recognised on this server (Whisper and IndicConformer) and replies are spoken
          with local voices. The optional enhanced profile sends speech to Sarvam for recognition and regional
          voices; the restaurant decides whether to enable it. DineFlow never keeps recordings after processing.
          Optional browser speech may use an external service and requires your opt-in.
        </p>
        <h2>Prototype limits</h2>
        <p>
          Noise, accents and code-mixing can affect transcription. Check the visible transcript and edit it if
          needed. For allergies, verify ingredients and cross-contact with staff. Kitchen and management screens
          require a staff account.
        </p>
      </article>
    </main>
  )
}
