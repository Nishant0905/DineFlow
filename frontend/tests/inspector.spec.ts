import { expect, test, type Page } from '@playwright/test'

// Intelligence Inspector (/inspect): administrator-only, shows the recorded turn and the committed state, and is
// separate from the customer screen. Needs the demo overlay (demo accounts + DINEFLOW_INSPECTOR=1).

async function send(page: Page, value: string) {
  const text = page.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await page.getByRole('button', { name: 'Type instead' }).click()
  await text.fill(value)
  const turn = page.waitForResponse((r) => r.url().endsWith('/conversations/message'))
  await page.getByRole('button', { name: 'Send message' }).click()
  return (await turn).json()
}

async function signIn(page: Page, user: string, password: string) {
  await page.getByLabel('Username').fill(user)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
})

test('the inspector shows a compound turn with its plan, committed change and resulting cart', async ({
  browser,
  page,
}) => {
  const caps = await (await page.request.get('/api/v1/capabilities')).json()
  test.skip(!caps.inspector, 'Run against a build with the demo overlay (DINEFLOW_INSPECTOR=1).')
  await page.goto('/?table=11')
  await send(page, 'Two masala dosas and one filter coffee')
  const reply = await send(page, 'Remove the coffee and add one plain dosa')
  expect(reply.diagnostics).toBeUndefined() // Inspection never changes what the customer receives.
  const session = await page.evaluate(() => sessionStorage.getItem('dineflow-table-11'))

  const staff = await browser.newPage()
  await staff.goto('/inspect')
  await signIn(staff, 'demo-admin', 'demo-admin-pass')
  await expect(staff.getByRole('heading', { name: 'Intelligence Inspector' })).toBeVisible()
  await staff.getByRole('button', { name: new RegExp(session!.slice(0, 8)) }).click()
  const latest = staff.locator('.inspector-events > li').first()
  await expect(latest).toContainText('Remove the coffee and add one plain dosa')
  await expect(latest).toContainText('Filter Coffee: 1 → 0')
  await expect(latest).toContainText('Plain Dosa: 0 → 1')
  await expect(latest).toContainText('relative')
  await expect(staff.locator('.inspector-live')).toContainText('2 × Masala Dosa, 1 × Plain Dosa')
  await staff.close()
})

test('kitchen staff cannot open the inspector', async ({ page }) => {
  const caps = await (await page.request.get('/api/v1/capabilities')).json()
  test.skip(!caps.inspector, 'Run against a build with the demo overlay (DINEFLOW_INSPECTOR=1).')
  await page.goto('/inspect')
  await signIn(page, 'demo-kitchen', 'demo-kitchen-pass')
  await expect(page.getByRole('heading', { name: 'Intelligence Inspector' })).toHaveCount(0)
  const response = await page.request.get('/api/v1/inspector/sessions')
  expect([401, 403]).toContain(response.status())
})
