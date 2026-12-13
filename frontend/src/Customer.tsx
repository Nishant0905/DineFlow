import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  AudioLines,
  Check,
  CircleAlert,
  Globe2,
  Keyboard,
  Mic,
  Minus,
  Plus,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Square,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import {
  ApiError,
  api,
  json,
  money,
  type Capability,
  type Cart,
  type DispatchResult,
  type Item,
  type Lang,
  type LanguageMode,
  type Menu,
  type Order,
  type Reply,
  type Transcript,
  localName,
} from './data'
import { hasCopy, hasLocalCopy, languageStatus, languages, preparationLabel, t } from './i18n'
import { ItemCard, MenuTitle, StatusPill } from './components'
import { browserSpeechAvailable, useVoice } from './useVoice'
import { VoiceDiagnostics, type VoiceAttempt } from './VoiceDiagnostics'

const empty: Cart = { items: [], version: 0, total_paise: 0, requires_confirmation: false }
// A known error in a language without interface copy for it: the server's message, which is localized for
// cloud-assisted languages (main.in_customer_language), rather than English interface copy.
const formatError = (error: unknown, lang: Lang) =>
  error instanceof ApiError
    ? hasCopy(error.code)
      ? hasLocalCopy(lang, error.code) || !error.message
        ? t(lang, error.code)
        : error.message
      : lang === 'en-IN'
        ? error.message
        : t(lang, 'generic')
    : t(lang, 'generic')

type LocaleProps = {
  lang: Lang
  mode: LanguageMode
  onResolved: (language: Lang) => void
  onFreshSession: () => void
}

export default function Customer(props: LocaleProps) {
  const [params] = useSearchParams()
  const [fresh, setFresh] = useState(0)
  const code = params.get('table') ?? '4'
  const valid = /^(?:[1-9]|1[0-2])$/.test(code)
  return valid ? (
    <TableOrder
      {...props}
      key={`${code}-${fresh}`}
      table={Number(code)}
      diagnostics={params.get('voice-test') === '1'}
      onFreshSession={() => {
        sessionStorage.removeItem(`dineflow-table-${code}`)
        props.onFreshSession()
        setFresh((value) => value + 1)
      }}
    />
  ) : (
    <main className="shell standalone">
      <p role="alert">{t(props.lang, 'invalidTable')}</p>
      <Link className="primary" to="/?table=4">
        {t(props.lang, 'defaultTable')}
      </Link>
    </main>
  )
}

