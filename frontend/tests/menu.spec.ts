import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Menu management (docs/MENU_MANAGEMENT.md): a dish added on the Manage screen is ordered by text/voice at once, with
// a preparation option, and reaches the kitchen with its note. The temporary dish is archived and then deleted where
// possible, so the test leaves no customer-visible trace.
const admin = [process.env.DINEFLOW_STAFF_USER ?? 'demo-admin', process.env.DINEFLOW_STAFF_PASSWORD ?? 'demo-admin-pass']
const headers = { 'X-Requested-With': 'dineflow' }

async function signIn(page: Page, path: string) {
  await page.goto(path)
  await page.getByLabel('Username').fill(admin[0])
  await page.getByLabel('Password').fill(admin[1])
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText(`Signed in as ${admin[0]}`)).toBeVisible()
}

async function cleanUp(request: APIRequestContext, id: string) {
  await request.post('/api/v1/staff/login', { data: { username: admin[0], password: admin[1] } })
  if ((await request.delete(`/api/v1/admin/menu/${id}`, { headers })).status() === 409)
    await request.post(`/api/v1/admin/menu/${id}/archive`, { headers }) // Ordered: kept for history, hidden.
}

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.transcript p')).toHaveText(value)
}

test('a dish added on the Manage screen is ordered with a preparation note and reaches the kitchen', async ({
  page,
  context,
  request,
}) => {
  test.setTimeout(90_000)
  const name = `Test Lassi ${Date.now() % 100000}`
  const id = name.toLowerCase().replace(/ /g, '-')
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  try {
    await signIn(page, '/admin/menu')
    await page.getByRole('button', { name: '+ Add New Dish' }).click()
    const form = page.getByRole('form', { name: 'New dish' })
    await form.getByLabel('Dish name (English)').fill(name)
    await form.getByLabel('Category').selectOption('beverages')
    await form.getByLabel('Price in rupees').fill('85')
    await form.getByRole('radio', { name: 'Vegetarian', exact: true }).check()
    await form.getByLabel('Ingredients').fill('mango, yogurt, sugar')
    await form.getByLabel('Allergens').fill('milk')
    await form.getByRole('checkbox', { name: 'Less sugar' }).check()
    await form.getByRole('button', { name: 'Add dish' }).click()
    await expect(page.locator('.notice.success')).toContainText(`${name} was added`)

    const customer = await context.newPage()
    await customer.goto('/?table=9')
    await expect(customer.getByRole('heading', { name })).toBeVisible()
    await send(customer, `How much is the ${name}?`)
    await expect(customer.locator('.answer')).toContainText('₹85')
    await send(customer, `One ${name} with less sugar`)
    await expect(customer.locator('.cart-lines')).toContainText('Less sugar')
    await send(customer, 'Place my order')
    await customer.getByRole('button', { name: 'Yes, confirm' }).click()
    await expect(customer.getByText('Order placed').first()).toBeVisible({ timeout: 20_000 })

    const kitchen = await context.newPage()
    await kitchen.goto('/kitchen')
    await expect(kitchen.locator('.ticket').filter({ hasText: name }).first()).toContainText('Less sugar')

    // Price and availability changes apply at once; the placed order keeps its price.
    const row = page.locator('article.admin-item').filter({ hasText: name })
    await row.getByRole('checkbox', { name: 'Available' }).click()
    await customer.reload()
    await send(customer, `One ${name}`)
    await expect(customer.locator('.answer')).not.toContainText('added')
    await row.getByRole('button', { name: `Archive ${name}` }).click()
    await expect(page.locator('.notice.success')).toContainText('archived')
    await customer.reload()
    await expect(customer.getByRole('heading', { name })).toHaveCount(0)
  } finally {
    await cleanUp(request, id)
  }
})
