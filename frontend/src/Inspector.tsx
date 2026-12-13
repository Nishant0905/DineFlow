import { useEffect, useState, type ReactNode } from 'react'
import { Microscope, RefreshCw } from 'lucide-react'
import { ApiError, api, money } from './data'
import { StaffGate } from './StaffAuth'

/**
 * Intelligence Inspector (docs/INTELLIGENCE_INSPECTOR.md). Administrators only; the server enforces it. Shows what
 * the server actually recorded for each turn: nothing here is computed or estimated by the browser, and a field the
 * server did not produce is left out. Separate from the customer screen; its failures never affect ordering.
 */

type Json = Record<string, any>
type SessionRow = {
  session_id: string
  table_number: number | null
  updated: number
  events: number
}
type Detail = {
  session_id: string
  live: Json | null
  events: Json[]
  configuration: Json
}

const clock = (seconds: number) =>
  new Intl.DateTimeFormat('en-IN', { timeStyle: 'medium' }).format(new Date(seconds * 1000))
const rupees = (paise: unknown) => (typeof paise === 'number' ? money(paise) : '—')
const text = (value: unknown) =>
  value === null || value === undefined || value === ''
    ? '—'
    : typeof value === 'object'
      ? JSON.stringify(value)
      : String(value)

export default function Inspector() {
  return <StaffGate roles={['admin']}>{() => <InspectorBoard />}</StaffGate>
}

