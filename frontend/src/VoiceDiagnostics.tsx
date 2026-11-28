import { useEffect, useState } from 'react'
import type { Lang } from './data'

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
