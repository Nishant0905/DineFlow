import { useCallback, useEffect, useRef, useState, type PointerEvent } from 'react'
import { Cpu, Radio, Wifi, WifiOff } from 'lucide-react'
import { ApiError, money } from './data'
import { isLang, languages } from './i18n'

/**
 * Screenless table device simulator (docs/DEVICE_MODE.md). SIMULATED HARDWARE: a browser stands in for a
 * speaker, a microphone and one button. Everything a customer needs is audible (cue tones and spoken replies);
 * the panels below the device are a diagnostic view for judges and developers, not for customers.
 *
 * One button, like the intended hardware:
 *   hold          -> push to talk (records while held)
 *   tap x3 fast   -> confirm the order under review (only while a review is active; the server checks the rest)
 *   tap x2 fast   -> cancel the review
 *   tap x1        -> repeat the last reply
 */
type Cue = 'listening' | 'thinking' | 'done' | 'question' | 'confirm' | 'ordered' | 'error' | 'staff'
type Confirmation = { review_id: string; expires_in: number; gesture: string } | null
type Turn = {
  cue: Cue
  transcript?: string
  assistant_message?: string
  error?: string
  audio_wav_base64?: string
  cart?: { items: { item_id: string; quantity: number; instruction: string }[]; total_paise: number }
  order?: { number: string; status: string } | null
  confirmation?: Confirmation
  replayed?: boolean
  code?: string
  dispatch?: { seconds: number; announcement_seconds?: number; hold_id?: string } | null
  state?: string
}
type DeviceInfo = { id: string; name: string; table_number: number | null; language: string }
type State = {
  device: DeviceInfo
  session_id: string
  cart: NonNullable<Turn['cart']> & { requires_confirmation: boolean }
  order: Turn['order']
  confirmation: Confirmation
  dispatch?: { seconds: number; hold_id?: string } | null
}
type Phase =
  | 'unpaired'
  | 'ready'
  | 'listening'
  | 'processing'
  | 'speaking'
  | 'awaiting_confirmation'
  | 'sending'
  | 'order_placed'
  | 'staff'
  | 'disconnected'
  | 'reconnecting'

const PHASE_TEXT: Record<Phase, string> = {
  unpaired: 'Not paired',
  ready: 'Ready',
  listening: 'Listening',
  processing: 'Processing',
  speaking: 'Speaking',
  awaiting_confirmation: 'Awaiting confirmation',
  sending: 'Sending soon · press twice to stop',
  order_placed: 'Order placed',
  staff: 'Staff assistance requested',
  disconnected: 'Disconnected',
  reconnecting: 'Reconnecting',
}
// Same tones as the reference client (scripts/device-client.py) and docs/DEVICE_MODE.md.
const TONES: Record<Cue, number[]> = {
  listening: [660, 880],
  thinking: [523],
  done: [784, 1047],
  question: [659, 784],
  confirm: [523, 659],
  ordered: [784, 1319],
  error: [330, 247],
  staff: [440, 554],
}
const TOKEN_KEY = 'dineflow-device-token'
const TAP_GAP_MS = 450
const HOLD_MS = 350

async function call<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/api/v1' + path, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.headers ?? {}) },
    signal: AbortSignal.timeout(45000),
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok && response.status !== 409) {
    throw new ApiError(body.detail ?? 'Request failed', body.code ?? 'request', response.status)
  }
  return body as T
}

