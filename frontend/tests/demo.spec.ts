import { expect, test, type Page } from '@playwright/test'

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.transcript p')).toHaveText(value)
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
})

test('table, menu filters, and Unicode language changes', async ({ page }) => {
  await page.goto('/?table=7')
  await expect(page.getByRole('heading', { name: 'The Bengaluru Kitchen' })).toBeVisible()
  await expect(page.getByText('Table 07')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
  await page.getByRole('button', { name: 'Desserts', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Gulab Jamun' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Masala Dosa' })).toHaveCount(0)
  await page.getByLabel('Language').selectOption('hi-IN')
  await expect(page.getByRole('heading', { name: 'गुलाब जामुन' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi-IN')
  await page.getByLabel('भाषा').selectOption('kn-IN')
  await expect(page.getByRole('heading', { name: 'ಗುಲಾಬ್ ಜಾಮೂನ್' })).toBeVisible()
  await page.goto('/?table=42')
  await expect(page.getByRole('alert')).toContainText('1 ರಿಂದ 12')
})

test('text ordering, explicit confirmation, kitchen polling, and customer tracking', async ({
  page,
  context,
}) => {
  const kitchen = await context.newPage()
  await kitchen.goto('/kitchen')
  await expect(kitchen.getByText('Live updates', { exact: false })).toBeVisible()
  await page.goto('/?table=5')
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
  await send(page, 'Vegetarian under 200 rupees')
  await expect(page.getByRole('heading', { name: 'Recommended for you' })).toBeVisible()
  await send(page, 'Give me two masala dosas and one filter coffee')
  await expect(page.getByRole('complementary').getByText('₹290').last()).toBeVisible()
  await send(page, 'Make one dosa less spicy')
  await expect(page.getByRole('complementary').getByText('Less spicy')).toBeVisible()
  await send(page, 'Confirm my order')
  await expect(page.getByText('Waiting for final confirmation')).toBeVisible()
  await send(page, 'Yes, confirm')
  const placed = page.getByText(/Order placed · DF-\d+/)
  await expect(placed).toBeVisible()
  const number = (await placed.innerText()).match(/DF-\d+/)![0]
  const ticket = kitchen
    .locator('article.ticket')
    .filter({ has: kitchen.getByRole('heading', { name: number }) })
  await expect(ticket).toBeVisible()
  await expect(ticket.getByText('Less spicy')).toBeVisible()
  await page.getByRole('link', { name: 'Track order' }).click()
  await expect(page.getByRole('heading', { name: `Track order · ${number}` })).toBeVisible()
  await ticket.getByRole('button', { name: 'Accept', exact: true }).click()
  await ticket.getByRole('button', { name: 'Start preparing' }).click()
  await expect(page.locator('.tracking .status')).toHaveText('Preparing')
  await ticket.getByRole('button', { name: 'Mark ready' }).click()
  await expect(page.locator('.tracking .status')).toHaveText('Ready')
  await page.reload()
  await expect(page.locator('.tracking .status')).toHaveText('Ready')
  await ticket.getByRole('button', { name: 'Complete', exact: true }).click()
})

test('mobile layout keeps voice and cart accessible', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
  const microphone = await page.getByRole('button', { name: 'Start speaking' }).boundingBox()
  expect(microphone!.width).toBeGreaterThanOrEqual(44)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('button', { name: 'Add Idli (2 pieces)' }).click()
  await expect(page.getByRole('complementary').getByText('Idli (2 pieces)')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('complementary').getByText('Idli (2 pieces)')).toBeVisible()
})

test('staff can edit the menu and restore it', async ({ page, request }) => {
  const original = (await (await request.get('/api/v1/admin/menu')).json()).items.find(
    (i: { id: string }) => i.id === 'medu-vada',
  )
  await page.goto('/admin')
  try {
    await page.getByRole('textbox', { name: 'Search menu' }).fill('Medu Vada')
    const row = page.locator('article.admin-item').filter({ hasText: 'Medu Vada' })
    const toggle = row.getByRole('checkbox', { name: 'Available' })
    await toggle.click()
    await expect(toggle).toHaveJSProperty('checked', !original.available)
    await expect(toggle).toBeEnabled()
    await row.getByRole('button', { name: 'Edit Medu Vada' }).click()
    await row.getByLabel('Price in rupees').fill('47.50')
    await row.getByRole('button', { name: 'Save changes' }).click()
    await expect(row.getByText('₹47.50')).toBeVisible()
  } finally {
    await request.patch('/api/v1/admin/menu/medu-vada', {
      data: { available: original.available, price_paise: original.price_paise },
    })
  }
})

test('voice surface handles microphone denial', async ({ page }) => {
  // Exercise the microphone error path independently of physical mic permissions.
  await page.route('**/api/v1/capabilities', (route) =>
    route.fulfill({
      json: {
        speech: { available: true, message: 'Local speech ready' },
        max_audio_seconds: 30,
        max_audio_bytes: 10485760,
      },
    }),
  )
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException('Denied', 'NotAllowedError')
    }
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Start speaking' }).click()
  await expect(page.getByRole('alert')).toContainText('Microphone access failed')
  await page.getByRole('button', { name: 'Type instead' }).click()
  await expect(page.getByRole('textbox', { name: 'Type what you’d say…' })).toBeVisible()
})

test('an absent synthesis voice and unavailable fallback leave a readable answer and controls', async ({ page }) => {
  await page.route('**/speech/synthesize', (route) => route.fulfill({ status: 503 }))
  await page.addInitScript(() => {
    speechSynthesis.getVoices = () => []
  })
  await page.goto('/?table=11')
  await page.getByRole('button', { name: 'Unmute voice' }).click()
  await send(page, 'What is my total?')
  await expect(page.getByText(/No matching voice is available/)).toBeVisible()
  await expect(page.locator('.answer')).toContainText('Your order is empty')
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
})


for (const regional of [
  { locale: 'hi-IN', type: 'टाइप करें', send: 'संदेश भेजें', text: 'दो मसाला डोसा देना', reply: /कुल ₹240/ },
  { locale: 'kn-IN', type: 'ಟೈಪ್ ಮಾಡಿ', send: 'ಸಂದೇಶ ಕಳುಹಿಸಿ', text: 'ನನಗೆ ಎರಡು masala dosa ಬೇಕು', reply: /ಒಟ್ಟು ₹240/ },
] as const) {
  test(`a ${regional.locale} reply uses the regional WAV fallback when only English is installed`, async ({ page, request }) => {
    const caps = await (await request.get('/api/v1/capabilities')).json()
    test.skip(!caps.synthesis?.locales.includes(regional.locale), 'The real eSpeak fallback is installed by Docker.')
    await page.addInitScript(() => {
      localStorage.setItem('dineflow-mute', 'false')
      const voices = [{ lang: 'en-IN', localService: true }] as SpeechSynthesisVoice[]
      speechSynthesis.getVoices = () => voices
      speechSynthesis.speak = (utterance) => {
        document.documentElement.dataset.browserVoice = utterance.lang
      }
      const play = HTMLMediaElement.prototype.play
      HTMLMediaElement.prototype.play = function () {
        this.addEventListener('playing', () => {
          document.documentElement.dataset.localPlayback = 'playing'
        }, { once: true })
        return play.call(this)
      }
    })
    await page.goto('/?table=9')
    await page.getByLabel('Language').selectOption(regional.locale)
    await page.getByRole('button', { name: regional.type, exact: true }).click()
    await page.getByRole('textbox').fill(regional.text)
    const audio = page.waitForResponse((response) => response.url().endsWith('/speech/synthesize'))
    await page.getByRole('button', { name: regional.send }).click()
    const wav = await audio
    expect(wav.status()).toBe(200)
    expect(wav.request().postDataJSON().language).toBe(regional.locale)
    expect(wav.headers()['content-type']).toBe('audio/wav')
    expect(Number(wav.headers()['content-length'])).toBeGreaterThan(44)
    await expect(page.locator('.answer p')).toHaveAttribute('lang', regional.locale)
    await expect(page.locator('.answer p')).toHaveText(regional.reply)
    await expect(page.locator('html')).toHaveAttribute('data-local-playback', 'playing')
    expect(await page.locator('html').getAttribute('data-browser-voice')).toBeNull()
  })
}

test('automatic mode localizes a Hindi reply and preserves the cart after a Kannada turn', async ({ page }) => {
  await page.goto('/?table=9')
  await expect(page.getByLabel('Language')).toHaveValue('auto')
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
  await send(page, 'एक मसाल दोसा ऐड करो')
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi-IN')
  await expect(page.getByLabel('भाषा')).toHaveValue('auto')
  await expect(page.getByRole('complementary').getByText('मसाला डोसा')).toBeVisible()
  const conversation = page.getByRole('textbox')
  await conversation.fill('ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು?')
  await conversation.press('Enter')
  await expect(page.locator('html')).toHaveAttribute('lang', 'kn-IN')
  await expect(page.getByRole('complementary').getByText('ಮಸಾಲೆ ದೋಸೆ')).toBeVisible()
})

test('conversation history crosses languages and a fresh demo drops the old cart and override', async ({ page, request }) => {
  await page.goto('/?voice-test=1')
  await expect(page.getByLabel('Language')).toHaveValue('auto')
  await send(page, 'One filter coffee')
  const previous = await page.evaluate(() => sessionStorage.getItem('dineflow-table-4'))
  await page.getByRole('textbox').fill('एक मसाल दोसा ऐड करो')
  await page.getByRole('textbox').press('Enter')
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi-IN')
  await expect(page.locator('.history')).toContainText('One filter coffee')
  await expect(page.locator('.cart-panel')).toContainText('₹170')
  await page.getByLabel('भाषा').selectOption('hi-IN')
  await page.getByRole('button', { name: 'Start a fresh demo session' }).click()
  await expect(page.getByLabel('Language')).toHaveValue('auto')
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
  await expect(page.locator('.cart-lines')).toHaveCount(0)
  const current = await page.evaluate(() => sessionStorage.getItem('dineflow-table-4'))
  expect(current).not.toBe(previous)
  const original = await (await request.get(`/api/v1/sessions/${previous}/cart`)).json()
  expect(original.total_paise).toBe(17000)
})

test('actual WAV playback starts and ends across five reply-language changes', async ({ page, request }) => {
  test.setTimeout(60000)
  const capabilities = await (await request.get('/api/v1/capabilities')).json()
  test.skip(!capabilities.synthesis?.locales.includes('kn-IN'), 'Run against the Docker eSpeak runtime.')
  await page.addInitScript(() => {
    // Force the real local audio path while observing native media events.
    speechSynthesis.getVoices = () => []
    const play = HTMLMediaElement.prototype.play
    HTMLMediaElement.prototype.play = function () {
      for (const event of ['playing', 'ended']) {
        this.addEventListener(event, () => {
          const count = document.documentElement.getAttribute(`data-audio-${event}`) ?? '0'
          document.documentElement.setAttribute(`data-audio-${event}`, String(Number(count) + 1))
        }, { once: true })
      }
      return play.call(this)
    }
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Unmute voice' }).click()
  await page.getByRole('button', { name: 'Type instead' }).click()
  const steps = [
    ['What is my total?', 'en-IN'],
    ['कुल कितने पैसे हुए?', 'hi-IN'],
    ['Please show my total', 'en-IN'],
    ['ಒಟ್ಟು ಎಷ್ಟು ಆಯಿತು?', 'kn-IN'],
    ['कुल कितना हुआ?', 'hi-IN'],
  ]
  for (const [index, [text, language]] of steps.entries()) {
    const clip = page.waitForResponse((r) => r.url().endsWith('/speech/synthesize'))
    const input = page.getByRole('textbox')
    await input.fill(text)
    await input.press('Enter')
    const response = await clip
    expect(response.status()).toBe(200)
    expect(response.request().postDataJSON().language).toBe(language)
    await expect(page.locator('.answer p')).toHaveAttribute('lang', language)
    await expect(page.locator('html')).toHaveAttribute('data-audio-playing', String(index + 1))
    await expect(page.locator('html')).toHaveAttribute('data-audio-ended', String(index + 1), { timeout: 10000 })
  }
})
