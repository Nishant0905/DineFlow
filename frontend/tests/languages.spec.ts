import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Multilingual consistency: the frontend offers exactly what the server's language registry (/capabilities) says,
// in either deployment profile, and never falls back to an old English/Hindi/Kannada-only assumption.
// Profiles are simulated by rewriting the real server's own registry rows (no hard-coded language list here), so the
// same tests run against an offline or an enhanced stack. Conversation replies are mocked: no hosted calls are made.

type Detail = { code: string; name: string; native: string; tier: string; offline: string; cloud: string; enabled: boolean; active: boolean; status: string; reason: string | null; note: string }
type Caps = Record<string, unknown> & { language_details: Detail[]; languages: string[]; speech: Record<string, unknown>; synthesis: Record<string, unknown> }

async function registry(request: APIRequestContext): Promise<Caps> {
  return (await request.get('/api/v1/capabilities')).json()
}

function offline(real: Caps): Caps {
  const rows = real.language_details.map((row) => {
    const active = row.tier === 'native'
    return { ...row, enabled: active, active, status: row.offline, reason: active ? null : 'needs the Sarvam profile (not available offline)' }
  })
  return { ...real, profile: 'local', intelligence: { provider: 'local', mode: 'off' },
           language_details: rows, languages: rows.filter((row) => row.active).map((row) => row.code),
           speech: { ...real.speech, provider: 'local', cloud: undefined } }
}

function enhanced(real: Caps): Caps {
  const rows = real.language_details.map((row) => ({ ...row, enabled: true, active: true, status: row.cloud, reason: null }))
  const codes = rows.map((row) => row.code)
  return { ...real, profile: 'enhanced', intelligence: { provider: 'sarvam', mode: 'enhanced' },
           language_details: rows, languages: codes,
           speech: { ...real.speech, available: true, provider: 'sarvam', cloud: { provider: 'sarvam', model: 'saaras:v3', usable: true } },
           synthesis: { ...real.synthesis, server_locales: codes,
                        cloud: { provider: 'sarvam', model: 'bulbul:v3', speaker: 'shubh', locales: codes.slice(1), usable: true } } }
}

async function useProfile(page: Page, caps: Caps) {
  await page.route('**/api/v1/capabilities', (route) => route.fulfill({ json: caps }))
}

/** A conversation reply in ``language`` (mocked: the client's handling of the language is what is under test). */
async function replyIn(page: Page, language: string, message: string, seen: string[] = [], extra: Record<string, unknown> = {}) {
  await page.unroute('**/api/v1/conversations/message')
  await page.route('**/api/v1/conversations/message', async (route) => {
    seen.push(route.request().postDataJSON().language)
    await route.fulfill({ json: {
      intent: 'SHOW_MENU', language, transcript: route.request().postDataJSON().text, assistant_message: message,
      cart: { items: [], total_paise: 0, version: 0, requires_confirmation: false }, recommended_items: [], order: null,
      requires_confirmation: false, requires_clarification: false, ...extra } })
  })
  return seen
}

async function send(page: Page, value: string) {
  // By structure, not by label: the interface copy follows the conversation's language (Round 5 localized Tamil,
  // Marathi and the other cloud-assisted languages), which these tests switch.
  const text = page.locator('form.text-form input')
  if (!(await text.isVisible())) await page.locator('.voice-footer button[aria-expanded]').click()
  await text.fill(value)
  await page.locator('form.text-form button[type="submit"]').click()
  await expect(page.locator('.transcript p')).toHaveText(value)
}

const selector = (page: Page) => page.locator('header select')
const options = (page: Page, group?: string) =>
  selector(page).locator(group ? `optgroup[data-status="${group}"] option` : 'option')
  .evaluateAll((nodes) => nodes.map((node) => (node as HTMLOptionElement).value))

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!localStorage.getItem('dineflow-mute')) localStorage.setItem('dineflow-mute', 'true')
  })
})

test('offline profile offers only the offline languages and drops a stale cloud-only choice', async ({ page, request }) => {
  const caps = offline(await registry(request))
  await useProfile(page, caps)
  await page.addInitScript(() => localStorage.setItem('dineflow-lang', 'ta-IN'))
  await page.goto('/?table=3')
  await expect(selector(page)).toHaveValue('auto')
  expect(await options(page)).toEqual(['auto', ...caps.languages])
  expect(await options(page, 'validated')).toEqual(['en-IN'])
  expect(await options(page, 'experimental')).toEqual(['hi-IN', 'kn-IN'])
  for (const code of ['ml-IN', 'ta-IN', 'te-IN', 'gu-IN', 'mr-IN', 'bn-IN', 'pa-IN', 'od-IN'])
    await expect(selector(page).locator(`option[value="${code}"]`)).toHaveCount(0)
  await expect(page.getByTestId('language-indicator')).toHaveText('Automatic language detection')
  await expect(page.getByTestId('experimental-note')).toHaveCount(0)
  await expect(page.getByText('Audio is processed locally and deleted after transcription.')).toBeVisible()
})