export default function Device() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) ?? '')
  const [draft, setDraft] = useState('')
  const [state, setState] = useState<State | null>(null)
  const [phase, setPhase] = useState<Phase>(token ? 'reconnecting' : 'unpaired')
  const [last, setLast] = useState<Turn | null>(null)
  const [log, setLog] = useState<string[]>([])
  const [typed, setTyped] = useState('')
  const audio = useRef<AudioContext | null>(null)
  const recorder = useRef<MediaRecorder | null>(null)
  const armingRecording = useRef(false)
  const taps = useRef<number[]>([])
  const holdTimer = useRef<number>(0)
  const tapTimer = useRef<number>(0)
  const pressed = useRef(false)
  const lastAudio = useRef<string | undefined>(undefined)
  const dispatchTimer = useRef<number>(0)

  const note = useCallback((line: string) => {
    setLog((current) => [`${new Date().toLocaleTimeString()} ${line}`, ...current].slice(0, 30))
  }, [])

  const tone = useCallback(async (cue: Cue) => {
    audio.current ??= new AudioContext()
    const ctx = audio.current
    let at = ctx.currentTime
    for (const frequency of TONES[cue]) {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.frequency.value = frequency
      gain.gain.setValueAtTime(0.15, at)
      gain.gain.exponentialRampToValueAtTime(0.001, at + 0.14)
      osc.connect(gain).connect(ctx.destination)
      osc.start(at)
      osc.stop(at + 0.15)
      at += 0.16
    }
    await new Promise((resolve) => setTimeout(resolve, TONES[cue].length * 160))
  }, [])

  const play = useCallback(async (wav?: string) => {
    if (!wav) return
    audio.current ??= new AudioContext()
    const bytes = Uint8Array.from(atob(wav), (c) => c.charCodeAt(0))
    const buffer = await audio.current.decodeAudioData(bytes.buffer)
    const source = audio.current.createBufferSource()
    source.buffer = buffer
    source.connect(audio.current.destination)
    setPhase('speaking')
    document.documentElement.dataset.deviceSpeaking = 'true'
    await new Promise((resolve) => {
      source.onended = resolve
      source.start()
    })
    document.documentElement.dataset.deviceSpeaking = 'false'
  }, [])

  const settle = useCallback((turn: Turn, current: State | null) => {
    const live = (order?: Turn['order']) => order && order.status !== 'CANCELLED'
    if (turn.cue === 'ordered' || (live(turn.order) && !turn.confirmation && turn.cue !== 'error')) return 'order_placed'
    if (turn.cue === 'staff') return 'staff'
    if (turn.dispatch) return 'sending'
    if (turn.confirmation) return 'awaiting_confirmation'
    if (live(current?.order) && !turn.cart?.items.length) return 'order_placed'
    return 'ready'
  }, [])

  const recover = useCallback(async () => {
    if (!token) return
    try {
      const next = await call<State>('/device/state', token)
      setState(next)
      setPhase((p) =>
        p === 'reconnecting' || p === 'disconnected' || p === 'unpaired'
          ? next.dispatch
            ? 'sending'
            : next.confirmation
            ? 'awaiting_confirmation'
            : next.order && next.order.status !== 'CANCELLED' && !next.cart.items.length
              ? 'order_placed'
              : 'ready'
          : p,
      )
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        note('Token rejected (revoked or unknown). Pair again.')
        sessionStorage.removeItem(TOKEN_KEY)
        setToken('')
        setPhase('unpaired')
        return
      }
      setPhase((p) => (p === 'disconnected' ? 'reconnecting' : 'disconnected'))
    }
  }, [token, note])

  useEffect(() => {
    if (!token) return
    void recover()
    const timer = setInterval(() => void recover(), 4000)
    return () => clearInterval(timer)
  }, [token, recover])

  // A held order: when the stop window ends, ask the server to place it (it would anyway) and say the result.
  const finishHold = useCallback(async () => {
    const turn = await call<Turn>('/device/dispatch?speak=true', token, { method: 'POST' }).catch(() => null)
    if (!turn) {
      dispatchTimer.current = window.setTimeout(() => void finishHold(), 1500)
      return
    }
    if (turn.state === 'pending' && turn.dispatch) {
      dispatchTimer.current = window.setTimeout(() => void finishHold(), turn.dispatch.seconds * 1000 + 150)
      return
    }
    if (turn.state === 'none') return
    setLast(turn)
    note(`Hold ended → ${turn.cue}: ${turn.assistant_message ?? ''}`)
    await tone(turn.cue)
    lastAudio.current = turn.audio_wav_base64 ?? lastAudio.current
    await play(turn.audio_wav_base64)
    const next = await call<State>('/device/state', token).catch(() => null)
    if (next) setState(next)
    setPhase(settle(turn, next))
  }, [token, note, tone, play, settle])

  useEffect(() => {
    window.clearTimeout(dispatchTimer.current)
    if (phase !== 'sending') return
    // The announcement has already played by now; the rest of the window remains.
    const seconds = last?.dispatch
      ? last.dispatch.seconds - (last.dispatch.announcement_seconds ?? 0)
      : (state?.dispatch?.seconds ?? 0)
    dispatchTimer.current = window.setTimeout(() => void finishHold(), seconds * 1000 + 150)
    return () => window.clearTimeout(dispatchTimer.current)
  }, [phase]) // eslint-disable-line react-hooks/exhaustive-deps

  async function deliver(path: string, init: RequestInit, label: string) {
    // A dropped connection is retried with the same request id; the server replays instead of re-applying.
    setPhase('processing')
    await tone('thinking')
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const turn = await call<Turn>(path, token, init)
        setLast(turn)
        note(`${label} → ${turn.cue}${turn.replayed ? ' (replayed)' : ''}: ${turn.assistant_message ?? ''}`)
        await tone(turn.cue)
        lastAudio.current = turn.audio_wav_base64 ?? lastAudio.current
        await play(turn.audio_wav_base64)
        const next = await call<State>('/device/state', token).catch(() => state)
        if (next) setState(next)
        setPhase(settle(turn, next))
        return
      } catch (error) {
        if (error instanceof ApiError && error.status && error.status < 500) {
          note(`${label} refused: ${error.message}`)
          await tone('error')
          setPhase('ready')
          return
        }
        setPhase('reconnecting')
        note(`${label}: connection lost, retrying the same request (attempt ${attempt + 2})`)
        await new Promise((resolve) => setTimeout(resolve, 1500 * (attempt + 1)))
      }
    }
    setPhase('disconnected')
  }

  function turnForm(fields: Record<string, string | Blob>) {
    const form = new FormData()
    form.set('request_id', crypto.randomUUID())
    form.set('speak', 'true')
    for (const [key, value] of Object.entries(fields)) form.set(key, value)
    return { method: 'POST', body: form }
  }

  async function startRecording() {
    if (armingRecording.current) return
    armingRecording.current = true
    let interruptionId: string | null
    try {
      const holdId = state?.dispatch?.hold_id ?? last?.dispatch?.hold_id
      const result = await call<{ interruption_id: string | null }>('/device/dispatch/recording', token, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: crypto.randomUUID(), hold_id: phase === 'sending' ? holdId : undefined }),
        signal: AbortSignal.timeout(5000),
      })
      interruptionId = result.interruption_id
      if (interruptionId) {
        window.clearTimeout(dispatchTimer.current)
        setLast((turn) => turn && { ...turn, dispatch: null })
        setState((current) => current && { ...current, dispatch: null })
        setPhase('ready')
      }
    } catch {
      armingRecording.current = false
      note('Could not register the recording. Check the order status.')
      await tone('error')
      return
    }
    try {
      if (!pressed.current) return
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      if (!pressed.current) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      const chunks: Blob[] = []
      const media = new MediaRecorder(stream)
      media.ondataavailable = (event) => chunks.push(event.data)
      media.onstop = () => {
        stream.getTracks().forEach((track) => track.stop())
        const blob = new Blob(chunks, { type: media.mimeType })
        if (blob.size > 0) {
          const fields: Record<string, Blob | string> = { audio: new File([blob], 'turn.webm') }
          if (interruptionId) fields.interruption_id = interruptionId
          void deliver('/device/turn', turnForm(fields), 'Speech')
        }
      }
      recorder.current = media
      media.start()
      setPhase('listening')
      await tone('listening')
    } catch {
      note('Microphone unavailable in this browser.')
      await tone('error')
    } finally {
      armingRecording.current = false
    }
  }

  function gesture(kind: 'confirm_triple_press' | 'cancel_double_press') {
    const review = state?.confirmation ?? last?.confirmation
    const body = { request_id: crypto.randomUUID(), gesture: kind, review_id: review?.review_id, speak: true }
    void deliver(
      '/device/gesture',
      { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } },
      kind === 'confirm_triple_press' ? 'Triple press' : 'Double press',
    )
  }

  function pointerDown(event: PointerEvent) {
    event.preventDefault()
    pressed.current = true
    window.clearTimeout(tapTimer.current)
    holdTimer.current = window.setTimeout(() => {
      if (pressed.current) {
        taps.current = []
        void startRecording()
      }
    }, HOLD_MS)
  }

  function pointerUp() {
    pressed.current = false
    window.clearTimeout(holdTimer.current)
    if (recorder.current?.state === 'recording') {
      recorder.current.stop()
      recorder.current = null
      return
    }
    if (armingRecording.current) return
    taps.current.push(Date.now())
    tapTimer.current = window.setTimeout(() => {
      const count = taps.current.length
      taps.current = []
      // An ordinary push-to-talk press can never be read as a confirmation: only three separate quick taps are.
      if (count >= 3) gesture('confirm_triple_press')
      else if (count === 2) gesture('cancel_double_press')
      else void play(lastAudio.current).then(() => setPhase(settle(last ?? { cue: 'done' }, state)))
    }, TAP_GAP_MS)
  }

  function pair() {
    sessionStorage.setItem(TOKEN_KEY, draft.trim())
    setToken(draft.trim())
    setDraft('')
    setPhase('reconnecting')
  }

  if (!token) {
    return (
      <main className="shell standalone device-sim">
        <section className="panel">
          <h1>Table device simulator</h1>
          <p className="demo-banner">Simulated hardware. No physical device has been built or tested.</p>
          <p>
            Paste a device token. An administrator registers a device (and sees its token once) with{' '}
            <code>POST /api/v1/devices</code> or <code>scripts/device-client.py register</code>.
          </p>
          <label>
            Device token
            <input value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
          </label>
          <button className="primary" disabled={!draft.trim()} onClick={pair}>
            Pair simulator
          </button>
        </section>
      </main>
    )
  }

  const online = phase !== 'disconnected' && phase !== 'reconnecting'
  return (
    <main className="shell standalone device-sim">
      <p className="demo-banner">Simulated table device · browser audio stands in for the speaker, microphone and button</p>
      <section className="device-body" aria-label="Table device">
        <div className={`device-ring phase-${phase}`} role="status" aria-live="polite" data-phase={phase}>
          <span>{PHASE_TEXT[phase]}</span>
        </div>
        <button
          type="button"
          className="device-button"
          aria-label="Device button: hold to talk, tap three times to confirm, twice to cancel"
          onPointerDown={pointerDown}
          onPointerUp={pointerUp}
          onPointerLeave={() => pressed.current && pointerUp()}
          onContextMenu={(e) => e.preventDefault()}
        >
          <Radio size={28} />
        </button>
        <p className="device-help">Hold to talk · tap ×3 to confirm · tap ×2 to cancel · tap once to repeat</p>
      </section>

      <section className="panel device-diagnostics" aria-label="Diagnostic view">
        <h2>
          <Cpu size={18} /> Diagnostic view (not shown to customers)
        </h2>
        <dl>
          <dt>Device</dt>
          <dd>
            {state?.device.name ?? '…'} <code>{state?.device.id.slice(0, 8)}</code>
          </dd>
          <dt>Table</dt>
          <dd>{state?.device.table_number ?? 'unassigned'}</dd>
          <dt>Language</dt>
          <dd>
            {!state
              ? '…'
              : state.device.language === 'auto'
                ? 'Automatic detection'
                : isLang(state.device.language)
                  ? <span lang={state.device.language}>{languages[state.device.language]} ({state.device.language})</span>
                  : state.device.language}
          </dd>
          <dt>Connection</dt>
          <dd>
            {online ? <Wifi size={15} /> : <WifiOff size={15} />} {online ? 'online' : PHASE_TEXT[phase]}
          </dd>
          <dt>Cart</dt>
          <dd>
            {state?.cart.items.length
              ? state.cart.items.map((i) => `${i.quantity} × ${i.item_id}${i.instruction ? ` (${i.instruction})` : ''}`).join(', ') +
                ` · ${money(state.cart.total_paise)}`
              : 'empty'}
          </dd>
          <dt>Review</dt>
          <dd>
            {state?.confirmation
              ? `awaiting consent · gesture valid ${state.confirmation.expires_in}s · review ${state.confirmation.review_id}`
              : 'none'}
          </dd>
          <dt>Latest order</dt>
          <dd>{state?.order ? `${state.order.number} · ${state.order.status}` : 'none'}</dd>
          <dt>Last heard</dt>
          <dd>{last?.transcript ?? '—'}</dd>
          <dt>Last reply</dt>
          <dd>{last?.assistant_message ?? '—'}</dd>
        </dl>
        <form
          className="device-typed"
          onSubmit={(e) => {
            e.preventDefault()
            if (!typed.trim()) return
            void deliver('/device/turn', turnForm({ text: typed.trim() }), `Typed "${typed.trim()}"`)
            setTyped('')
          }}
        >
          <label>
            Typed test input (diagnostic; can build a cart but can never confirm)
            <input value={typed} onChange={(e) => setTyped(e.target.value)} />
          </label>
          <button className="secondary">Send</button>
        </form>
        <label className="device-file">
          Send a recording file (diagnostic)
          <input
            type="file"
            accept="audio/*"
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) void deliver('/device/turn', turnForm({ audio: file }), `File ${file.name}`)
              e.target.value = ''
            }}
          />
        </label>
        <div className="device-actions">
          <button
            type="button"
            className="plain"
            onClick={() =>
              void call('/device/new-party', token, { method: 'POST' }).then(() => {
                note('New party: next turn starts a fresh session.')
                setLast(null)
                void recover()
                setPhase('ready')
              })
            }
          >
            New party
          </button>
          <button
            type="button"
            className="plain"
            onClick={() => {
              sessionStorage.removeItem(TOKEN_KEY)
              setToken('')
              setState(null)
              setPhase('unpaired')
            }}
          >
            Unpair
          </button>
        </div>
        <h3>Event log</h3>
        <ol className="device-log">
          {log.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ol>
      </section>
    </main>
  )
}
