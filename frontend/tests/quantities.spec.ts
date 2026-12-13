import { expect, test, type Page } from '@playwright/test'

// Relative vs absolute quantity changes, checked in the cart panel AND in the stored cart (docs/QUANTITY_SEMANTICS.md),
// plus the confirmation copy for the button default and the explicit spoken demonstration mode.

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  const turn = page.waitForResponse((r) => r.url().endsWith('/conversations/message'))
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.locator('.transcript p')).toHaveText(value)
  return (await turn).json()
}

async function panel(page: Page) {
  const rows = await page.locator('.cart-lines li').evaluateAll((items) =>
    items.map((li) => [li.querySelector('strong')?.textContent ?? '', li.querySelector('.stepper span')?.textContent ?? '']),
  )
  return Object.fromEntries(rows.map(([name, quantity]) => [name, Number(quantity)]))
}

async function stored(page: Page, table: number) {
  const session = await page.evaluate((t) => sessionStorage.getItem(`dineflow-table-${t}`), table)
  const cart = await (await page.request.get(`/api/v1/sessions/${session}/cart`)).json()
  return Object.fromEntries(cart.items.map((i: { item_id: string; quantity: number }) => [i.item_id, i.quantity]))
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
})

test('a compound relative change updates the existing quantities in the panel and the database', async ({ page }) => {
  await page.goto('/?table=8')
  await send(page, 'Two masala dosas and two filter coffees')
  await expect.poll(() => panel(page)).toEqual({ 'Masala Dosa': 2, 'Filter Coffee': 2 })
  const reply = await send(page, 'Remove one coffee and add one masala dosa')
  expect(reply.requires_clarification).toBeFalsy()
  // Template wording offline; the enhanced profile may reword it naturally ("one … three"), never the numbers.
  await expect(page.locator('.answer')).toContainText(/now have (1 ×|one) Filter Coffee and (3 ×|three) Masala Dosa/i)
  await expect.poll(() => panel(page)).toEqual({ 'Masala Dosa': 3, 'Filter Coffee': 1 })
  expect(await stored(page, 8)).toEqual({ 'masala-dosa': 3, 'filter-coffee': 1 })
})

test('add one, make it N and reduce by N each mean what they say', async ({ page }) => {
  await page.goto('/?table=9')
  await send(page, 'Three idlis')
  await send(page, 'Add another idli')
  expect(await stored(page, 9)).toEqual({ idli: 4 })
  await send(page, 'Make it two idlis')
  expect(await stored(page, 9)).toEqual({ idli: 2 })
  await send(page, 'Add one coffee')
  await send(page, 'Make the coffee quantity three')
  expect(await stored(page, 9)).toEqual({ idli: 2, 'filter-coffee': 3 })
  await send(page, 'Reduce the coffee by two')
  await expect.poll(() => panel(page)).toEqual({ 'Idli (2 pieces)': 2, 'Filter Coffee': 1 })
  expect(await stored(page, 9)).toEqual({ idli: 2, 'filter-coffee': 1 })
})

test('remove one item asks which dish and changes nothing until answered', async ({ page }) => {
  await page.goto('/?table=10')
  await send(page, 'Two idlis and one filter coffee')
  await send(page, 'Remove one item')
  await expect(page.locator('.answer')).toContainText('Idli (2 pieces) or Filter Coffee')
  expect(await stored(page, 10)).toEqual({ idli: 2, 'filter-coffee': 1 })
  await send(page, 'the idli')
  expect(await stored(page, 10)).toEqual({ idli: 1, 'filter-coffee': 1 })
})

test('the default review asks for the tap, never for a spoken yes', async ({ page }) => {
  const caps = await (await page.request.get('/api/v1/capabilities')).json()
  test.skip(caps.confirmation?.mode !== 'button', 'Run against the default (button) configuration.')
  await page.goto('/?table=11')
  await send(page, 'One idli')
  await send(page, 'Confirm the order')
  await expect(page.locator('.confirmation')).toContainText('tap “Yes, confirm” to send it to the kitchen')
  await expect(page.getByTestId('spoken-confirmation-demo')).toHaveCount(0)
})

test('the spoken demonstration mode is labelled as such', async ({ page }) => {
  await page.route('**/api/v1/capabilities', async (route) => {
    const response = await route.fetch()
    const body = await response.json()
    await route.fulfill({ response, json: { ...body, confirmation: { mode: 'spoken_demo', spoken_consent_places_order: true, production_safe: false } } })
  })
  await page.goto('/?table=12')
  await send(page, 'One idli')
  await send(page, 'Confirm the order')
  await expect(page.getByTestId('spoken-confirmation-demo')).toHaveText('Voice confirmation: demonstration mode')
  await expect(page.locator('.confirmation')).toContainText('Say “Yes, confirm” to place it')
})
