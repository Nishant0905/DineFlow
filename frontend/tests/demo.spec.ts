import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Staff screens need an account. The test server runs with docker-compose.demo.yml (local demo accounts) unless
// DINEFLOW_STAFF_USER / DINEFLOW_STAFF_PASSWORD name a real one.
const staff = {
  admin: [process.env.DINEFLOW_STAFF_USER ?? 'demo-admin', process.env.DINEFLOW_STAFF_PASSWORD ?? 'demo-admin-pass'],
  kitchen: ['demo-kitchen', 'demo-kitchen-pass'],
  service: ['demo-service', 'demo-service-pass'],
} as const

async function signIn(page: Page, path: string, role: keyof typeof staff = 'admin') {
  await page.goto(path)
  await expect(page.getByRole('heading', { name: 'Staff sign in' })).toBeVisible()
  await page.getByLabel('Username').fill(staff[role][0])
  await page.getByLabel('Password').fill(staff[role][1])
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText(`Signed in as ${staff[role][0]}`)).toBeVisible()
}

async function apiSignIn(request: APIRequestContext) {
  const response = await request.post('/api/v1/staff/login', {
    data: { username: staff.admin[0], password: staff.admin[1] },
  })
  expect(response.ok()).toBeTruthy()
}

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
  await signIn(kitchen, '/kitchen', 'kitchen')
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
  await apiSignIn(request)
  const original = (await (await request.get('/api/v1/admin/menu')).json()).items.find(
    (i: { id: string }) => i.id === 'medu-vada',
  )
  await signIn(page, '/admin/menu')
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
      headers: { 'X-Requested-With': 'dineflow' },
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

test('a spoken staff request appears on the kitchen screen, is attended and resolved', async ({
  page,
  browser,
  request,
}) => {
  // Earlier runs against the same database may have left table 9 requests open.
  await apiSignIn(request)
  for (const open of await (await request.get('/api/v1/staff-requests')).json()) {
    if (open.table_number === 9)
      await request.post(`/api/v1/staff-requests/${open.id}/resolve`, { headers: { 'X-Requested-With': 'dineflow' } })
  }
  await page.goto('/?table=9')
  await send(page, 'Can you call a waiter?')
  await expect(page.getByText(/asked a staff member to come to table 9/)).toBeVisible()
  const kitchen = await browser.newPage()
  await signIn(kitchen, '/kitchen', 'service')
  const panel = kitchen.getByRole('region', { name: 'Tables asking for staff' })
  const row = panel.getByRole('listitem').filter({ hasText: 'Table 9' })
  await expect(row).toContainText('asked for a staff member')
  await expect(row).toContainText('Can you call a waiter?')
  await row.getByRole('button', { name: 'On my way' }).click()
  await expect(row).toContainText('demo-service is on the way')
  await row.getByRole('button', { name: 'Resolved' }).click()
  await expect(kitchen.getByRole('listitem').filter({ hasText: 'Table 9 asked for a staff member' })).toHaveCount(0)
  await kitchen.close()
})

test('staff screens and data require sign-in, and roles limit actions', async ({ page, request, browser }) => {
  expect((await request.get('/api/v1/orders')).status()).toBe(401)
  expect((await request.patch('/api/v1/admin/menu/idli', { data: { price_paise: 1 } })).status()).toBe(401)
  await page.goto('/kitchen')
  await expect(page.getByRole('heading', { name: 'Staff sign in' })).toBeVisible()
  await expect(page.locator('article.ticket')).toHaveCount(0)
  // Place an order so there is a ticket to look at.
  const customer = await browser.newPage()
  await customer.goto('/?table=3')
  await send(customer, 'Add one idli')
  await send(customer, 'Confirm my order')
  await send(customer, 'Yes, confirm')
  await expect(customer.getByText(/Order placed · DF-\d+/)).toBeVisible()
  await customer.close()
  // Service staff see tickets but get no status buttons; the API refuses the change too.
  await signIn(page, '/kitchen', 'service')
  await expect(page.locator('article.ticket').first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Accept', exact: true })).toHaveCount(0)
  const status = await page.evaluate(async () => {
    const orders = await (await fetch('/api/v1/orders')).json()
    const response = await fetch(`/api/v1/orders/${orders[0].id}/status`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'dineflow' },
      body: JSON.stringify({ status: 'ACCEPTED' }),
    })
    return response.status
  })
  expect(status).toBe(403)
  await page.goto('/admin')
  await expect(page.getByRole('heading', { name: 'Not available for your role' })).toBeVisible()
})

