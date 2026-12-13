import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  BarChart3,
  Bell,
  ChefHat,
  Cpu,
  Gauge,
  LayoutDashboard,
  Microscope,
  Settings,
  Table2,
  UtensilsCrossed,
  Wallet,
} from 'lucide-react'
import { Link, NavLink, useParams } from 'react-router-dom'
import { api, json, type LanguageMode } from './data'
import { languages } from './i18n'
import { AnalyticsSection, ApiUsageSection } from './Analytics'
import { InspectorBoard } from './Inspector'
import { LanguageAdmin } from './LanguageSupport'
import { KitchenBoard, MenuSection, OverviewSection, SectionHeading, StaffHeader, StaffRequestsSection } from './Staff'
import { StaffGate, type StaffUser } from './StaffAuth'

/**
 * The administrator workspace behind the Manage button (/admin, /admin/<section>). One staff sign-in (the server's
 * session cookie) serves every section; each section reuses an existing screen and API. The sidebar only offers a
 * section when the signed-in role has its permission, and the server enforces every permission on its own.
 * /kitchen and /inspect stay as standalone pages for compatibility.
 */

type Section = {
  id: string
  label: string
  icon: typeof Gauge
  /** Server permission the section needs; null when the capability does not exist in this release. */
  permission: string | null
  note?: string
  render?: (user: StaffUser) => ReactNode
}

const SECTIONS: Section[] = [
  { id: 'overview', label: 'Restaurant overview', icon: Gauge, permission: 'summary', render: () => <OverviewSection /> },
  { id: 'analytics', label: 'Restaurant analytics', icon: BarChart3, permission: 'analytics:read', render: () => <AnalyticsSection /> },
  { id: 'menu', label: 'Menu management', icon: UtensilsCrossed, permission: 'menu:read', render: (user) => <MenuSection user={user} /> },
  { id: 'inspector', label: 'Intelligence Inspector', icon: Microscope, permission: 'inspector:read', render: () => <InspectorBoard embedded /> },
  { id: 'kitchen', label: 'Kitchen and orders', icon: ChefHat, permission: 'orders:read', render: (user) => <KitchenBoard user={user} embedded /> },
  {
    id: 'tables',
    label: 'Tables and sessions',
    icon: Table2,
    permission: null,
    note:
      'Not available in this release: there is no table or session management API. Sessions open from the customer ' +
      'screen and expire on their own; a device table can start a new party under Device management, and recent ' +
      'sessions are visible in the Intelligence Inspector.',
  },
  { id: 'requests', label: 'Staff assistance', icon: Bell, permission: 'staff_requests', render: () => <StaffRequestsSection /> },
  { id: 'devices', label: 'Device management', icon: Cpu, permission: 'devices:manage', render: () => <DevicesSection /> },
  { id: 'usage', label: 'API usage and budget', icon: Wallet, permission: 'analytics:read', render: () => <ApiUsageSection /> },
  { id: 'settings', label: 'Settings', icon: Settings, permission: 'menu:read', render: (user) => <SettingsSection user={user} /> },
]

export function Admin() {
  // Administrators get every section; kitchen accounts keep what /admin gave them before (menu availability and
  // read-only settings) plus the kitchen board and staff requests. Service accounts are refused, as before.
  return <StaffGate roles={['admin', 'kitchen']}>{(user) => <Workspace user={user} />}</StaffGate>
}

function Workspace({ user }: { user: StaffUser }) {
  const { section: wanted } = useParams()
  const allowed = (s: Section) => s.permission !== null && user.permissions.includes(s.permission)
  const fallback = SECTIONS.find(allowed)!
  const current = wanted ? SECTIONS.find((s) => s.id === wanted) : fallback
  useEffect(() => {
    if (current) document.title = `${current.label} · DineFlow`
    return () => {
      document.title = 'DineFlow'
    }
  }, [current])
  return (
    <main className="shell standalone workspace">
      <StaffHeader />
      <div className="workspace-layout">
        <nav className="panel workspace-nav" aria-label="Administration sections">
          <ul>
            {SECTIONS.map((s) => {
              const Icon = s.icon
              if (s.permission === null) {
                return (
                  <li key={s.id}>
                    <span className="workspace-link unavailable" aria-disabled="true" title={s.note}>
                      <Icon size={17} aria-hidden /> {s.label}
                      <small>Not in this release</small>
                    </span>
                  </li>
                )
              }
              if (!allowed(s)) return null
              return (
                <li key={s.id}>
                  <NavLink
                    to={`/admin/${s.id}`}
                    className={({ isActive }) =>
                      isActive || (!wanted && s.id === fallback.id) ? 'workspace-link active' : 'workspace-link'
                    }
                    aria-current={s.id === current?.id ? 'page' : undefined}
                  >
                    <Icon size={17} aria-hidden /> {s.label}
                  </NavLink>
                </li>
              )
            })}
          </ul>
          <Link to="/" className="workspace-link back">
            <LayoutDashboard size={17} aria-hidden /> Back to customer ordering
          </Link>
        </nav>
        <div className="workspace-main" id="workspace-section">
          {!current ? (
            <section className="panel staff-panel">
              <h2>Section not found</h2>
              <p className="muted">Choose a section from the list.</p>
            </section>
          ) : current.permission === null ? (
            <section className="panel staff-panel">
              <h2>{current.label}</h2>
              <p>{current.note}</p>
            </section>
          ) : !allowed(current) ? (
            <section className="panel staff-panel">
              <h2>Not available for your role</h2>
              <p className="muted">
                {current.label} needs an administrator account. You are signed in as {user.username}.
              </p>
            </section>
          ) : (
            current.render!(user)
          )}
        </div>
      </div>
    </main>
  )
}