test('enhanced profile offers all eleven, grouped by status, and every choice reaches the server', async ({ page, request }) => {
  const caps = enhanced(await registry(request))
  expect(caps.language_details).toHaveLength(11)
  await useProfile(page, caps)
  const seen = await replyIn(page, 'en-IN', 'ok')
  await page.goto('/?table=5&voice-test=1')
  await expect(page.getByTestId('language-indicator')).toHaveText('Automatic language detection')
  expect(await options(page)).toEqual(['auto', ...caps.language_details.map((row) => row.code)])
  expect(await options(page, 'validated')).toEqual(['en-IN'])
  expect(await options(page, 'experimental')).toHaveLength(10)
  // Hosted recognition is disclosed instead of the offline "processed locally" promise.
  await expect(page.getByText('Audio may be transcribed by our speech service, Sarvam AI.', { exact: false })).toBeVisible()
  await expect(page.getByText('Audio is processed locally', { exact: false })).toHaveCount(0)
  for (const row of caps.language_details) {
    await selector(page).selectOption(row.code)
    await expect(page.locator('html')).toHaveAttribute('lang', row.code)
    await expect(page.getByTestId('language-indicator')).toHaveText(row.native)
    const note = page.getByTestId('experimental-note')
    if (row.code === 'en-IN') await expect(note).toHaveCount(0)
    else await expect(note).toContainText(row.native)
    await expect(page.getByTestId('support-active')).toHaveText(`${row.name} (${row.native}) · ${row.code === 'en-IN' ? 'Validated' : 'Experimental'}`)
    // Rendered, not clipped: the indicator and the note keep their whole text box.
    for (const box of [page.getByTestId('language-indicator'), ...(row.code === 'en-IN' ? [] : [note])]) {
      const fit = await box.evaluate((node) => [node.scrollHeight - node.clientHeight, node.scrollWidth - node.clientWidth])
      expect(fit.every((overflow) => overflow <= 1), `${row.code} text fits`).toBe(true)
    }
  }
  // The choice is what the server receives (it picks recognition, replies and voice from it) ...
  await selector(page).selectOption('ta-IN')
  await replyIn(page, 'ta-IN', 'சரி', seen)
  await send(page, 'மெனு காட்டுங்கள்')
  expect(seen.at(-1)).toBe('ta-IN')
  await expect(page.getByTestId('support-recognition')).toHaveText('Sarvam saaras:v3')
  // ... and it survives the customer page's periodic capability refresh.
  await page.waitForTimeout(5500)
  await expect(selector(page)).toHaveValue('ta-IN')
})

test('automatic detection follows the detected language, including cloud-only ones', async ({ page, request }) => {
  await useProfile(page, enhanced(await registry(request)))
  const seen = await replyIn(page, 'ta-IN', 'இதோ எங்கள் மெனு.')
  await page.goto('/?table=6')
  await send(page, 'மெனு காட்டுங்கள்')
  expect(seen).toEqual(['auto'])
  await expect(page.locator('html')).toHaveAttribute('lang', 'ta-IN')
  await expect(selector(page)).toHaveValue('auto')
  await expect(page.getByTestId('language-indicator')).toHaveText('Automatic language detection')
  await expect(page.getByTestId('experimental-note')).toContainText('தமிழ்')
  await expect(page.locator('.answer p')).toHaveAttribute('lang', 'ta-IN')
  // Marathi shares Devanagari with Hindi: the page must follow the server's language, not guess Hindi.
  await replyIn(page, 'mr-IN', 'हा आमचा मेनू आहे.', seen)
  await send(page, 'मेनू दाखवा')
  await expect(page.locator('html')).toHaveAttribute('lang', 'mr-IN')
  await expect(page.getByTestId('experimental-note')).toContainText('मराठी')
})

