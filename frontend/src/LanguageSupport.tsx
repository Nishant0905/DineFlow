import { useCallback, useEffect, useState } from 'react'
import { api, json, type Capability, type LanguageDetail, type SupportStatus } from './data'

// Technical language support for staff and diagnostics: everything here comes from the server's language registry
// (/capabilities, backend languages.py) and its configured voices (/speech/voices). Customers see none of it.

type Voice = { provider: string | null; model: string | null; voice: string | null } | null
type Voices = Record<string, { configured: Voice }>

const profileNames: Record<string, string> = {
  local: 'Offline (local only)',
  balanced: 'Balanced (local first, Sarvam when uncertain)',
  enhanced: 'Enhanced (Sarvam speech, intelligence and voices)',
}
const statusNames: Record<SupportStatus, string> = {
  validated: 'Validated',
  experimental: 'Experimental',
  unsupported: 'Not available',
}

export const profileName = (profile?: string) => (profile ? (profileNames[profile] ?? profile) : '—')

/** Who recognises speech in ``code`` in this deployment, as the server reports it. */
export function recognitionFor(cap: Capability, row: Pick<LanguageDetail, 'code' | 'tier'>) {
  const speech = cap.speech
  const cloud = speech.cloud?.usable ? `Sarvam ${speech.cloud.model}` : null
  if (cloud && (speech.provider === 'sarvam' || (speech.provider === 'hybrid' && row.tier === 'cloud'))) return cloud
  const local = speech.locales?.[row.code as keyof typeof speech.locales]?.provider
  if (local) return local === 'indic-conformer' ? 'IndicConformer (local)' : `Whisper ${speech.model ?? ''} (local)`.trim()
  return row.tier === 'cloud' ? 'Needs the Sarvam profile' : speech.available ? 'Local' : 'Unavailable'
}

export const voiceName = (voice: Voice | undefined) =>
  voice ? [voice.provider, voice.model, voice.voice].filter(Boolean).join(' · ') : null

export function intelligenceName(cap: Capability) {
  const intelligence = cap.intelligence
  if (!intelligence || intelligence.provider === 'local') return 'Local rules and models'
  return `Sarvam Conversations (${intelligence.mode})`
}

export function useLanguageSupport() {
  const [cap, setCap] = useState<Capability | null>(null)
  const [voices, setVoices] = useState<Voices>({})
  const [error, setError] = useState('')
  const load = useCallback(() => {
    void api<Capability>('/capabilities')
      .then((data) => {
        setCap(data)
        setError('')
      })
      .catch(() => setError('Language capabilities could not be loaded.'))
    void api<{ languages: Voices }>('/speech/voices')
      .then((data) => setVoices(data.languages ?? {}))
      .catch(() => {})
  }, [])
  useEffect(load, [load])
  return { cap, voices, error, reload: load }
}

/** Deployment-wide provider summary (profile, recognition, intelligence, voices). */
export function ProviderSummary({ cap, voices, active }: { cap: Capability; voices: Voices; active?: string }) {
  const english = voiceName(voices['en-IN']?.configured)
  const regional = cap.synthesis?.cloud?.usable
    ? `${cap.synthesis.cloud.provider} · ${cap.synthesis.cloud.model} · ${cap.synthesis.cloud.speaker}`
    : null
  const row = (label: string, value: string | null | undefined, id: string) => (
    <div key={id}>
      <dt>{label}</dt>
      <dd data-testid={id}>{value || '—'}</dd>
    </div>
  )
  const detail = active ? cap.language_details?.find((language) => language.code === active) : undefined
  return (
    <dl className="provider-summary">
      {row('Deployment profile', profileName(cap.profile), 'support-profile')}
      {detail && row('Active conversational language', `${detail.name} (${detail.native}) · ${statusNames[detail.status]}`, 'support-active')}
      {row('Automatic language detection', cap.speech.automatic_detection === false ? 'Off' : 'On', 'support-detection')}
      {row('Speech recognition', detail ? recognitionFor(cap, detail) : cap.speech.cloud?.usable
        ? `Sarvam ${cap.speech.cloud.model}${cap.speech.provider === 'hybrid' ? ' with local Whisper first' : ''}`
        : cap.speech.available ? `Whisper ${cap.speech.model ?? ''} and IndicConformer (local)` : 'Unavailable', 'support-recognition')}
      {row('Conversation intelligence', intelligenceName(cap), 'support-intelligence')}
      {row('English voice', english, 'support-english-voice')}
      {row('Regional voice', detail && detail.code !== 'en-IN' ? voiceName(voices[detail.code]?.configured) : regional
        ?? 'Local fallback voices (offline)', 'support-regional-voice')}
    </dl>
  )
}

/** Administration: every registry language, what it can do offline and in the enhanced profile, and whether this
 * restaurant offers it. Administrators can enable or disable languages; English always stays on. */
export function LanguageAdmin({ canEdit }: { canEdit: boolean }) {
  const { cap, voices, error, reload } = useLanguageSupport()
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState('')
  async function toggle(code: string, on: boolean) {
    if (!cap?.language_details) return
    const chosen = cap.language_details.filter((row) => (row.code === code ? on : row.enabled)).map((row) => row.code)
    setSaving(true)
    setProblem('')
    try {
      await api('/admin/restaurant', json('PUT', { languages: chosen }))
      reload()
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'The language change could not be saved.')
    } finally {
      setSaving(false)
    }
  }
  return (
    <section className="panel staff-panel language-admin" aria-labelledby="language-admin-title">
      <h2 id="language-admin-title">Languages and voices</h2>
      {(error || problem) && (
        <p role="alert" className="notice">
          {problem || error}
        </p>
      )}
      {!cap ? (
        <p className="muted">Loading language support…</p>
      ) : (
        <>
          <ProviderSummary cap={cap} voices={voices} />
          <p className="muted">
            Validated: automated end-to-end checks and native-speaker review. Experimental: automated checks only.
            Customers see only the languages marked “Offered”; automatic detection stays the default.
          </p>
          <div className="table-scroll">
            <table className="language-table">
              <thead>
                <tr>
                  <th scope="col">Language</th>
                  <th scope="col">Offline</th>
                  <th scope="col">Enhanced</th>
                  <th scope="col">Here</th>
                  <th scope="col">Recognition</th>
                  <th scope="col">Voice</th>
                  <th scope="col">Enabled</th>
                </tr>
              </thead>
              <tbody>
                {cap.language_details?.map((row) => (
                  <tr key={row.code} data-language={row.code} data-active={row.active}>
                    <th scope="row">
                      {row.name} <span lang={row.code}>{row.native}</span>
                    </th>
                    <td>
                      <span className={`support ${row.offline}`}>{statusNames[row.offline]}</span>
                    </td>
                    <td>
                      <span className={`support ${row.cloud}`}>{statusNames[row.cloud]}</span>
                    </td>
                    <td data-testid={`offered-${row.code}`}>
                      {row.active ? (
                        <span className={`support ${row.status}`}>Offered · {statusNames[row.status]}</span>
                      ) : (
                        <span className="support unsupported" title={row.note}>
                          Not offered: {row.reason}
                        </span>
                      )}
                    </td>
                    <td>{row.active ? recognitionFor(cap, row) : '—'}</td>
                    <td>{row.active ? (voiceName(voices[row.code]?.configured) ?? 'No server voice') : '—'}</td>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Offer ${row.name}`}
                        checked={row.enabled}
                        disabled={!canEdit || saving || row.code === 'en-IN'}
                        onChange={(event) => void toggle(row.code, event.target.checked)}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