/** ``embedded`` renders the board inside the administrator workspace (no page landmark or page heading). */
export function InspectorBoard({ embedded = false }: { embedded?: boolean }) {
  const [sessions, setSessions] = useState<SessionRow[]>([])
  const [chosen, setChosen] = useState<string>('')
  const [detail, setDetail] = useState<Detail | null>(null)
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  const [live, setLive] = useState(true)

  useEffect(() => {
    if (!live) return
    const timer = window.setInterval(() => setTick((value) => value + 1), 2500)
    return () => window.clearInterval(timer)
  }, [live])

  useEffect(() => {
    let alive = true
    void (async () => {
      try {
        const list = await api<{ sessions: SessionRow[] }>('/inspector/sessions')
        if (!alive) return
        setSessions(list.sessions)
        const target = chosen || list.sessions[0]?.session_id || ''
        if (target !== chosen) setChosen(target)
        if (target) {
          const found = await api<Detail>(`/inspector/sessions/${target}`)
          if (alive) setDetail(found)
        } else setDetail(null)
        if (alive) setError('')
      } catch (e) {
        if (!alive) return
        setError(
          e instanceof ApiError && e.status === 404
            ? 'The Intelligence Inspector is not enabled on this deployment (DINEFLOW_INSPECTOR=1, demo overlay).'
            : e instanceof Error
              ? e.message
              : 'Could not load the inspector.',
        )
      }
    })()
    return () => {
      alive = false
    }
  }, [chosen, tick])

  const Wrapper = embedded ? 'div' : 'main'
  const Title = embedded ? 'h2' : 'h1'
  return (
    <Wrapper className={embedded ? 'inspector embedded' : 'shell inspector'}>
      <div className="staff-head">
        <div className="section-title">
          <span className="tile">
            <Microscope size={24} />
          </span>
          <div>
            <Title>Intelligence Inspector</Title>
            <p>Recorded execution per turn · administrators only · in memory since the server started</p>
          </div>
        </div>
        <div className="inspector-actions">
          <label>
            <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Live
          </label>
          <button type="button" className="secondary" onClick={() => setTick((value) => value + 1)}>
            <RefreshCw size={16} /> Refresh
          </button>
        </div>
      </div>
      {error && (
        <p className="notice" role="status">
          {error}
        </p>
      )}
      <div className="inspector-layout">
        <nav className="panel inspector-sessions" aria-label="Inspected sessions">
          <h2>Sessions</h2>
          {sessions.length === 0 && <p className="muted">No turns yet. Speak or type on a customer screen.</p>}
          <ul>
            {sessions.map((row) => (
              <li key={row.session_id}>
                <button
                  type="button"
                  aria-current={row.session_id === chosen}
                  className={row.session_id === chosen ? 'chosen' : ''}
                  onClick={() => setChosen(row.session_id)}
                >
                  <strong>Table {row.table_number ?? '?'}</strong>
                  <span>
                    {row.events} events · {clock(row.updated)}
                  </span>
                  <code>{row.session_id.slice(0, 8)}</code>
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <section className="inspector-main">
          {detail?.live && <LiveState live={detail.live} configuration={detail.configuration} />}
          {detail && (
            <ol className="inspector-events" reversed>
              {[...detail.events].reverse().map((event, index) => (
                <li key={`${event.at}-${index}`}>
                  <Event event={event} />
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </Wrapper>
  )
}

function LiveState({ live, configuration }: { live: Json; configuration: Json }) {
  return (
    <section className="panel inspector-live" aria-label="Committed state now">
      <h2>Committed state now (read from SQLite)</h2>
      <dl>
        <Row label="Table">{text(live.table_number)}</Row>
        <Row label="Session language">{text(live.language)}</Row>
        <Row label="Conversation state">{text(live.state)}</Row>
        <Row label="Cart">
          <CartLines cart={live.cart} />
        </Row>
        <Row label="Last order">
          {live.last_order
            ? `${live.last_order.number} · ${live.last_order.status} · ${rupees(live.last_order.total_paise)}`
            : 'None'}
        </Row>
        <Row label="Staff request">
          {live.staff_request
            ? `#${live.staff_request.id} · table ${live.staff_request.table_number} · ${live.staff_request.status}`
            : 'None'}
        </Row>
        <Row label="Deployment">
          {`profile ${text(configuration.profile)} · intelligence ${text(configuration.intelligence)} · confirmation ${text(configuration.confirmation_mode)} · Sarvam ${configuration.cloud_ready ? 'ready' : 'not in use'}`}
        </Row>
      </dl>
    </section>
  )
}

function Event({ event }: { event: Json }) {
  if (event.kind === 'speech') return <SpeechEvent event={event} />
  if (event.kind === 'voice') return <VoiceEvent event={event} />
  if (event.kind === 'refused') return <RefusedEvent event={event} />
  return <TurnEvent event={event} />
}

function Card({
  title,
  at,
  ms,
  tone,
  children,
}: {
  title: string
  at: number
  ms?: number
  tone?: string
  children: ReactNode
}) {
  return (
    <article className={`panel inspector-card ${tone ?? ''}`}>
      <header>
        <strong>{title}</strong>
        <span className="muted">
          {clock(at)}
          {typeof ms === 'number' ? ` · ${ms} ms` : ''}
        </span>
      </header>
      <dl>{children}</dl>
    </article>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  )
}

function CartLines({ cart }: { cart: Json | null }) {
  if (!cart) return <>—</>
  if (!cart.lines?.length) return <>Empty (version {text(cart.version)})</>
  return (
    <>
      {cart.lines
        .map((line: Json) => `${line.quantity} × ${line.name}${line.instruction ? ` (${line.instruction})` : ''}`)
        .join(', ')}
      {` · ${rupees(cart.total_paise)} · version ${text(cart.version)}`}
      {cart.requires_confirmation ? ' · review pending' : ''}
      {typeof cart.dispatch_in === 'number' ? ` · dispatch in ${cart.dispatch_in}s` : ''}
    </>
  )
}

function SpeechEvent({ event }: { event: Json }) {
  return (
    <Card title="Speech recognition" at={event.at} ms={event.latency_ms} tone={event.refused ? 'refused' : ''}>
      <Row label="Provider">{text(event.provider)}</Row>
      <Row label="Language">{`${text(event.language)} (requested ${text(event.language_mode ?? 'session')})`}</Row>
      <Row label="Transcript">{text(event.transcript)}</Row>
      {event.needs_review !== undefined && <Row label="Needs review">{event.needs_review ? 'yes' : 'no'}</Row>}
      {event.cloud_fallback && <Row label="Cloud fallback">{text(event.cloud_fallback)}</Row>}
      {event.second_opinion && <Row label="Second opinion">{text(event.second_opinion)}</Row>}
      {event.consent && (
        <Row label="Consent check">
          {`verifier ${text(event.consent.decision)} · receipt ${event.consent.receipt_issued ? 'issued' : 'not issued'}${
            event.consent.step ? ` · ${event.consent.step} recording` : ''
          }${event.consent.rejection_reason ? ` · ${event.consent.rejection_reason}` : ''}`}
        </Row>
      )}
      {event.refused && (
        <Row label="Refused">{`${text(event.refused.code)} ${event.refused.rejection_reason ?? ''}`}</Row>
      )}
    </Card>
  )
}

function VoiceEvent({ event }: { event: Json }) {
  return (
    <Card title="Reply voice" at={event.at} ms={event.latency_ms} tone={event.fallback_reason ? 'fallback' : ''}>
      <Row label="Voice">{`${text(event.provider)} · ${text(event.model)} · ${text(event.voice)} · ${text(event.language)}`}</Row>
      <Row label="Cache">{text(event.cache)}</Row>
      {event.fallback_reason && <Row label="Fallback reason">{text(event.fallback_reason)}</Row>}
    </Card>
  )
}

function RefusedEvent({ event }: { event: Json }) {
  return (
    <Card title="Turn refused · nothing committed" at={event.at} ms={event.latency_ms?.turn_total} tone="refused">
      <Row label="Transcript">{text(event.transcript)}</Row>
      <Row label="Reason">{`${text(event.refused?.status)} ${text(event.refused?.code)}`}</Row>
      <Row label="Message">{text(event.refused?.message)}</Row>
      <Row label="Cart (unchanged)">
        <CartLines cart={event.cart_before} />
      </Row>
    </Card>
  )
}

function TurnEvent({ event }: { event: Json }) {
  const i = event.interpretation ?? {}
  const v = event.validation ?? {}
  const p = event.processing ?? {}
  const c = event.confirmation
  const changes: Json[] | null = event.committed_changes
  const ops: Json[] = event.proposed_operations ?? []
  const checks = [
    v.problem && `problem: ${v.problem}`,
    v.transaction_rejection && `transaction refused and rolled back: ${v.transaction_rejection}`,
    v.requires_clarification && 'asked a clarification instead of acting',
    v.read_back_instead_of_commit && 'read back as a question; nothing committed',
    v.failure_category && `not understood: ${v.failure_category}`,
    v.model_fallback && `model fallback: ${text(v.model_fallback)}`,
  ].filter(Boolean)
  return (
    <Card
      title={`Turn · ${text(event.channel)} · ${text(event.source)}`}
      at={event.at}
      ms={event.latency_ms?.turn_total}
    >
      <Row label="Customer said">{text(event.transcript)}</Row>
      {event.understood_as && <Row label="Verified English rendering">{text(event.understood_as)}</Row>}
      <Row label="Language">{`${text(event.language?.routed)} · ${text(event.language?.reason)}${event.language?.mixed ? ' · mixed' : ''}`}</Row>
      <Row label="Interpretation">
        {`${text(i.intent)} · ${text(i.stage)} · meaning ${text(i.meaning_layer)}${
          i.meaning_family ? ` (${i.meaning_family} ${text(i.meaning_confidence)})` : ''
        }${i.semantic_only_edit ? ' · semantic-only edit' : ''}`}
      </Row>
      {(i.referenced_items?.length > 0 || i.options?.length > 0) && (
        <Row label="Menu items">
          {[
            ...(i.referenced_items ?? []).map((r: Json) => `${r.name}${r.quantity != null ? ` ×${r.quantity}` : ''}`),
            ...(i.options ?? []).map((r: Json) => `option: ${r.name}`),
          ].join(', ')}
        </Row>
      )}
      {i.filters && Object.keys(i.filters).length > 0 && <Row label="Filters">{text(i.filters)}</Row>}
      {(event.context?.focus?.length > 0 || event.context?.mentioned?.length > 0) && (
        <Row label="Context references">
          {`focus: ${(event.context.focus ?? []).map((r: Json) => r.name).join(', ') || '—'} · mentioned: ${
            (event.context.mentioned ?? []).map((r: Json) => r.name).join(', ') || '—'
          }`}
        </Row>
      )}
      {event.context?.preferences && Object.keys(event.context.preferences).length > 0 && (
        <Row label="Preferences">{text(event.context.preferences)}</Row>
      )}
      {event.dietary?.activated || event.dietary?.restrictions?.length ? (
        <Row label="Dietary">
          {[
            `pathway: ${event.dietary.activated ? text(event.dietary.kind) : 'not needed'}`,
            event.dietary.restrictions?.length &&
              `restrictions: ${event.dietary.restrictions.map((r: Json) => `${r.kind} ${r.subject} (${r.scope})`).join(', ')}`,
            event.dietary.limits && Object.keys(event.dietary.limits).length > 0 && `limits: ${text(event.dietary.limits)}`,
            event.dietary.constraints && Object.keys(event.dietary.constraints).length > 0 &&
              `constraints: ${text(event.dietary.constraints)}`,
            event.dietary.candidates?.length && `candidates: ${event.dietary.candidates.join(', ')}`,
            event.dietary.excluded?.length &&
              `excluded: ${event.dietary.excluded.map((e: Json) => `${e.name} (${(e.reasons ?? []).join('; ')})`).join(', ')}`,
            event.dietary.calculations?.length && `calculations: ${text(event.dietary.calculations)}`,
            event.dietary.notes_applied?.length &&
              `notes: ${event.dietary.notes_applied.map((a: Json) => `${a.name}: ${(a.notes ?? []).join(' | ')} [${a.status}]`).join(', ')}`,
            event.dietary.conflicts?.length && `conflicts: ${event.dietary.conflicts.map((c: Json) => `${c.name} ${c.status}`).join(', ')}`,
            event.dietary.limit_check && `limit check: ${text(event.dietary.limit_check)}`,
            event.dietary.unknown_dish && `unknown dish: ${text(event.dietary.unknown_dish)}`,
          ]
            .filter(Boolean)
            .join(' · ')}
        </Row>
      ) : null}
      {event.group?.activated ? <GroupDecision group={event.group} /> : null}
      <Row label="Cart before">
        <CartLines cart={event.cart_before} />
      </Row>
      <Row label="Proposed operations">
        {ops.length === 0 ? (
          'None'
        ) : (
          <table className="inspector-table">
            <thead>
              <tr>
                <th>Operation</th>
                <th>Dish</th>
                <th>Qty</th>
                <th>Semantics</th>
                <th>Preparation</th>
              </tr>
            </thead>
            <tbody>
              {ops.map((op, index) => (
                <tr key={index}>
                  <td>{op.operation}</td>
                  <td>{op.name}</td>
                  <td>{text(op.quantity)}</td>
                  <td>{text(op.semantics)}</td>
                  <td>{op.instruction || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Row>
      <Row label="Validation">{checks.length ? checks.join(' · ') : 'No problem raised'}</Row>
      <Row label="Committed to database">
        {changes === null
          ? 'Not available'
          : changes.length === 0
            ? 'No cart change'
            : changes
                .map((ch) => `${ch.name}${ch.instruction ? ` (${ch.instruction})` : ''}: ${ch.before} → ${ch.after}`)
                .join(', ')}
      </Row>
      <Row label="Cart after">
        <CartLines cart={event.cart_after} />
      </Row>
      {c && (
        <Row label="Confirmation">
          {`${c.consent ? `consent ${text(c.consent)} · ` : ''}review ${c.review_pending ? 'pending' : 'not pending'} · order ${
            c.order_committed ? `committed${c.order ? ` ${c.order.number}` : ''}` : 'not committed this turn'
          }${c.dispatch_hold ? ` · stop window ${text(c.dispatch_hold.seconds)}s` : ''}`}
        </Row>
      )}
      {event.staff_request && (
        <Row label="Staff request">
          {`#${event.staff_request.id} · table ${event.staff_request.table_number} · ${event.staff_request.status} · ${event.staff_request.reason}`}
        </Row>
      )}
      <Row label="Processing path">
        {`${text(p.route)}${p.advisory_reasons?.length ? ` · asked Sarvam because ${p.advisory_reasons.join(', ')}` : ''}${
          typeof p.sarvam_ms === 'number' ? ` · Sarvam ${p.sarvam_ms} ms` : ''
        }${p.fallback_reason ? ` · fallback: ${p.fallback_reason}` : ''}${
          typeof p.localization_ms === 'number'
            ? ` · localization ${p.localized ? 'verified' : 'rejected → English'} ${p.localization_ms} ms`
            : ''
        }`}
      </Row>
      <Row label="Latency">
        {`turn ${text(event.latency_ms?.turn_total)} ms · interpretation ${text(event.latency_ms?.through_interpretation)} ms · engine ${text(
          event.latency_ms?.through_response,
        )} ms`}
      </Row>
      <Row label="Reply">{text(event.response?.text)}</Row>
      <Row label="Reply language and voice">
        {`${text(event.response?.speech_language)}${event.response?.localized === false ? ' (English fallback)' : ''} · configured voice ${
          event.response?.configured_voice
            ? `${text(event.response.configured_voice.provider)} ${text(event.response.configured_voice.voice ?? event.response.configured_voice.model)}`
            : '—'
        }`}
      </Row>
    </Card>
  )
}

/** Group ordering (docs/GROUP_ORDERING.md): the structured decision, not model reasoning. */
function GroupDecision({ group }: { group: Json }) {
  const rupees = (paise?: number | null) => (paise == null ? '—' : `₹${(paise / 100).toLocaleString('en-IN')}`)
  const plan = (group.plans ?? [])[0]
  return (
    <>
      <Row label="Group request">
        {[
          `step: ${text(group.kind)}`,
          group.group_size && `diners: ${group.group_size}`,
          group.budget_paise && `budget: ${rupees(group.budget_paise)}${group.budget_kind === 'per_person' ? ' (per person × diners)' : ''}`,
          group.cart_total_paise ? `already in cart: ${rupees(group.cart_total_paise)}` : '',
          Object.keys(group.diet_split ?? {}).length > 0 && `diet: ${text(group.diet_split)}`,
          group.individual?.length && `individual: ${group.individual.map((r: Json) => `${r.count} × ${r.kind} ${r.subject}`).join(', ')}`,
          group.group_wide?.length && `everyone: ${group.group_wide.map((r: Json) => `${r.kind} ${r.subject}`).join(', ')}`,
          Object.keys(group.components ?? {}).length > 0 && `components: ${text(group.components)}`,
          group.source === 'rendering' && 'read from the English rendering',
        ]
          .filter(Boolean)
          .join(' · ')}
      </Row>
      {group.slots?.length > 0 && (
        <Row label="Diner slots">
          {group.slots.map((s: Json) => `${s.count} ${s.label}${s.protein ? ` (${s.protein} high-protein)` : ''}${s.restrictions?.length ? ` [${s.restrictions.join(', ')}]` : ''}`).join(' · ')}
          {group.rules?.length > 0 && <div className="muted">{group.rules.join(' · ')}</div>}
        </Row>
      )}
      {Object.keys(group.candidates ?? {}).length > 0 && (
        <Row label="Candidates">
          {Object.entries(group.candidates as Record<string, string[]>).map(([k, v]) => `${k}: ${v.join(', ') || 'none'}`).join(' · ')}
        </Row>
      )}
      {group.excluded?.length > 0 && (
        <Row label="Excluded">
          {group.excluded.map((e: Json) => `${e.name}${e.for ? ` for ${e.for}` : ''}: ${e.why}`).join(' · ')}
        </Row>
      )}
      {group.search?.evaluated != null && (
        <Row label="Search">
          {`${group.search.evaluated} combinations evaluated (bounded at ${group.search.space})`}
          {group.search.infeasible ? ` · ${group.search.infeasible}` : ''}
          {group.search.cheapest_paise != null ? ` · cheapest feasible ${rupees(group.search.cheapest_paise)}` : ''}
        </Row>
      )}
      {plan && (
        <Row label="Proposed meal">
          {plan.lines.map((l: Json) => `${l.quantity} × ${l.name} @ ${rupees(l.unit_price_paise)} = ${rupees(l.line_total_paise)}${l.notes ? ` [${l.notes}]` : ''} (${l.for}${l.checks?.length ? `; checks ${l.checks.join(', ')}` : ''})`).join(' · ')}
          {` · total ${rupees(plan.total_paise)}`}
          {group.plans.length > 1 && <div className="muted">{`${group.plans.length - 1} alternative(s): ${group.plans.slice(1).map((p: Json) => rupees(p.total_paise)).join(', ')}`}</div>}
        </Row>
      )}
      {group.revalidation?.length > 0 && <Row label="Revalidation">{text(group.revalidation)}</Row>}
      {group.committed && (
        <Row label="Committed">
          {group.committed.ops?.length
            ? `${group.committed.ops.map((o: Json) => `+${o.qty} ${o.item}${o.instruction ? ` [${o.instruction}]` : ''}`).join(', ')} · atomic · cart ${rupees(group.committed.cart_total_paise)} (version ${group.committed.cart_version})`
            : 'nothing committed'}
          {group.committed.allergy_flags?.length > 0 && <div className="muted">{`allergy flags for the kitchen: ${group.committed.allergy_flags.map((a: Json) => `${a.item_id} [${a.notes}]`).join(', ')}`}</div>}
        </Row>
      )}
    </>
  )
}
