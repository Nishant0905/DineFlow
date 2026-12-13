import { expect, test, type Page } from '@playwright/test'

test.use({
  permissions: ['microphone'],
  launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] },
})

async function heldOrder(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('dineflow-mute', 'true')
    document.documentElement?.setAttribute('data-mic-calls', '0')
    const acquire = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = (constraints) => {
      const root = document.documentElement
      root.dataset.micCalls = String(Number(root.dataset.micCalls ?? 0) + 1)
      return acquire(constraints)
    }
  })
  await page.goto('/?table=11')
  await page.getByRole('button', { name: 'Type instead' }).click()
  await page.getByRole('textbox', { name: 'Type what you’d say…' }).fill('Add one idli')
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.cart-lines')).toContainText('Idli')
  await page.route('**/api/v1/conversations/message', async (route) => {
    const real = await route.fetch()
    const reply = await real.json()
    await route.fulfill({ response: real, json: {
      ...reply,
      dispatch: { seconds: 30 },
      cart: { ...reply.cart, confirmation_state: 'holding', hold_id: 'aabbccddeeff1122', dispatch_in: 30 },
    } })
  })
  await page.getByRole('button', { name: 'Review order' }).click()
  await expect(page.getByText(/Sending to the kitchen in \d+ s/)).toBeVisible()
}

test('the microphone waits for server acknowledgement, then uploads with the interruption id', async ({ page }) => {
  await heldOrder(page)
  let release!: () => void
  const ack = new Promise<void>((resolve) => { release = resolve })
  const id = 'b0f10520-8075-4a91-a6cc-b778ffac6e54'
  await page.route('**/dispatch/recording', async (route) => {
    expect(route.request().postDataJSON().hold_id).toBe('aabbccddeeff1122')
    await ack
    await route.fulfill({ json: {
      interruption_id: id,
      cart: { items: [], total_paise: 0, version: 1, requires_confirmation: false, confirmation_state: 'recording' },
    } })
  })
  await page.route('**/speech/transcribe', async (route) => {
    expect(route.request().postData()).toContain(id)
    await route.fulfill({
      json: { transcript: 'Stop', needs_review: true, confirmation_confident: false, interruption_id: id },
    })
  })
  const registration = page.waitForRequest('**/dispatch/recording')
  await page.getByRole('button', { name: 'Start speaking' }).click()
  await registration
  try {
    expect(await page.locator('html').getAttribute('data-mic-calls') ?? '0').toBe('0')
    await expect(page.getByText(/Sending to the kitchen in \d+ s/)).toBeVisible()
  } finally {
    release()
  }
  await expect(page.getByRole('button', { name: 'Stop recording and send' })).toBeVisible()
  await expect(page.getByText(/Sending to the kitchen in \d+ s/)).toHaveCount(0)
  // Give MediaRecorder time to produce a chunk on headless Chromium.
  await expect(page.getByText(/Listening… · 0:01/)).toBeVisible()
  await page.getByRole('button', { name: 'Stop recording and send' }).click()
  await expect(page.getByRole('textbox', { name: 'Type what you’d say…' })).toHaveValue('Stop')
})

test('a refused registration surfaces the failure and leaves the microphone closed', async ({ page }) => {
  await heldOrder(page)
  await page.route('**/dispatch/recording', (route) => route.fulfill({
    status: 409, json: { detail: 'The hold has already ended.' },
  }))
  await page.getByRole('button', { name: 'Start speaking' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Could not register the recording' })).toBeVisible()
  expect(await page.locator('html').getAttribute('data-mic-calls') ?? '0').toBe('0')
  await expect(page.getByText('Stopped. Your order has not been sent.')).toHaveCount(0)
})