test('every registry script renders with real glyphs', async ({ page, request }) => {
  const caps = await registry(request)
  await page.goto('/?table=2')
  // Chromium reports the platform fonts that actually drew a node's text. A script with no installed font is drawn
  // by the "LastResort" font (boxes) or by nothing; both fail here, under the page's own font stack.
  await page.evaluate((rows) => {
    const holder = document.createElement('div')
    holder.id = 'script-probe'
    for (const { code, native } of rows) {
      const line = document.createElement('p')
      line.lang = code
      line.dataset.code = code
      line.textContent = native
      holder.append(line)
    }
    document.querySelector('main')!.append(holder)
  }, caps.language_details.map(({ code, native }) => ({ code, native })))
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('DOM.enable')
  await cdp.send('CSS.enable')
  const { root } = await cdp.send('DOM.getDocument', { depth: -1 })
  for (const { code, native } of caps.language_details) {
    const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: root.nodeId, selector: `#script-probe [data-code="${code}"]` })
    const { fonts } = await cdp.send('CSS.getPlatformFontsForNode', { nodeId })
    const families = fonts.map((font) => font.familyName)
    expect(families.length, `${code} ${native} drawn by a font`).toBeGreaterThan(0)
    expect(families.join(','), `${code} ${native}`).not.toMatch(/LastResort/i)
    test.info().annotations.push({ type: code, description: families.join(', ') })
  }
})

async function signIn(page: Page) {
  await page.goto('/admin/settings')
  await page.getByLabel('Username').fill(process.env.DINEFLOW_STAFF_USER ?? 'demo-admin')
  await page.getByLabel('Password').fill(process.env.DINEFLOW_STAFF_PASSWORD ?? 'demo-admin-pass')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Languages and voices' })).toBeVisible()
}

test('administration shows offline and enhanced support per language from the registry', async ({ page, request }) => {
  const real = await registry(request)
  await useProfile(page, offline(real))
  await signIn(page)
  const rows = page.locator('.language-table tbody tr')
  await expect(rows).toHaveCount(11)
  await expect(page.getByTestId('support-profile')).toHaveText('Offline (local only)')
  await expect(page.getByTestId('offered-en-IN')).toHaveText('Offered · Validated')
  await expect(page.getByTestId('offered-kn-IN')).toHaveText('Offered · Experimental')
  for (const code of ['ml-IN', 'ta-IN', 'te-IN', 'gu-IN', 'mr-IN', 'bn-IN', 'pa-IN', 'od-IN']) {
    await expect(page.getByTestId(`offered-${code}`)).toContainText('needs the Sarvam profile')
    await expect(page.locator(`tr[data-language="${code}"] td`).first()).toHaveText('Not available')
  }
  await expect(page.getByRole('checkbox', { name: 'Offer English' })).toBeDisabled()
  await page.unroute('**/api/v1/capabilities')
  await useProfile(page, enhanced(real))
  await page.reload()
  await expect(page.getByTestId('support-profile')).toHaveText('Enhanced (Sarvam speech, intelligence and voices)')
  await expect(page.getByTestId('support-regional-voice')).toHaveText('sarvam · bulbul:v3 · shubh')
  for (const code of ['ta-IN', 'od-IN']) await expect(page.getByTestId(`offered-${code}`)).toHaveText('Offered · Experimental')
})

test('configured voices: Bulbul v3 "shubh" for every language when enhanced, Alba for keyless English, never v4 by default', async ({ request }) => {
  const caps = await registry(request)
  const voices = (await (await request.get('/api/v1/speech/voices')).json()).languages as Record<string, { configured: { provider: string; model: string; voice: string } | null }>
  test.skip(caps.synthesis.voice !== 'alba', 'Run against a build with the default PIPER_VOICE=alba.')
  const cloud = caps.synthesis.cloud as { usable?: boolean; model?: string; speaker?: string; english_voice?: string } | undefined
  // Final voice round: the enhanced profile speaks English with the same Bulbul voice; Alba stays the keyless voice
  // (local profile, SARVAM_ENGLISH_VOICE=alba, and the fallback whenever Bulbul is unavailable).
  if (cloud?.usable && cloud.english_voice !== 'alba')
    expect(voices['en-IN'].configured).toEqual({ provider: 'sarvam', model: 'bulbul:v3', voice: 'shubh' })
  else expect(voices['en-IN'].configured).toMatchObject({ provider: 'piper', voice: 'alba' })
  if (!cloud?.usable) {
    test.info().annotations.push({ type: 'profile', description: 'offline: regional voices are local fallbacks' })
    for (const code of caps.languages.filter((c) => c !== 'en-IN')) expect(voices[code]?.configured?.model ?? '').not.toContain('bulbul')
    return
  }
  expect([cloud.model, cloud.speaker]).toEqual(['bulbul:v3', 'shubh'])
  for (const code of caps.languages.filter((c) => c !== 'en-IN'))
    expect(voices[code].configured, code).toEqual({ provider: 'sarvam', model: 'bulbul:v3', voice: 'shubh' })
})

