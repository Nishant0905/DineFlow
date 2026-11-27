import { expect, test } from '@playwright/test'

const audio = process.env.DINEFLOW_TEST_AUDIO
test.use({
  permissions: ['microphone'],
  launchOptions: {
    args: audio
      ? [
          '--use-fake-device-for-media-stream',
          '--use-fake-ui-for-media-stream',
          `--use-file-for-fake-audio-capture=${audio}`,
        ]
      : [],
  },
})

test('MediaRecorder uploads a synthetic spoken fixture to real local Whisper', async ({ page, request }) => {
  test.skip(!audio, 'Set DINEFLOW_TEST_AUDIO to an English vegetarian-budget WAV fixture.')
  const capabilities = await (await request.get('/api/v1/capabilities')).json()
  expect(capabilities.speech.available).toBe(true)
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  await page.goto('/?table=8')
  await expect(page.locator('.speech-badge .online')).toBeVisible()
  await page.getByRole('button', { name: 'Start speaking' }).click()
  await expect(page.getByRole('button', { name: 'Stop recording and send' })).toBeVisible()
  await expect(page.getByText(/Listening… · 0:0[5-9]/)).toBeVisible({ timeout: 8000 })
  const response = page.waitForResponse((r) => r.url().endsWith('/speech/transcribe'))
  await page.getByRole('button', { name: 'Stop recording and send' }).click()
  expect((await response).status()).toBe(200)
  await expect(page.locator('.transcript p')).toContainText(/vegetarian/i, { timeout: 15000 })
  await expect(page.getByRole('heading', { name: 'Recommended for you' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
})
