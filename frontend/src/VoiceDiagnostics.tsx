import { useEffect, useState } from 'react'
import type { ConsentReport, Lang } from './data'
import type { Playback } from './useVoice'
import { ProviderSummary, useLanguageSupport } from './LanguageSupport'

export type VoiceAttempt = {
  transcript: string
  latencyMs: number | null
  actualIntent: string | null
  cart: { item: string; quantity: number; instruction: string }[]
  clarification: boolean
  reviewRequired: boolean
  error?: string
  provider?: string
  decodedLanguage?: Lang
  replyLanguage?: Lang
  speech?: unknown
  interpretation?: unknown
  confirmation?: boolean
  cartBefore?: VoiceAttempt['cart']
  consent?: ConsentReport
}

const consentReasons: Record<string, string> = {
  overlap_score: 'One-voice check unsure (overlap score at or above threshold)',
  speech_outside_consent: 'Speech before or after the consent words (possible second speaker)',
  detector_missing: 'One-voice detector unavailable',
}

/** What the server decided about one recording heard during an order review, and why. */
function ConsentCheck({ report }: { report: ConsentReport }) {
  const reason = report.rejection_reason
  const row = (label: string, value: string, id: string) => (
    <div>
      <dt>{label}</dt>
      <dd data-testid={id}>{value}</dd>
    </div>
  )
  return (
    <section className="voice-playback" aria-label="Spoken confirmation check">
      <h3>Spoken confirmation check</h3>
      <dl>
        {row('Confirmation mode', report.confirmation_mode === 'spoken_demo' ? 'Spoken (demonstration)' : 'Button (default)', 'consent-mode')}
        {row('Attempt', report.step === 'second' ? 'Second spoken confirmation' : 'First spoken confirmation', 'consent-step')}
        {row('Detected transcript', report.transcript || '—', 'consent-transcript')}
        {row('Consent verifier', `${report.verifier_decision ?? '—'}${report.approved_by.length ? ` (${report.approved_by.join(', ')})` : ''}`, 'consent-verifier')}
        {row('Overlap score', report.overlap_score === null ? 'not run' : `${report.overlap_score.toFixed(3)} (threshold ${report.overlap_threshold})`, 'consent-overlap')}
        {row('Speech outside the consent words', report.outside_speech_s === null ? 'not run' : `${report.outside_speech_s} s (limit ${report.outside_limit_s} s)`, 'consent-outside')}
        {row('Result', report.result === 'receipt' ? 'Accepted: confirmation receipt issued' : 'Refused', 'consent-result')}
        {row('Rejection reason', reason ? consentReasons[reason] ?? reason : '—', 'consent-reason')}
        {report.recheck_seconds ? row('Second confirmation window', `${report.recheck_seconds} s`, 'consent-window') : null}
      </dl>
    </section>
  )
}

const intents = [
  'RECOMMEND_FOOD',
  'ASK_POPULAR',
  'SHOW_MENU',
  'FILTER_VEGETARIAN',
  'FILTER_NON_VEGETARIAN',
  'FILTER_BUDGET',
  'FILTER_CATEGORY',
  'ASK_PRICE',
  'ASK_AVAILABILITY',
  'ASK_INGREDIENTS',
  'COMPARE_DISHES',
  'ADD_ITEM',
  'CHANGE_QUANTITY',
  'MODIFY_ITEM',
  'REMOVE_ITEM',
  'GET_TOTAL',
  'VIEW_CART',
  'REQUEST_CONFIRMATION',
  'CONFIRM_ORDER',
  'CANCEL_CONFIRMATION',
  'CHECK_ORDER_STATUS',
  'CLEAR_CART',
  'UNKNOWN_INTENT',
]

/** The active language and the providers that serve it in this deployment (from the server's registry). */
function LanguageProviders({ locale }: { locale: Lang }) {
  const { cap, voices } = useLanguageSupport()
  if (!cap) return null
  return (
    <section className="voice-playback" aria-label="Speech providers in use">
      <h3>Speech providers in use</h3>
      <ProviderSummary cap={cap} voices={voices} active={locale} />
    </section>
  )
}

type Configured = { provider: string | null; model: string | null; voice: string | null; accent?: string | null } | null

