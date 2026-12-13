import { expect, test, type Page } from '@playwright/test'

// Dietary intelligence (docs/DIETARY_INTELLIGENCE.md): nutrition edited in the existing Add / Edit dish form applies to
// the next answer; an allergy conflict reaches the kitchen as a ticket that cannot be prepared until staff verify it.
// Restores what it changes (the dish's nutrition) so the stack is left as found.
const admin = [process.env.DINEFLOW_STAFF_USER ?? 'demo-admin', process.env.DINEFLOW_STAFF_PASSWORD ?? 'demo-admin-pass']
const headers = { 'X-Requested-With': 'dineflow' }

async function signIn(page: Page, path: string) {
  await page.goto(path)
  await page.getByLabel('Username').fill(admin[0])
  await page.getByLabel('Password').fill(admin[1])
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText(`Signed in as ${admin[0]}`)).toBeVisible()
}

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.transcript p')).toHaveText(value)
}

test('nutrition edited in the dish form is used by the next answer', async ({ page, context, request }) => {
  test.setTimeout(90_000)
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  await request.post('/api/v1/staff/login', { data: { username: admin[0], password: admin[1] } })
  const before = (await (await request.get('/api/v1/admin/menu', { headers })).json()).items.find(
    (i: { id: string }) => i.id === 'kesari-bath',
  )
  try {
    await signIn(page, '/admin/menu')
    await page.getByRole('button', { name: 'Edit Kesari Bath' }).click()
    const form = page.getByRole('form', { name: 'Edit Kesari Bath' })
    await form.getByText('Nutrition, recipe and dietary facts (optional)').click()
    await expect(form.getByLabel('Calories (kcal)')).toHaveValue('330')
    await form.getByLabel('Calories (kcal)').fill('-4')
    await form.getByRole('button', { name: 'Save changes' }).click()
    await expect(form.getByRole('alert')).toContainText('Calories (kcal)') // Refused locally, nothing saved.
    await form.getByLabel('Calories (kcal)').fill('310')
    await form.getByRole('button', { name: 'Save changes' }).click()
    await expect(form).toBeHidden() // Saved: the edit form closes.

    const customer = await context.newPage()
    await customer.goto('/?table=10')
    await send(customer, 'How many calories are in kesari bath?')
    await expect(customer.locator('.answer')).toContainText('310 kcal')
    await expect(customer.locator('.cart-lines')).toHaveCount(0)
  } finally {
    const { updated_at: _stamped, ...nutrition } = before.nutrition // Server-owned date: never sent back.
    const restored = await request.patch('/api/v1/admin/menu/kesari-bath', { headers, data: { nutrition } })
    expect(restored.status()).toBe(200)
  }
})

test('an allergy conflict cannot be prepared until the kitchen verifies it', async ({ page, context }) => {
  test.setTimeout(90_000)
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  await page.goto('/?table=11')
  await send(page, "I'm allergic to peanuts")
  await expect(page.locator('.answer')).toContainText('peanut allergy')
  await send(page, 'Give me one masala dosa')
  await expect(page.locator('.answer')).toContainText('verify')
  await expect(page.locator('.cart-lines')).toContainText('peanut allergy')
  await send(page, 'Place my order')
  await expect(page.locator('.answer')).toContainText('verif')
  await page.getByRole('button', { name: 'Yes, confirm' }).click()
  await expect(page.getByText('Order placed').first()).toBeVisible({ timeout: 20_000 })

  const kitchen = await context.newPage()
  await signIn(kitchen, '/kitchen')
  const ticket = kitchen.locator('.ticket').filter({ hasText: 'Table 11' }).filter({ hasText: 'Masala Dosa' }).first()
  await expect(ticket.locator('.allergy-banner')).toHaveText('Allergy verification required before preparing')
  await ticket.getByRole('button', { name: 'Accept' }).click()
  await expect(ticket.getByRole('button', { name: 'Start preparing' })).toBeDisabled()
  await ticket.getByRole('button', { name: 'Verified safe to prepare' }).click()
  await expect(ticket.locator('.allergy-banner')).toHaveText('Allergy verification recorded')
  await expect(ticket.getByRole('button', { name: 'Start preparing' })).toBeEnabled()
  await expect(ticket).toContainText('verified by demo-admin')
})
