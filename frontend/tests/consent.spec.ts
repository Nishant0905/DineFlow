import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Spoken demonstration mode (SPOKEN_CONFIRMATION=spoken) through real Chromium capture: getUserMedia with echo
// cancellation and noise suppression, MediaRecorder, the server's FFmpeg, local recognition, the consent verifier and
// the one-voice check. DINEFLOW_CONSENT_AUDIO is one person saying "Yes, confirm" in a reverberant room (Chromium
// loops it as the microphone). docs/SPOKEN_CONFIRMATION.md, "Second spoken confirmation".
const audio = process.env.DINEFLOW_CONSENT_AUDIO
test.use({
  permissions: ['microphone'],
  launchOptions: {
    args: audio
      ? ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-audio-capture=${audio}`]
      : [],
  },
})

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.transcript p')).toHaveText(value)
}

async function kitchenOrders(request: APIRequestContext, table: number) {
  const login = await request.post('/api/v1/staff/login', { data: { username: 'demo-admin', password: 'demo-admin-pass' } })
  expect(login.ok()).toBe(true)
  const orders = (await (await request.get('/api/v1/orders')).json()) as { table_number: number }[]
  return orders.filter((order) => order.table_number === table).length
}

async function sayIntoMicrophone(page: Page) {
  // After a refusal the microphone button reads "Try again"; it starts a fresh recording.
  await page.getByRole('button', { name: /^(Start speaking|Try again)$/ }).click()
  await expect(page.getByText(/Listening… · 0:0[4-9]/)).toBeVisible({ timeout: 9000 })
  const response = page.waitForResponse((r) => r.url().endsWith('/speech/transcribe'))
  await page.getByRole('button', { name: 'Stop recording and send' }).click()
  return response
}

test('a reverberant single speaker completes a spoken order with at most one more "Yes, confirm"', async ({ page, request }) => {
  test.skip(!audio, 'Set DINEFLOW_CONSENT_AUDIO to a reverberant one-speaker "Yes, confirm" WAV.')
  test.setTimeout(120_000) // Two real recordings, local recognition and the stop window.
  const capabilities = await (await request.get('/api/v1/capabilities')).json()
  test.skip(capabilities.confirmation?.mode !== 'spoken_demo', 'Needs SPOKEN_CONFIRMATION=spoken.')
  const table = 11
  const before = await kitchenOrders(request, table)
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  await page.goto(`/?voice-test=1&table=${table}`)
  await expect(page.locator('.speech-badge .online')).toBeVisible()
  await send(page, 'two idlis and one filter coffee')
  await send(page, 'confirm my order')
  await expect(page.locator('.confirmation')).toContainText('Say “Yes, confirm” to place it')

  const first = await sayIntoMicrophone(page)
  const check = page.getByRole('region', { name: 'Spoken confirmation check' })
  await expect(check.getByTestId('consent-mode')).toHaveText('Spoken (demonstration)')
  await expect(check.getByTestId('consent-transcript')).toContainText(/confirm/i)
  await expect(check.getByTestId('consent-overlap')).toContainText('threshold 0.25')
  if (first.status() === 422) {
    // The one-voice check was unsure: nothing placed, the customer is asked for one more "Yes, confirm".
    expect((await first.json()).code).toBe('consent_recheck')
    await expect(page.getByRole('alert')).toContainText('say “Yes, confirm” once more now')
    await expect(check.getByTestId('consent-step')).toHaveText('First spoken confirmation')
    expect(await kitchenOrders(request, table)).toBe(before)
    const second = await sayIntoMicrophone(page)
    expect(second.status()).toBe(200)
    await expect(check.getByTestId('consent-step')).toHaveText('Second spoken confirmation')
  } else {
    expect(first.status()).toBe(200)
  }
  await expect(check.getByTestId('consent-result')).toHaveText('Accepted: confirmation receipt issued')
  await expect(page.getByText(/Sending to the kitchen in/)).toBeVisible({ timeout: 15000 })
  expect(await kitchenOrders(request, table)).toBe(before) // Nothing reaches the kitchen during the stop window.
  await expect(page.getByText('Order placed').first()).toBeVisible({ timeout: 30000 })
  expect(await kitchenOrders(request, table)).toBe(before + 1)
})