/** Configured voice vs. what the browser actually played (source, provider, model, cache, fallback reason). */
export function VoicePlayback({ locale }: { locale: Lang }) {
  const [latest, setLatest] = useState<Playback | null>(
    () => (window as Window & { __dineflowPlayback?: Playback[] }).__dineflowPlayback?.at(-1) ?? null,
  )
  const [configured, setConfigured] = useState<Record<string, { configured: Configured }>>({})
  useEffect(() => {
    const seen = (event: Event) => setLatest((event as CustomEvent<Playback>).detail)
    window.addEventListener('dineflow-playback', seen)
    return () => window.removeEventListener('dineflow-playback', seen)
  }, [])
  useEffect(() => {
    void fetch('/api/v1/speech/voices')
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => data && setConfigured(data.languages ?? {}))
      .catch(() => {})
  }, [latest])
  const language = latest?.language ?? locale
  const voice = configured[language]?.configured
  const row = (label: string, value: string | null | undefined, id: string) => (
    <div>
      <dt>{label}</dt>
      <dd data-testid={id}>{value || '—'}</dd>
    </div>
  )
  return (
    <section className="voice-playback" aria-label="Voice playback diagnostics">
      <h3>Voice playback</h3>
      <dl>
        {row('Configured voice', voice ? `${voice.provider} · ${voice.model} · ${voice.voice}` : null, 'playback-configured')}
        {row('Browser playback source', latest?.source === 'server' ? 'Server recording' : latest?.source === 'browser'
          ? 'Browser speech (fallback)' : latest ? 'None' : null, 'playback-source')}
        {row('Actual synthesis provider', latest?.provider, 'playback-provider')}
        {row('Actual voice model', latest ? [latest.model, latest.voice].filter(Boolean).join(' · ') : null, 'playback-model')}
        {row('Actual language', latest?.language, 'playback-language')}
        {row('Audio cache', latest?.cache, 'playback-cache')}
        {row('Fallback reason', latest ? latest.fallbackReason ?? 'none' : null, 'playback-fallback')}
      </dl>
    </section>
  )
}

export function VoiceDiagnostics({
  locale,
  attempt,
  handsFree,
  toggleHandsFree,
  disabled,
  freshSession,
  freshDisabled,
}: {
  locale: Lang
  attempt: VoiceAttempt | null
  handsFree: boolean
  toggleHandsFree: () => void
  disabled: boolean
  freshSession: () => void
  freshDisabled: boolean
}) {
  const [expected, setExpected] = useState('')
  const [correct, setCorrect] = useState('')
  const [rows, setRows] = useState<
    (VoiceAttempt & { locale: Lang; expectedIntent: string; cartCorrect: string })[]
  >([])
  useEffect(() => setCorrect(''), [attempt])

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'dineflow-microphone-evaluation.json'
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <details className="voice-diagnostics" open lang="en">
      <summary>Microphone evaluation</summary>
      <p>
        Use a demo table. The log stays in this tab until you export it and contains transcripts, timing and
        cart outcomes.
      </p>
      <LanguageProviders locale={locale} />
      <VoicePlayback locale={locale} />
      <button type="button" className="secondary" disabled={freshDisabled} onClick={freshSession}>
        Start a fresh demo session
      </button>
      <label>
        Expected intent
        <select value={expected} onChange={(event) => setExpected(event.target.value)}>
          <option value="">Choose before speaking</option>
          {intents.map((intent) => (
            <option key={intent}>{intent}</option>
          ))}
        </select>
      </label>
      {attempt?.consent && <ConsentCheck report={attempt.consent} />}
      {attempt && (
        <div className="attempt">
          <dl>
            <div>
              <dt>Transcript</dt>
              <dd>{attempt.transcript || '—'}</dd>
            </div>
            <div>
              <dt>Actual intent</dt>
              <dd>{attempt.actualIntent ?? (attempt.reviewRequired ? 'Held for review' : '—')}</dd>
            </div>
            <div>
              <dt>Transcription time</dt>
              <dd>{attempt.latencyMs === null ? '—' : `${attempt.latencyMs} ms`}</dd>
            </div>
            <div>
              <dt>Clarification</dt>
              <dd>{attempt.clarification ? 'Requested' : '—'}</dd>
            </div>
            <div>
              <dt>Cart</dt>
              <dd>
                {attempt.cart
                  .map(
                    (line) =>
                      `${line.quantity} × ${line.item}${line.instruction ? ` (${line.instruction})` : ''}`,
                  )
                  .join(', ') || 'Empty'}
              </dd>
            </div>
            {attempt.error && (
              <div>
                <dt>Error</dt>
                <dd>{attempt.error}</dd>
              </div>
            )}
          </dl>
          <details>
            <summary>Processing details</summary>
            <pre className="diagnostic-data">{JSON.stringify(attempt, null, 2)}</pre>
          </details>
          <label>
            Cart change correct?
            <select value={correct} onChange={(event) => setCorrect(event.target.value)}>
              <option value="">Choose result</option>
              <option>Yes</option>
              <option>No</option>
              <option>Unchanged as expected</option>
            </select>
          </label>
          <button
            className="secondary"
            type="button"
            disabled={!expected || !correct}
            onClick={() => {
              setRows([...rows, { ...attempt, locale, expectedIntent: expected, cartCorrect: correct }])
              setCorrect('')
            }}
          >
            Log attempt
          </button>
        </div>
      )}
      <div className="diagnostics-actions">
        <button className="secondary" type="button" disabled={!rows.length} onClick={download}>
          Export log ({rows.length})
        </button>
        <button
          className="secondary"
          type="button"
          disabled={disabled && !handsFree}
          onClick={toggleHandsFree}
        >
          {handsFree ? 'End hands-free mode' : 'Start hands-free mode (experimental)'}
        </button>
      </div>
    </details>
  )
}