function SettingsSection({ user }: { user: StaffUser }) {
  return (
    <div>
      <SectionHeading
        title="Settings"
        note="Languages and voices offered to customers. Other deployment settings are environment variables (docs/DEPLOYMENT_PROFILES.md)."
      />
      <LanguageAdmin canEdit={user.permissions.includes('menu:edit')} />
    </div>
  )
}

type Device = {
  id: string
  name: string
  table_number: number | null
  status: string
  language: string
  session_id: string | null
  created_at: string
  last_seen: string | null
}

const when = (value: string | null) =>
  value ? new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : '—'
const problem = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

/** Screenless table devices (docs/DEVICE_MODE.md): register, assign to a table, start a new party, revoke. */
function DevicesSection() {
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)
  const [name, setName] = useState('')
  const [table, setTable] = useState('')
  const [language, setLanguage] = useState<LanguageMode>('auto')
  const [token, setToken] = useState<{ name: string; token: string } | null>(null)
  useEffect(() => {
    let alive = true
    api<Device[]>('/devices')
      .then((rows) => {
        if (alive) {
          setDevices(rows)
          setError('')
        }
      })
      .catch((e) => alive && setError(problem(e)))
    return () => {
      alive = false
    }
  }, [version])
  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await action()
      setVersion((v) => v + 1)
      return true
    } catch (e) {
      setError(problem(e))
      return false
    } finally {
      setBusy(false)
    }
  }
  async function register(event: FormEvent) {
    event.preventDefault()
    const body = { name: name.trim(), language, ...(table ? { table_number: Number(table) } : {}) }
    await run(async () => {
      const made = await api<Device & { token: string }>('/devices', json('POST', body))
      setToken({ name: made.name, token: made.token })
      setName('')
      setTable('')
    })
  }
  function assign(device: Device) {
    const answer = window.prompt(`Table number for ${device.name} (moving starts a fresh session):`, String(device.table_number ?? ''))
    if (!answer) return
    void run(() => api(`/devices/${device.id}`, json('PATCH', { table_number: Number(answer) })))
  }
  function revoke(device: Device) {
    if (!window.confirm(`Revoke ${device.name}? Its token stops working immediately.`)) return
    void run(() => api(`/devices/${device.id}/revoke`, json('POST', {})))
  }
  return (
    <div>
      <SectionHeading
        title="Device management"
        note="Screenless table devices. A token is shown once at registration; only its hash is stored."
        refresh={() => setVersion((v) => v + 1)}
      />
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {token && (
        <p role="status" className="notice success device-token">
          Token for {token.name} (copy it now, it is not shown again): <code>{token.token}</code>
        </p>
      )}
      <section className="panel staff-panel">
        <h3>Register a device</h3>
        <form className="device-register" onSubmit={(e) => void register(e)}>
          <label>
            Name
            <input required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Table (optional)
            <input inputMode="numeric" pattern="[0-9]*" value={table} onChange={(e) => setTable(e.target.value)} />
          </label>
          <label>
            Language
            <select value={language} onChange={(e) => setLanguage(e.target.value as LanguageMode)}>
              <option value="auto">Automatic</option>
              {Object.entries(languages).map(([code, label]) => (
                <option key={code} value={code}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <button className="primary" disabled={busy}>
            Register device
          </button>
        </form>
        <p className="muted small">
          Try a registered device in the <Link to="/device">device simulator</Link>.
        </p>
      </section>
      <section className="panel staff-panel">
        <h3>Registered devices</h3>
        {!devices ? (
          <p className="muted">Loading devices…</p>
        ) : devices.length === 0 ? (
          <p className="muted">No devices are registered.</p>
        ) : (
          <table className="usage-table devices-table">
            <thead>
              <tr>
                <th scope="col">Device</th>
                <th scope="col">Table</th>
                <th scope="col">Language</th>
                <th scope="col">Status</th>
                <th scope="col">Last seen</th>
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {devices.map((device) => (
                <tr key={device.id}>
                  <th scope="row">{device.name}</th>
                  <td>{device.table_number ?? 'Not assigned'}</td>
                  <td>{device.language === 'auto' ? 'Automatic' : (languages as Record<string, string>)[device.language] ?? device.language}</td>
                  <td>{device.status === 'REVOKED' ? 'Revoked' : 'Active'}</td>
                  <td>{when(device.last_seen)}</td>
                  <td className="device-actions">
                    {device.status !== 'REVOKED' && (
                      <>
                        <button type="button" className="secondary" disabled={busy} onClick={() => assign(device)}>
                          Assign table<span className="sr-only"> for {device.name}</span>
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          disabled={busy || device.table_number === null}
                          onClick={() => void run(() => api(`/devices/${device.id}/new-party`, json('POST', {})))}
                        >
                          New party<span className="sr-only"> at {device.name}</span>
                        </button>
                        <button type="button" className="plain" disabled={busy} onClick={() => revoke(device)}>
                          Revoke<span className="sr-only"> {device.name}</span>
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}
