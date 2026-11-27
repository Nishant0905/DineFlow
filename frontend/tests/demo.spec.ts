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

test('an absent synthesis voice leaves a readable answer and ordering controls', async ({ page }) => {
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
