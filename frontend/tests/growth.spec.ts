import { expect, test, type Page } from '@playwright/test'

// Restaurant analytics and group ordering (docs/ANALYTICS.md, docs/GROUP_ORDERING.md). Needs the demo overlay (demo
// accounts + DINEFLOW_INSPECTOR=1). Screenshots go to test-results/ for the write-up.

async function signIn(page: Page, user: string, password: string) {
  await page.getByLabel('Username').fill(user)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  const turn = page.waitForResponse((r) => r.url().endsWith('/conversations/message'))
  await page.getByRole('button', { name: 'Send message' }).click()
  return (await turn).json()
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
})

test('administrators see the analytics dashboard with every range and a labelled preview', async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 900 })
  await page.goto('/admin/analytics')
  await signIn(page, 'demo-admin', 'demo-admin-pass')
  const section = page.locator('section.analytics')
  await expect(section.getByRole('heading', { name: 'Analytics' })).toBeVisible()
  await expect(section.getByText('Confirmed order value', { exact: true })).toBeVisible()
  await expect(section.getByText('Excludes cancelled orders · not payments collected')).toBeVisible()
  for (const name of ['Last 7 days', 'Last 30 days', 'Today']) {
    const response = page.waitForResponse((r) => r.url().includes('/admin/analytics') && r.status() === 200)
    await section.getByRole('button', { name }).click()
    await response
    await expect(section.getByRole('button', { name })).toHaveAttribute('aria-pressed', 'true')
  }
  await section.getByRole('button', { name: 'Custom' }).click()
  await section.getByLabel('From').fill('2026-12-01')
  const custom = page.waitForResponse((r) => r.url().includes('range=custom') && r.status() === 200)
  await section.getByLabel('To').fill('2026-12-13')
  await custom
  await section.getByRole('button', { name: 'Last 30 days' }).click()
  await expect(section.locator('.insights li').first()).toBeVisible()
  await section.screenshot({ path: 'test-results/analytics-live.png' })
  const preview = page.waitForResponse((r) => r.url().includes('preview=true') && r.status() === 200)
  await section.getByRole('button', { name: 'Preview sample' }).click()
  await preview
  await expect(section.getByText(/PREVIEW — sample data/)).toBeVisible()
  await expect(section.locator('.chart svg').first()).toBeVisible()
  await expect(section.getByText('Most ordered dishes')).toBeVisible()
  await section.screenshot({ path: 'test-results/analytics-preview.png' })
})

test('the dashboard fits a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/admin/analytics')
  await signIn(page, 'demo-admin', 'demo-admin-pass')
  const section = page.locator('section.analytics')
  await section.getByRole('button', { name: 'Preview sample' }).click()
  await expect(section.getByText(/PREVIEW — sample data/)).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)
  await section.screenshot({ path: 'test-results/analytics-mobile.png' })
})

test('kitchen staff do not see analytics and the API refuses them', async ({ page }) => {
  await page.goto('/admin')
  await signIn(page, 'demo-kitchen', 'demo-kitchen-pass')
  await expect(page.getByRole('heading', { name: 'Menu management' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Analytics' })).toHaveCount(0)
  await page.goto('/admin/analytics')
  await expect(page.getByRole('heading', { name: 'Not available for your role' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Analytics' })).toHaveCount(0)
  expect((await page.request.get('/api/v1/admin/analytics')).status()).toBe(403)
})

test('a group meal is suggested without changing the cart, added on request, and inspected', async ({ browser, page }) => {
  await page.goto('/?table=12')
  const first = await send(page, 'We are four people, two vegetarian and two non-vegetarian. Our budget is ₹1,000.')
  expect(first.group_plan).toBe('proposal')
  expect(first.cart.items).toHaveLength(0)
  expect(first.assistant_message).toContain('within your ₹1,000 budget')
  const added = await send(page, 'Add that')
  expect(added.group_plan).toBe('executed')
  expect(added.cart.total_paise).toBeLessThanOrEqual(100000)
  const ordinary = await send(page, 'Give me one masala dosa')
  expect(ordinary.group_plan).toBeUndefined()
  const session = await page.evaluate(() => sessionStorage.getItem('dineflow-table-12'))
  const caps = await (await page.request.get('/api/v1/capabilities')).json()
  if (!caps.inspector) return
  const staff = await browser.newPage()
  await staff.setViewportSize({ width: 1360, height: 1000 })
  await staff.goto('/inspect')
  await signIn(staff, 'demo-admin', 'demo-admin-pass')
  await staff.getByRole('button', { name: new RegExp(session!.slice(0, 8)) }).click()
  const proposal = staff.locator('.inspector-events > li', { hasText: 'Our budget is ₹1,000' })
  await expect(proposal).toContainText('Group request')
  await expect(proposal).toContainText('diners: 4')
  await expect(proposal).toContainText('budget: ₹1,000')
  await expect(proposal).toContainText('Proposed meal')
  await expect(proposal).toContainText('combinations evaluated')
  const accepted = staff.locator('.inspector-events > li', { hasText: 'Add that' })
  await expect(accepted).toContainText('Committed')
  await expect(accepted).toContainText('atomic')
  await proposal.screenshot({ path: 'test-results/inspector-group.png' })
  await staff.close()
})
