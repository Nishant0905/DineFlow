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

test('microphone diagnostics and hands-free are hidden until opted in', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText('Microphone evaluation', { exact: true })).toHaveCount(0)
  await page.goto('/?voice-test=1&table=9')
  await expect(page.getByText('Microphone evaluation', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start hands-free mode (experimental)' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'End conversation', exact: true })).toHaveCount(0)
})

test('experimental capture resumes after playback and stops on explicit cancel', async ({ page }) => {
  test.skip(!audio, 'Set DINEFLOW_TEST_AUDIO to a spoken WAV with a quiet tail.')
  // The server voice is primary; refusing it here makes the (mocked, controllable) browser fallback speak.
  await page.route('**/speech/synthesize', (route) => route.fulfill({ status: 503 }))
  await page.addInitScript(() => {
    localStorage.removeItem('dineflow-mute')
    speechSynthesis.getVoices = () => [{ lang: 'en-IN', localService: true }] as SpeechSynthesisVoice[]
    Object.defineProperty(SpeechSynthesisUtterance.prototype, 'voice', { set: () => {}, configurable: true })
    // Mock only playback so the echo interlock can be tested deterministically.
    speechSynthesis.speak = (utterance) => {
      utterance.onstart?.(new SpeechSynthesisEvent('start', { utterance }))
      window.addEventListener('dineflow-test-end-playback', () => {
        utterance.onend?.(new SpeechSynthesisEvent('end', { utterance }))
      }, { once: true })
    }
    const capture = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (options) => {
      const stream = await capture(options)
      const root = document.documentElement
      root.dataset.captureCount = String(Number(root.dataset.captureCount ?? 0) + 1)
      const track = stream.getAudioTracks()[0]
      const stop = track.stop.bind(track)
      track.stop = () => {
        stop()
        root.dataset.captureState = track.readyState
      }
      return stream
    }
  })
  await page.goto('/?voice-test=1&table=10')
  const controls = page.getByRole('button', { name: 'Start hands-free mode (experimental)' })
  await expect(controls).toBeEnabled()
  await controls.click()
  await expect(page.getByRole('button', { name: 'Stop recording and send' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Stop playback' })).toBeVisible({ timeout: 20000 })
  await expect(page.locator('html')).toHaveAttribute('data-capture-count', '1')
  await expect(page.locator('html')).toHaveAttribute('data-capture-state', 'ended')
  await page.evaluate(() => window.dispatchEvent(new Event('dineflow-test-end-playback')))
  await expect(page.locator('html')).toHaveAttribute('data-capture-count', '2', { timeout: 8000 })
  await page.getByRole('button', { name: 'End conversation', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Start speaking' })).toBeEnabled()
  await expect(page.locator('html')).toHaveAttribute('data-capture-state', 'ended')
  await expect(page.getByText('Transcription time', { exact: true })).toBeVisible()
})