test('a regional reply plays the server recording before any browser voice', async ({ page, request }) => {
  await useProfile(page, enhanced(await registry(request)))
  await replyIn(page, 'ta-IN', 'இதோ எங்கள் மெனு.')
  // A short silent WAV standing in for Bulbul's audio (no hosted call), labelled as the server labels it.
  const samples = 2400
  const wav = Buffer.alloc(44 + samples * 2)
  wav.write('RIFF', 0); wav.writeUInt32LE(36 + samples * 2, 4); wav.write('WAVEfmt ', 8); wav.writeUInt32LE(16, 16)
  wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(16000, 28)
  wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(samples * 2, 40)
  const asked: string[] = []
  await page.route('**/api/v1/speech/synthesize', (route) => {
    asked.push(route.request().postDataJSON().language)
    return route.fulfill({ body: wav, contentType: 'audio/wav', headers: {
      'X-DineFlow-TTS-Provider': 'sarvam', 'X-DineFlow-TTS-Model': 'bulbul:v3', 'X-DineFlow-TTS-Voice': 'shubh',
      'X-DineFlow-TTS-Language': 'ta-IN', 'Access-Control-Expose-Headers': '*' } })
  })
  await page.addInitScript(() => {
    localStorage.setItem('dineflow-mute', 'false')
    const voices = [{ lang: 'ta-IN', localService: true, name: 'Vani', voiceURI: 'Vani', default: false }]
    speechSynthesis.getVoices = () => voices as unknown as SpeechSynthesisVoice[]
    speechSynthesis.speak = (utterance) => {
      document.documentElement.dataset.browserVoice = utterance.lang
    }
  })
  await page.goto('/?table=11&voice-test=1')
  await send(page, 'மெனு காட்டுங்கள்')
  await expect(page.getByTestId('playback-source')).toHaveText('Server recording', { timeout: 10000 })
  await expect(page.getByTestId('playback-model')).toHaveText('bulbul:v3 · shubh')
  expect(asked).toEqual(['ta-IN'])
  expect(await page.locator('html').getAttribute('data-browser-voice')).toBeNull()
})

test('an English fallback in a regional conversation is spoken as English, not read by the regional voice', async ({ page, request }) => {
  await useProfile(page, enhanced(await registry(request)))
  // A Tamil conversation whose reply could not be translated with verified facts: the text stays English.
  await replyIn(page, 'ta-IN', 'Your total is ₹170.', [], { speech_language: 'en-IN', speech_text: 'Your total is 170 rupees.', localized: false })
  const asked: { language: string; text: string }[] = []
  await page.route('**/api/v1/speech/synthesize', (route) => {
    asked.push(route.request().postDataJSON())
    return route.fulfill({ status: 503, json: { code: 'tts_unavailable', detail: 'no voice in this test' } })
  })
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'false'))
  await page.goto('/?table=12&voice-test=1')
  await send(page, 'மொத்தம் எவ்வளவு?')
  await expect.poll(() => asked.length).toBe(1)
  // session_id only lets the administrator-only Intelligence Inspector attribute the voice to this turn.
  expect(asked[0]).toEqual({ language: 'en-IN', text: 'Your total is 170 rupees.', session_id: expect.any(String) })
  await expect(page.locator('p[lang]', { hasText: 'Your total is ₹170.' }).first()).toHaveAttribute('lang', 'en-IN')
})


test('a cloud-assisted language shows its own review buttons and headings, and they send their own words', async ({ page, request }) => {
  await useProfile(page, enhanced(await registry(request)))
  await page.goto('/?table=4')
  await selector(page).selectOption('ml-IN')
  const sent: string[] = []
  const reviewing = { items: [{ id: 'l1', item_id: 'idli', name: 'Idli', names: { 'en-IN': 'Idli (2 pieces)' }, quantity: 1,
                                unit_price_paise: 6000, line_total_paise: 6000, instruction: '' }],
                      total_paise: 6000, version: 2, requires_confirmation: true }
  await page.route('**/api/v1/conversations/message', async (route) => {
    const text = route.request().postDataJSON().text
    sent.push(text)
    await route.fulfill({ json: {
      intent: 'REQUEST_CONFIRMATION', language: 'ml-IN', transcript: text, assistant_message: 'നിങ്ങളുടെ ഓർഡർ: 1 ഇഡ്ഡലി. ആകെ ₹60.',
      cart: reviewing, recommended_items: [], order: null, requires_confirmation: true, requires_clarification: false } })
  })
  await send(page, 'എന്റെ ഓർഡർ സ്ഥിരീകരിക്കുക')
  await expect(page.getByRole('heading', { name: 'നിങ്ങളുടെ ഓർഡർ' })).toBeVisible()
  await expect(page.locator('.confirmation')).toContainText('“അതെ, സ്ഥിരീകരിക്കുക”')
  await page.getByRole('button', { name: 'അതെ, സ്ഥിരീകരിക്കുക' }).click()
  await expect.poll(() => sent.at(-1)).toBe('അതെ, സ്ഥിരീകരിക്കുക')
})
