import { expect, test, type Page } from '@playwright/test'

// Final human-testing fixes: the voice the browser actually plays, and a cleared cart that really is cleared.
// The operating system's own voice is simulated as present (as on macOS, which ships local en-IN voices), because
// that is exactly the condition under which the old client spoke with the browser voice instead of the server's.

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.transcript p')).toHaveText(value)
}

async function withSystemVoice(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('dineflow-mute', 'false')
    const voices = [{ lang: 'en-IN', localService: true, name: 'Veena', voiceURI: 'Veena', default: true }]
    speechSynthesis.getVoices = () => voices as unknown as SpeechSynthesisVoice[]
    Object.defineProperty(SpeechSynthesisUtterance.prototype, 'voice', { set: () => {}, configurable: true })
    speechSynthesis.speak = (utterance) => {
      document.documentElement.dataset.browserVoice = utterance.lang
      utterance.onend?.(new SpeechSynthesisEvent('end', { utterance }))
    }
    const blobs = new Map<string, number>()
    const create = URL.createObjectURL
    URL.createObjectURL = (blob: Blob | MediaSource) => {
      const url = create(blob)
      if (blob instanceof Blob) blobs.set(url, blob.size)
      return url
    }
    const play = HTMLMediaElement.prototype.play
    HTMLMediaElement.prototype.play = function () {
      this.addEventListener('playing', () => {
        const root = document.documentElement
        root.dataset.playedBytes = String(blobs.get(this.currentSrc) ?? -1)
        root.dataset.playedCount = String(Number(root.dataset.playedCount ?? 0) + 1)
      }, { once: true })
      return play.call(this)
    }
  })
}

test('English replies play the server Alba recording even when the system offers its own voice', async ({ page, request }) => {
  const caps = await (await request.get('/api/v1/capabilities')).json()
  test.skip(caps.synthesis?.voice !== 'alba', 'Run against a build with PIPER_VOICE=alba.')
  // Enhanced builds speak English with Bulbul v3 "shubh" (languages.spec.ts checks that); Alba is the keyless voice.
  test.skip(caps.synthesis?.cloud?.usable && caps.synthesis.cloud.english_voice !== 'alba', 'English is on Bulbul in this build.')
  await withSystemVoice(page)
  await page.goto('/?table=1&voice-test=1')
  const clip = page.waitForResponse((r) => r.url().endsWith('/speech/synthesize'))
  await send(page, 'What is my total?')
  const response = await clip
  expect(response.status()).toBe(200)
  const headers = response.headers()
  expect(headers['x-dineflow-tts-provider']).toBe('piper')
  expect(headers['x-dineflow-tts-model']).toBe('en_GB-alba-medium')
  expect(headers['x-dineflow-tts-voice']).toBe('alba')
  expect(headers['x-dineflow-tts-language']).toBe('en-IN')
  expect(headers['content-type']).toBe('audio/wav')
  const length = Number(headers['content-length'])
  expect(length).toBeGreaterThan(10000)
  // The element that played holds exactly the bytes the server returned, and the system voice never spoke.
  await expect(page.locator('html')).toHaveAttribute('data-played-bytes', String(length), { timeout: 15000 })
  expect(await page.locator('html').getAttribute('data-browser-voice')).toBeNull()
  const last = await page.evaluate(() => (window as unknown as { __dineflowPlayback: { source: string; model: string; voice: string }[] }).__dineflowPlayback.at(-1))
  expect(last).toMatchObject({ source: 'server', model: 'en_GB-alba-medium', voice: 'alba' })
  await expect(page.getByTestId('playback-source')).toHaveText('Server recording')
  await expect(page.getByTestId('playback-model')).toHaveText('en_GB-alba-medium · alba')
  await expect(page.getByTestId('playback-fallback')).toHaveText('none')
  await expect(page.getByTestId('playback-configured')).toContainText('en_GB-alba-medium')
})

test('a repeated reply is served from the voice-keyed cache and still plays', async ({ page, request }) => {
  const caps = await (await request.get('/api/v1/capabilities')).json()
  test.skip(caps.synthesis?.voice !== 'alba', 'Run against a build with PIPER_VOICE=alba.')
  // Enhanced builds speak English with Bulbul v3 "shubh" (languages.spec.ts checks that); Alba is the keyless voice.
  test.skip(caps.synthesis?.cloud?.usable && caps.synthesis.cloud.english_voice !== 'alba', 'English is on Bulbul in this build.')
  await withSystemVoice(page)
  await page.goto('/?table=2')
  for (const expected of [/miss|hit/, /hit/]) {
    const clip = page.waitForResponse((r) => r.url().endsWith('/speech/synthesize'))
    await send(page, 'What is my total?')
    const response = await clip
    expect(response.headers()['x-dineflow-tts-cache']).toMatch(expected)
    expect(response.headers()['x-dineflow-tts-voice']).toBe('alba')
  }
  await expect(page.locator('html')).toHaveAttribute('data-played-count', '2', { timeout: 15000 })
})

test('the browser voice is only a fallback, and the reason is shown', async ({ page }) => {
  await withSystemVoice(page)
  await page.route('**/speech/synthesize', (route) => route.fulfill({ status: 503 }))
  await page.goto('/?table=3&voice-test=1')
  await send(page, 'What is my total?')
  await expect(page.locator('html')).toHaveAttribute('data-browser-voice', 'en-IN')
  await expect(page.getByTestId('playback-source')).toHaveText('Browser speech (fallback)')
  await expect(page.getByTestId('playback-fallback')).toHaveText('server_http_503')
})

test('clearing the cart by voice empties the cart panel and says so only after it happened', async ({ page, request }) => {
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  await page.goto('/?table=5')
  await send(page, 'Two masala dosa and one filter coffee')
  await expect(page.locator('.cart-lines li')).toHaveCount(2)
  const turn = page.waitForResponse((r) => r.url().endsWith('/conversations/message'))
  await send(page, 'Could you empty my basket?')
  const reply = await (await turn).json()
  expect(reply.cart.items).toEqual([])
  await expect(page.locator('.answer')).toContainText('Sure, I’ve cleared your cart.'.replace('’', "'"))
  await expect(page.locator('.cart-lines li')).toHaveCount(0)
  const session = await page.evaluate(() => sessionStorage.getItem('dineflow-table-5'))
  const stored = await (await request.get(`/api/v1/sessions/${session}/cart`)).json()
  expect(stored.items).toEqual([])
  expect(stored.total_paise).toBe(0)
  await send(page, 'clear my cart')
  await expect(page.locator('.answer')).toContainText('already empty')
})