function TableOrder({ table, lang, mode, onResolved, onFreshSession, diagnostics }: LocaleProps & { table: number; diagnostics: boolean }) {
  const [handsFree, setHandsFree] = useState(false)
  const [attempt, setAttempt] = useState<VoiceAttempt | null>(null)
  const [menu, setMenu] = useState<Menu | null>(null)
  const [cap, setCap] = useState<Capability | null>(null)
  const [session, setSession] = useState('')
  const [cart, setCart] = useState<Cart>(empty)
  const [order, setOrder] = useState<Order | null>(null)
  const [replies, setReplies] = useState<Reply[]>([])
  const [category, setCategory] = useState('')
  const [externalOptIn, setExternal] = useState(false)
  const external = diagnostics && externalOptIn
  const [draft, setDraft] = useState('')
  const [textOpen, setTextOpen] = useState(false)
  const [review, setReview] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [init, setInit] = useState(0)
  const [busy, setBusy] = useState(false)
  // Pre-dispatch hold after spoken consent: the deadline (client clock) and a ticking "now" for the countdown.
  const [holdUntil, setHoldUntil] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const holdBusy = useRef(false)
  const holdRevision = useRef(0)
  const confirmButton = useRef<HTMLButtonElement>(null)
  const action = useRef(false)
  const input = useRef<HTMLInputElement>(null)
  const key = `dineflow-table-${table}`
  const selectedMode = useRef(mode)
  selectedMode.current = mode
  const latest = replies.at(-1)
  const words = (key: Parameters<typeof t>[1]) => t(lang, key)

  useEffect(() => {
    let alive = true
    async function loadSession() {
      try {
        const existing = sessionStorage.getItem(key)
        if (existing) {
          try {
            const recovered = await api<Cart & { order: Order | null; table_number: number; language: Lang }>(
              `/sessions/${existing}/cart`,
            )
            if (recovered.table_number === table) {
              if (alive) {
                setCart(recovered)
                setOrder(recovered.order)
                if (recovered.dispatch_in != null) setHoldUntil(Date.now() + recovered.dispatch_in * 1000)
                if (selectedMode.current === 'auto') onResolved(recovered.language)
                setSession(existing)
              }
              return
            }
          } catch (e) {
            if (!(e instanceof ApiError) || (e.status !== 404 && e.status !== 422)) throw e
          }
        }
        const created = await api<{ session_id: string; cart: Cart }>(
          '/sessions',
          json('POST', { table_number: table, language: mode }),
        )
        if (alive) {
          sessionStorage.setItem(key, created.session_id)
          setCart(created.cart)
          setSession(created.session_id)
        }
      } catch (e) {
        if (alive) setError(e)
      }
    }
    void loadSession()
    const getMenu = () =>
      api<Menu>('/restaurants/1/menu').then((data) => {
        if (alive) setMenu(data)
      })
    void getMenu().catch((e) => {
      if (alive) setError(e)
    })
    const refresh = () => {
      void api<Capability>('/capabilities')
        .then((data) => {
          if (alive) setCap(data)
        })
        .catch(() => {})
      void getMenu().catch(() => {})
    }
    void api<Capability>('/capabilities')
      .then((data) => {
        if (alive) setCap(data)
      })
      .catch(() => {})
    const timer = setInterval(refresh, 5000)
    return () => {
      alive = false
      clearInterval(timer)
    }
    // Changing the display language preserves the table's session and cart.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, table, init])

  const orderId = order?.id
  useEffect(() => {
    if (!orderId || !session) return
    // The tracking page finds an order through the session that placed it; nothing else can read it.
    sessionStorage.setItem(`dineflow-order-${orderId}`, session)
    let alive = true
    const refresh = () =>
      api<Order>(`/sessions/${session}/orders/${orderId}`)
        .then((data) => {
          if (alive) setOrder(data)
        })
        .catch(() => {})
    const timer = setInterval(refresh, 2500)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [orderId, session])

  async function send(text: string, source: 'local' | 'browser' | 'text' = 'text', confirmed = false,
    spokenLanguage?: Lang, receipt?: string, interruption?: string) {
    if (action.current || !session || !text.trim()) return
    action.current = true
    setBusy(true)
    setError(null)
    try {
      const result = await api<Reply>(
        '/conversations/message',
        json('POST', {
          session_id: session,
          text: text.trim(),
          language: mode,
          spoken_language: spokenLanguage,
          diagnostics,
          source,
          confirmation_confident: confirmed,
          confirmation_receipt: receipt,
          interruption_id: interruption,
          request_id: crypto.randomUUID(),
        }),
      )
      setCart(result.cart)
      setHoldUntil(result.dispatch ? Date.now() + result.dispatch.seconds * 1000 : null)
      if (selectedMode.current === 'auto') onResolved(result.language)
      if (diagnostics && source !== 'text')
        setAttempt(
          (previous) =>
            previous && {
              ...previous,
              actualIntent: result.intent,
              clarification: result.requires_clarification,
              cart: auditCart(result.cart),
              interpretation: result.diagnostics,
              replyLanguage: result.language,
              confirmation: result.cart.requires_confirmation,
            },
        )
      if (result.order) setOrder(result.order)
      setReplies((old) => [...old.slice(-19), result])
      setReview('')
      setDraft('')
      if (selectedMode.current === 'auto' || selectedMode.current === result.language) {
        voice.speak(result.speech_text ?? result.assistant_message, result.speech_language ?? result.language)
      }
    } catch (e) {
      if (e instanceof ApiError && e.code === 'uncertain_confirmation') {
        showDraft(text)
        if (diagnostics) setAttempt((previous) => previous && { ...previous, reviewRequired: true })
      } else {
        setHandsFree(false)
        setError(e)
        // Never leave a stale cart on screen after a failed turn: show what the server actually holds.
        void api<Cart>(`/sessions/${session}/cart`).then(setCart).catch(() => {})
      }
    } finally {
      action.current = false
      setBusy(false)
      voice.complete()
    }
  }

  async function settleHold(stop: boolean) {
    if (!session || holdBusy.current) return
    holdBusy.current = true
    const revision = holdRevision.current
    try {
      const result = await api<DispatchResult>(`/sessions/${session}/dispatch${stop ? '/stop' : ''}`, json('POST', {}))
      if (revision !== holdRevision.current) return
      setCart(result.cart)
      if (result.state === 'pending' && result.dispatch) {
        setHoldUntil(Date.now() + result.dispatch.seconds * 1000)
        return
      }
      setHoldUntil(null)
      if (result.order) setOrder(result.order)
      if (result.assistant_message) {
        const reply: Reply = {
          intent: stop ? 'STOP_DISPATCH' : 'DISPATCH',
          language: result.language,
          transcript: stop ? words('stopSending') : '',
          assistant_message: result.assistant_message,
          speech_text: result.speech_text ?? undefined,
          speech_language: result.speech_language,
          cart: result.cart,
          recommended_items: [],
          order: result.order,
          requires_confirmation: false,
          requires_clarification: false,
        }
        setReplies((old) => [...old.slice(-19), reply])
        voice.speak(result.speech_text ?? result.assistant_message, result.speech_language ?? result.language)
      }
    } catch (e) {
      setError(e)
    } finally {
      holdBusy.current = false
    }
  }

  useEffect(() => {
    if (holdUntil === null) return
    const timer = window.setInterval(() => setNow(Date.now()), 250)
    const due = window.setTimeout(() => void settleHold(false), Math.max(0, holdUntil - Date.now()) + 150)
    return () => {
      clearInterval(timer)
      clearTimeout(due)
    }
  }, [holdUntil, session]) // eslint-disable-line react-hooks/exhaustive-deps

  function auditCart(value: Cart) {
    return value.items.map((line) => ({
      item: line.item_id,
      quantity: line.quantity,
      instruction: line.instruction,
    }))
  }

  function showDraft(text: string) {
    setHandsFree(false)
    setReview(text)
    setDraft(text)
    setTextOpen(true)
    requestAnimationFrame(() => input.current?.focus())
  }

  const voice = useVoice(lang, mode, session, diagnostics, cap, async (value: Transcript, source) => {
    if (diagnostics)
      setAttempt({
        transcript: value.transcript,
        latencyMs: value.transcription_ms ?? null,
        actualIntent: null,
        clarification: false,
        cart: auditCart(cart),
        reviewRequired: value.needs_review,
        provider: value.provider,
        decodedLanguage: value.language,
        speech: value.diagnostics,
        consent: value.consent_report,
        cartBefore: auditCart(cart),
      })
    if (value.needs_review) {
      showDraft(value.transcript)
      voice.complete()
      return
    }
    await send(value.transcript, source, value.confirmation_confident, value.language, value.confirmation_receipt,
      value.interruption_id)
  }, async () => {
    if (!session) return
    // Another view of this session may have armed a hold since this tab last read the cart.
    const result = await api<{ interruption_id: string | null; cart: Cart }>(
      `/sessions/${session}/dispatch/recording`, json('POST', { request_id: crypto.randomUUID(), hold_id: cart.hold_id }),
    )
    if (result.interruption_id) {
      holdRevision.current++
      setCart(result.cart)
      setHoldUntil(null)
    }
    return result.interruption_id ?? undefined
  })

  useEffect(() => {
    voice.cancel()
    setHandsFree(false)
    setReview('')
    setDraft('')
  }, [mode, voice.cancel])
  useEffect(() => {
    if (voice.error) {
      setHandsFree(false)
      // Spoken demonstration mode: the customer is talking, so the request for one more "Yes, confirm" is spoken too.
      if (voice.error === 'consent_recheck') {
        // The button is offered first and focused; one more spoken "Yes, confirm" still works (docs/REAL_WORLD_VOICE.md).
        confirmButton.current?.focus()
        voice.speak(words('consent_recheck'), lang)
      }
      if (diagnostics)
        setAttempt({
          transcript: voice.errorReport?.transcript ?? '',
          latencyMs: null,
          actualIntent: null,
          clarification: false,
          cart: auditCart(cart),
          reviewRequired: false,
          error: voice.error,
          consent: voice.errorReport ?? undefined,
        })
    }
  }, [voice.error]) // Snapshot the cart when this audio attempt fails.

  useEffect(() => {
    if (!diagnostics && (handsFree || externalOptIn)) {
      setHandsFree(false)
      setExternal(false)
      voice.cancel()
    }
  }, [diagnostics, handsFree, externalOptIn, voice.cancel])

  useEffect(() => {
    const stop = () => {
      if (document.hidden) setHandsFree(false)
    }
    document.addEventListener('visibilitychange', stop)
    return () => document.removeEventListener('visibilitychange', stop)
  }, [])

  useEffect(() => {
    if (
      !diagnostics ||
      !handsFree ||
      !session ||
      busy ||
      review ||
      external ||
      !cap?.speech.available ||
      voice.phase !== 'ready' ||
      document.hidden
    )
      return
    const timer = window.setTimeout(() => void voice.start(false, true), 500)
    return () => clearTimeout(timer)
  }, [diagnostics, handsFree, session, busy, review, external, cap, voice.phase])

  const working = ['requesting', 'listening', 'processing'].includes(voice.phase)
  const blocked = !session || busy || working
  const visible = menu?.items.filter((item) => !category || item.category === category) ?? []
  const recommendations =
    latest?.recommended_items.map((item) => menu?.items.find((current) => current.id === item.id) ?? item) ??
    []
  const voiceLabel = (
    {
      ready: 'mic',
      requesting: 'requesting',
      listening: 'listening',
      processing: 'processing',
      responding: 'responding',
      error: 'retry',
    } as const
  )[voice.phase]
  const count = cart.items.reduce((sum, i) => sum + i.quantity, 0)

  async function changeCart(path: string, method: string, body?: unknown) {
    if (action.current || blocked) return
    action.current = true
    setBusy(true)
    setError(null)
    try {
      setCart(await api<Cart>(`/sessions/${session}/cart/items${path}`, json(method, body)))
    } catch (e) {
      setError(e)
    } finally {
      action.current = false
      setBusy(false)
    }
  }
  const add = (id: string) => void changeCart('', 'POST', { item_id: id })
  function formSubmit(event: FormEvent) {
    event.preventDefault()
    if (!blocked) void send(draft)
  }
  function openText(text = '') {
    if (text) setDraft(text)
    setTextOpen(true)
    requestAnimationFrame(() => input.current?.focus())
  }

  return (
    <main className="shell customer">
      <section className="hero">
        <div className="hero-copy">
          <p>{words('welcome')}</p>
          <h1>{words('restaurant')}</h1>
          <div className="hero-meta">
            <span className="table-badge">
              {words('table')} {String(table).padStart(2, '0')}
            </span>
            <span>{words('demo')}</span>
          </div>
        </div>
      </section>
      <div className="order-grid">
        <section aria-labelledby="voice-title" className="panel voice-panel">
          <div className="panel-head">
            <div className="section-title">
              <span className="tile">
                <AudioLines size={23} />
              </span>
              <div>
                <h2 id="voice-title">{words('assistant')}</h2>
                <p>{words('assistantIntro')}</p>
              </div>
            </div>
            <button
              className="icon-button mute"
              type="button"
              onClick={voice.toggleMute}
              aria-label={words(voice.muted ? 'unmute' : 'mute')}
              title={words(voice.muted ? 'unmute' : 'mute')}
            >
              {voice.muted ? <VolumeX size={20} /> : <Volume2 size={20} />}
            </button>
          </div>
          <div className={`voice-stage phase-${voice.phase}`}>
            {/* Customers see only whether their language is detected automatically or the one they chose; the
                recognition provider and model belong to the diagnostics and administration views. */}
            <span className="speech-badge" data-testid="language-indicator">
              <i className={cap?.speech.available && !external ? 'online' : ''} />
              {external ? (
                words('browser')
              ) : mode === 'auto' ? (
                <>
                  <Globe2 size={13} aria-hidden="true" />
                  {words('automaticDetection')}
                </>
              ) : (
                <span lang={mode}>{languages[mode]}</span>
              )}
            </span>
            <button
              type="button"
              className="microphone"
              disabled={!session || busy || ['requesting', 'processing'].includes(voice.phase)}
              onClick={() => {
                setError(null)
                void voice.start(external, handsFree)
              }}
              aria-label={words(voice.phase === 'listening' ? 'submitAudio' : voiceLabel)}
            >
              {voice.phase === 'listening' ? (
                <Square size={26} fill="currentColor" />
              ) : voice.phase === 'processing' ? (
                <span className="spinner" />
              ) : (
                <Mic size={33} />
              )}
            </button>
            <strong role="status">
              {voice.progress !== null && voice.phase === 'processing'
                ? `${words('uploading')} ${voice.progress}%`
                : words(voiceLabel)}
              {voice.phase === 'listening' && (
                <span aria-hidden="true">{` · 0:${String(voice.elapsed).padStart(2, '0')}`}</span>
              )}
            </strong>
            {voice.phase === 'listening' && !external && (
              <span className="signal-meter" aria-hidden="true">
                <i style={{ transform: `scaleX(${voice.level})` }} />
              </span>
            )}
            {voice.phase === 'processing' ? (
              <p>
                {voice.processingSeconds > 0 ? `${voice.processingSeconds}s · ` : ''}
                {words('localProcessingHint')}
              </p>
            ) : (
              <p>{words(handsFree ? 'handsFreeHint' : mode === 'auto' ? 'automaticVoiceHint' : 'tap')}</p>
            )}
            {handsFree && (
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setHandsFree(false)
                  voice.cancel()
                }}
              >
                {words('endConversation')}
              </button>
            )}
            {working && !busy && (
              <button
                type="button"
                className="plain control-small"
                onClick={() => {
                  setHandsFree(false)
                  voice.cancel()
                }}
              >
                <X size={15} />
                {words('cancel')}
              </button>
            )}
            {voice.phase === 'responding' && (
              <button type="button" className="plain control-small" onClick={voice.stopSpeech}>
                {words('stop')}
              </button>
            )}
          </div>
          {/* The registry's status for the language in use (manual or detected), named in the language itself. */}
          {languageStatus(cap, lang) === 'experimental' && (
            <p className="regional-note" data-testid="experimental-note">
              {words('experimentalLanguage').replace('{language}', languages[lang])}
            </p>
          )}
          {(voice.error || error || (cap && !cap.speech.available && !external)) && (
            <div className="notice" role="alert">
              <CircleAlert size={17} />
              <div>
                {voice.error && hasCopy(voice.error)
                  ? words(voice.error)
                  : error
                    ? formatError(error, lang)
                    : words('speech_unavailable')}
                {!error && cap && !cap.speech.available && lang === 'en-IN' && (
                  <small>{cap.speech.message}</small>
                )}
                {Boolean(error) && (!menu || !session) && (
                  <button
                    className="plain"
                    onClick={() => {
                      setError(null)
                      setInit((i) => i + 1)
                    }}
                  >
                    {words('retry')}
                  </button>
                )}
              </div>
            </div>
          )}
          {latest && (
            <div className="latest" aria-live="polite">
              <div className="transcript">
                <span>{words('transcript')}</span>
                <p>{latest.transcript}</p>
                <button className="plain" type="button" disabled={blocked} onClick={() => openText(latest.intent === 'UNKNOWN_INTENT' ? latest.transcript : '')}>
                  {words('typeCorrection')}
                </button>
              </div>
              <div className="answer">
                <AudioLines size={19} />
                <p lang={latest.speech_language ?? latest.language}>{latest.assistant_message}</p>
                <button
                  type="button"
                  className="icon-button"
                  disabled={working}
                  aria-label={words('replay')}
                  onClick={() => voice.speak(latest.speech_text ?? latest.assistant_message, latest.speech_language ?? latest.language, true)}
                >
                  <Volume2 size={18} />
                </button>
              </div>
            </div>
          )}
          {replies.length > 1 && (
            <details className="history">
              <summary>{words('conversation')}</summary>
              {replies.slice(0, -1).map((reply, i) => (
                <div key={i}>
                  <strong>{reply.transcript}</strong>
                  <p lang={reply.speech_language ?? reply.language}>{reply.assistant_message}</p>
                </div>
              ))}
            </details>
          )}
          {voice.noVoice && latest && <p className="microcopy">{words('noVoice')}</p>}
          <div className="prompt-row">
            <span>
              <Sparkles size={15} />
              {words('prompts')}
            </span>
            {(['vegetarianPrompt', 'dosaPrompt', 'totalPrompt'] as const).map((prompt) => (
              <button
                type="button"
                className="prompt"
                key={prompt}
                disabled={blocked}
                onClick={() => openText(words(prompt))}
              >
                {words(prompt)}
              </button>
            ))}
          </div>
          {review && (
            <div className="notice" role="status">
              <CircleAlert size={17} />
              <div>
                {words('reviewTranscript')}
                <small>{review}</small>
              </div>
            </div>
          )}
          <div className="voice-footer">
            <button
              type="button"
              className="plain"
              aria-expanded={textOpen}
              onClick={() => (textOpen ? setTextOpen(false) : openText())}
            >
              <Keyboard size={18} />
              {words('type')}
            </button>
            <span>
              <ShieldCheck size={16} />
              {words(external ? 'consent' : cap?.speech.cloud ? 'privacyCloud' : 'privacy')}
            </span>
          </div>
          {textOpen && (
            <form className="text-form" onSubmit={formSubmit}>
              <input
                ref={input}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder={words('typeHint')}
                aria-label={words('typeHint')}
                maxLength={500}
              />
              <button
                className="primary"
                type="submit"
                disabled={blocked || !draft.trim()}
                aria-label={words('send')}
              >
                <Send size={18} />
              </button>
            </form>
          )}
          {diagnostics && browserSpeechAvailable && (
            <details className="external">
              <summary>{words('external')}</summary>
              <label>
                <input
                  type="checkbox"
                  checked={external}
                  disabled={working}
                  onChange={(e) => {
                    voice.cancel()
                    setExternal(e.target.checked)
                  }}
                />
                {words('consent')}
              </label>
            </details>
          )}
        </section>

        <aside id="current-order" tabIndex={-1} aria-labelledby="cart-title" className="panel cart-panel">
          <div className="panel-head">
            <div className="section-title">
              <span className="tile">
                <ShoppingBag size={21} />
              </span>
              <h2 id="cart-title">{words('cart')}</h2>
            </div>
            <span className="count">{count}</span>
          </div>
          {!count ? (
            <div className="empty-cart">
              <span>
                <ShoppingBag size={26} />
              </span>
              <strong>{words('empty')}</strong>
              <p>{words('emptyHint')}</p>
            </div>
          ) : (
            <ul className="cart-lines">
              {cart.items.map((item) => (
                <li key={item.id}>
                  <div>
                    <strong>{localName(item.names, lang)}</strong>
                    {item.instruction && <small>{preparationLabel(lang, item.instruction)}</small>}
                    {!item.available && <small>{words('unavailable')}</small>}
                    <div className="stepper">
                      <button
                        type="button"
                        disabled={blocked}
                        aria-label={words(item.quantity > 1 ? 'less' : 'remove')}
                        onClick={() =>
                          void changeCart(
                            '/' + item.id,
                            item.quantity === 1 ? 'DELETE' : 'PATCH',
                            item.quantity > 1 ? { quantity: item.quantity - 1 } : undefined,
                          )
                        }
                      >
                        {item.quantity > 1 ? <Minus size={14} /> : <Trash2 size={14} />}
                      </button>
                      <span>{item.quantity}</span>
                      <button
                        type="button"
                        disabled={blocked || item.quantity >= 20 || !item.available}
                        aria-label={words('more')}
                        onClick={() =>
                          void changeCart('/' + item.id, 'PATCH', { quantity: item.quantity + 1 })
                        }
                      >
                        <Plus size={14} />
                      </button>
                    </div>
                  </div>
                  <strong>{money(item.line_total_paise, lang)}</strong>
                </li>
              ))}
            </ul>
          )}
          <div className="totals">
            <p>
              <span>{words('subtotal')}</span>
              <span>{money(cart.total_paise, lang)}</span>
            </p>
            <p>
              <strong>{words('total')}</strong>
              <strong>{money(cart.total_paise, lang)}</strong>
            </p>
            <small>{words('inclusive')}</small>
          </div>
          {count > 0 && (cart.confirmation_state === 'recording' || cart.confirmation_state === 'processing'
            || cart.confirmation_state === 'cancelled') && (
            <p role="status">{words('interruption_review')}</p>
          )}
          {holdUntil !== null ? (
            <div className="confirmation sending" role="status" aria-live="polite">
              <strong>
                {words('sendingIn').replace('{seconds}', String(Math.max(0, Math.ceil((holdUntil - now) / 1000))))}
              </strong>
              <p>{words('sendingHint')}</p>
              <div>
                <button className="primary stop-button" type="button" onClick={() => void settleHold(true)}>
                  {words('stopSending')}
                </button>
              </div>
            </div>
          ) : cart.requires_confirmation ? (
            <div className="confirmation">
              <strong>{words('pending')}</strong>
              {cap?.confirmation?.mode === 'spoken_demo' ? (
                <>
                  <p>{words('confirmationHintSpoken')}</p>
                  <small className="demo-mode" data-testid="spoken-confirmation-demo">
                    {words('spokenConfirmationDemo')}
                  </small>
                </>
              ) : (
                <p>{words('confirmationHint')}</p>
              )}
              <div>
                <button
                  ref={confirmButton}
                  className={voice.error === 'consent_recheck' ? 'primary attention' : 'primary'}
                  type="button"
                  disabled={blocked}
                  onClick={() => void send(words('confirm'))}
                >
                  {words('confirm')}
                </button>
                <button
                  className="plain"
                  type="button"
                  disabled={blocked}
                  onClick={() => void send(words('cancelCommand'))}
                >
                  {words('cancel')}
                </button>
              </div>
            </div>
          ) : (
            <button
              className="primary review-button"
              type="button"
              disabled={!count || blocked}
              onClick={() => void send(words('reviewCommand'))}
            >
              {words('review')}
            </button>
          )}
          {order && (
            <div className="placed" aria-live="polite">
              <div>
                <Check size={18} />
                <strong>
                  {words('placed')} · {order.number}
                </strong>
              </div>
              <StatusPill status={order.status} lang={lang} />
              <Link to={`/order/${order.id}`}>{words('track')}</Link>
            </div>
          )}
        </aside>
      </div>
      {(count > 0 || order) && (
        <a className="mobile-order-shortcut" href="#current-order">
          <ShoppingBag size={17} /> {words('cart')}{' '}
          <span>{count > 0 ? money(cart.total_paise, lang) : order?.number}</span>
        </a>
      )}
      {diagnostics && (
        <VoiceDiagnostics
          locale={lang}
          attempt={attempt}
          handsFree={handsFree}
          disabled={working || busy || external || !session || !cap?.speech.available}
          freshSession={onFreshSession}
          freshDisabled={working || busy || !session}
          toggleHandsFree={() => {
            if (handsFree) voice.cancel()
            setHandsFree(!handsFree)
          }}
        />
      )}
      {recommendations.length > 0 && (
        <section className="menu-section">
          <MenuTitle>
            <h2>{words('recommendations')}</h2>
          </MenuTitle>
          <div className="menu-grid">
            {recommendations.map((item: Item) => (
              <ItemCard key={item.id} item={item} lang={lang} disabled={blocked} add={add} />
            ))}
          </div>
        </section>
      )}
      <section className="menu-section" aria-labelledby="menu-title">
        <MenuTitle>
          <div>
            <h2 id="menu-title">{words('browse')}</h2>
            <p>{words('menuIntro')}</p>
          </div>
        </MenuTitle>
        <div className="filters" aria-label={words('browse')}>
          <button type="button" aria-pressed={!category} onClick={() => setCategory('')}>
            {words('all')}
          </button>
          {menu?.categories.map((c) => (
            <button
              type="button"
              key={c.id}
              aria-pressed={category === c.id}
              onClick={() => setCategory(c.id)}
            >
              {localName(c.names, lang)}
            </button>
          ))}
        </div>
        {!menu && !error ? (
          <p role="status">{words('loading')}</p>
        ) : (
          <div className="menu-grid">
            {visible.map((item) => (
              <ItemCard key={item.id} item={item} lang={lang} disabled={blocked} add={add} />
            ))}
          </div>
        )}
      </section>
    </main>
  )
}
