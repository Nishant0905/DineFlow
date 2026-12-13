import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { LockKeyhole, LogOut } from 'lucide-react'
import { ApiError, api, json } from './data'

export type StaffRole = 'admin' | 'kitchen' | 'service'
export type StaffUser = { username: string; role: StaffRole; demo: boolean; permissions: string[] }

const roleName: Record<StaffRole, string> = { admin: 'Administrator', kitchen: 'Kitchen staff', service: 'Service staff' }
const errorText = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong.')

/**
 * Staff screens render only for a signed-in staff member whose role may use them. This is a convenience for
 * people: the server enforces every permission on its own, whatever this component shows or hides.
 */
export function StaffGate({ roles, children }: { roles: StaffRole[]; children: (user: StaffUser) => ReactNode }) {
  const [user, setUser] = useState<StaffUser | null>(null)
  const [state, setState] = useState<'loading' | 'login' | 'setup' | 'ready'>('loading')
  const [demo, setDemo] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [canSetUp, setCanSetUp] = useState(false)

  const load = useCallback(async () => {
    try {
      setUser(await api<StaffUser>('/staff/me'))
      setState('ready')
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 401) {
        setError(errorText(e))
        setState('login')
        return
      }
      const setup = await api<{ required: boolean; demo: boolean }>('/staff/setup').catch(() => ({
        required: false,
        demo: false,
      }))
      setDemo(setup.demo)
      setCanSetUp(setup.required)
      // With demo accounts on, signing in is the usual path; creating the real administrator stays available.
      setState(setup.required && !setup.demo ? 'setup' : 'login')
    }
  }, [])
  useEffect(() => {
    void load()
  }, [load])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      if (state === 'setup') {
        await api('/staff/setup', json('POST', { setup_code: code, username, password }))
      } else {
        await api('/staff/login', json('POST', { username, password }))
      }
      setPassword('')
      setCode('')
      await load()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (state === 'loading') return <main className="shell standalone" aria-busy="true" />
  if (state === 'ready' && user) {
    if (!roles.includes(user.role)) {
      return (
        <main className="shell standalone">
          <section className="panel staff-signin">
            <h1>Not available for your role</h1>
            <p>
              You are signed in as {user.username} ({roleName[user.role]}). Ask an administrator if you need this
              screen.
            </p>
            <SignOut user={user} onSignedOut={() => void load()} />
          </section>
        </main>
      )
    }
    return (
      <>
        <div className="shell staff-session" role="status">
          {user.demo && (
            <strong className="demo-banner">
              DEMO ACCOUNT · local demonstration only, its password is public
            </strong>
          )}
          <span>
            Signed in as <strong>{user.username}</strong> · {roleName[user.role]}
          </span>
          <SignOut user={user} onSignedOut={() => void load()} />
        </div>
        {children(user)}
      </>
    )
  }
  const setup = state === 'setup'
  return (
    <main className="shell standalone">
      <form className="panel staff-signin" onSubmit={(e) => void submit(e)}>
        <span className="tile">
          <LockKeyhole size={22} />
        </span>
        <h1>{setup ? 'Create the first administrator' : 'Staff sign in'}</h1>
        <p className="muted">
          {setup
            ? 'No staff account exists yet. Enter the one-time setup code printed in the DineFlow server log (docker compose logs), then choose an administrator username and password.'
            : 'Kitchen, service and management screens are for restaurant staff.'}
        </p>
        {demo && !setup && (
          <p className="demo-banner">
            Demo mode is on: demo-admin, demo-kitchen and demo-service accounts exist (passwords in docs/SECURITY.md).
          </p>
        )}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        {setup && (
          <label>
            Setup code
            <input required autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
        )}
        <label>
          Username
          <input required autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label>
          Password
          <input
            required
            type="password"
            minLength={setup ? 10 : 1}
            autoComplete={setup ? 'new-password' : 'current-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button className="primary" disabled={busy}>
          {setup ? 'Create administrator' : 'Sign in'}
        </button>
        {canSetUp && (
          <button type="button" className="plain" onClick={() => setState(setup ? 'login' : 'setup')}>
            {setup ? 'Sign in with an existing account' : 'Create the first administrator'}
          </button>
        )}
      </form>
    </main>
  )
}

function SignOut({ user, onSignedOut }: { user: StaffUser; onSignedOut: () => void }) {
  return (
    <button
      type="button"
      className="plain"
      onClick={() => void api('/staff/logout', json('POST', {})).finally(onSignedOut)}
    >
      <LogOut size={15} /> Sign out<span className="sr-only"> {user.username}</span>
    </button>
  )
}