test('device simulator: audible turns, review, triple-press confirmation and recovery', async ({ page, request }) => {
  test.setTimeout(120000)
  await apiSignIn(request)
  const made = await request.post('/api/v1/devices', {
    data: { name: 'Simulator table 12', table_number: 12, language: 'en-IN' },
    headers: { 'X-Requested-With': 'dineflow' },
  })
  expect(made.ok()).toBeTruthy()
  const { token, id } = await made.json()
  await page.goto('/device')
  await expect(page.getByText('Simulated hardware', { exact: false })).toBeVisible()
  await page.getByLabel('Device token').fill(token)
  await page.getByRole('button', { name: 'Pair simulator' }).click()
  const ring = page.locator('.device-ring')
  await expect(ring).toHaveAttribute('data-phase', 'ready')
  await expect(page.getByText('Simulator table 12')).toBeVisible()
  const typed = page.getByLabel('Typed test input', { exact: false })
  await typed.fill('Add two idlis')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(ring).toHaveAttribute('data-phase', 'ready', { timeout: 30000 })
  await expect(page.locator('.device-diagnostics')).toContainText('2 × idli')
  await typed.fill('Confirm my order')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(ring).toHaveAttribute('data-phase', 'awaiting_confirmation', { timeout: 30000 })
  // Typed text can never confirm, even the exact phrase.
  await typed.fill('Yes, confirm my order')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(page.locator('.device-log li').first()).toContainText('error', { timeout: 30000 })
  // A single tap only repeats; three quick taps confirm.
  const button = page.getByRole('button', { name: /Device button/ })
  for (let i = 0; i < 3; i++) await button.click({ delay: 30 })
  await expect(ring).toHaveAttribute('data-phase', 'order_placed', { timeout: 30000 })
  await expect(page.locator('.device-diagnostics')).toContainText(/DF-\d+ · NEW/)
  // Reload = device reboot: state is recovered from the server, not from the browser.
  await page.reload()
  await expect(page.locator('.device-diagnostics')).toContainText(/DF-\d+ · NEW/)
  await request.post(`/api/v1/devices/${id}/revoke`, { headers: { 'X-Requested-With': 'dineflow' } })
  await expect(page.getByLabel('Device token')).toBeVisible({ timeout: 15000 })
})

test('the review asks for the deliberate confirmation by default, and the button places one order', async ({ page }) => {
  await page.goto('/?table=10')
  await send(page, 'Add one idli')
  await send(page, 'Confirm my order')
  await expect(page.getByText('Tap “Yes, confirm” to send it').first()).toBeVisible()
  await page.getByRole('button', { name: 'Yes, confirm' }).click()
  await expect(page.getByText(/was sent to the kitchen/).first()).toBeVisible()
})

test('a held order shows a countdown and Stop sends nothing (server responses mocked)', async ({ page }) => {
  // A verified spoken "yes" cannot be produced in a browser test; this exercises the page's handling of the
  // SPOKEN_DISPATCH=hold reply and of the Stop endpoint, which backend/tests/test_dispatch_hold.py covers for real.
  await page.goto('/?table=11')
  await send(page, 'Add one idli')
  let stopped = false
  await page.route('**/api/v1/conversations/message', async (route) => {
    const real = await route.fetch()
    const body = await real.json()
    body.assistant_message = "Okay. I'll send your order to the kitchen in 5 seconds. Tap Stop if you'd like to change anything."
    body.dispatch = { seconds: 30 }
    body.cart = { ...body.cart, dispatch_in: 30 }
    await route.fulfill({ response: real, json: body })
  })
  await page.route('**/dispatch/stop', async (route) => {
    stopped = true
    await route.fulfill({
      json: { state: 'stopped', assistant_message: 'Stopped. Your order has not been sent.', order: null,
              cart: { items: [], version: 0, total_paise: 0, requires_confirmation: false }, language: 'en-IN',
              dispatch: null },
    })
  })
  await send(page, 'Confirm my order')
  await expect(page.getByText(/Sending to the kitchen in \d+ s/)).toBeVisible()
  await expect(page.getByText('Nothing has reached the kitchen yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Stop', exact: true }).click()
  await expect(page.getByText('Stopped. Your order has not been sent.').first()).toBeVisible()
  await expect(page.getByText(/Sending to the kitchen in/)).toHaveCount(0)
  expect(stopped).toBeTruthy()
})
