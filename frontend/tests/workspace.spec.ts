import { expect, test, type Page } from '@playwright/test'

// Unified administrator workspace (/admin, /admin/<section>). Needs the demo overlay (demo accounts +
// DINEFLOW_INSPECTOR=1). Screenshots go to test-results/ for the write-up.

async function signIn(page: Page, user: string, password: string) {
  await expect(page.getByRole('heading', { name: 'Staff sign in' })).toBeVisible()
  await page.getByLabel('Username').fill(user)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText(`Signed in as ${user}`)).toBeVisible()
}

const SECTIONS: [string, string, string][] = [
  ['Restaurant overview', '/admin/overview', 'Restaurant overview'],
  ['Restaurant analytics', '/admin/analytics', 'Analytics'],
  ['Menu management', '/admin/menu', 'Menu management'],
  ['Intelligence Inspector', '/admin/inspector', 'Intelligence Inspector'],
  ['Kitchen and orders', '/admin/kitchen', 'Kitchen and order management'],
  ['Staff assistance', '/admin/requests', 'Staff assistance requests'],
  ['Device management', '/admin/devices', 'Device management'],
  ['API usage and budget', '/admin/usage', 'API usage and budget'],
  ['Settings', '/admin/settings', 'Settings'],
]

test('one administrator sign-in opens every section from the sidebar, and the old URLs still work', async ({ page }) => {
  test.setTimeout(90_000)
  await page.setViewportSize({ width: 1360, height: 900 })
  await page.goto('/admin')
  await signIn(page, 'demo-admin', 'demo-admin-pass')
  const nav = page.getByRole('navigation', { name: 'Administration sections' })
  await expect(page.getByRole('heading', { name: 'Restaurant overview', level: 2 })).toBeVisible()
  await expect(page.getByText('Confirmed orders', { exact: true })).toBeVisible()
  for (const [label, path, heading] of SECTIONS) {
    await nav.getByRole('link', { name: label }).click()
    await expect(page).toHaveURL(new RegExp(`${path}$`))
    await expect(page.getByRole('heading', { name: heading, exact: true }).first()).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Staff sign in' })).toHaveCount(0)
    await expect(page.getByRole('alert')).toHaveCount(0) // every section loaded its data
    await expect(nav.getByRole('link', { name: label })).toHaveAttribute('aria-current', 'page')
  }
  // A capability this release does not have is reported, not offered as a page.
  await expect(nav.getByText('Tables and sessions')).toBeVisible()
  await expect(nav.getByText('Not in this release')).toBeVisible()
  await expect(nav.getByRole('link', { name: /Tables and sessions/ })).toHaveCount(0)
  await page.goto('/admin/tables')
  await expect(page.getByText(/no table or session management API/)).toBeVisible()

  // Usage shows the meter and allowance; the inspector reads genuine sessions (or says none yet).
  await page.goto('/admin/usage')
  await expect(page.getByText('Monthly allowance')).toBeVisible()
  await page.screenshot({ path: 'test-results/workspace-usage.png' })

  // Direct URLs stay, and need no second sign-in.
  await page.goto('/kitchen')
  await expect(page.getByRole('heading', { name: 'Kitchen dashboard' })).toBeVisible()
  await page.goto('/inspect')
  await expect(page.getByRole('heading', { name: 'Intelligence Inspector', level: 1 })).toBeVisible()
  await page.goto('/admin/menu')
  await expect(page.getByRole('button', { name: '+ Add New Dish' })).toBeVisible()
  await page.screenshot({ path: 'test-results/workspace-menu.png' })

  // Back to the customer screen.
  await page.getByRole('link', { name: 'Back to customer ordering' }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { name: 'The Bengaluru Kitchen' })).toBeVisible()
})

test('the inspector inside the workspace shows a real session from the customer screen', async ({ page, context }) => {
  test.setTimeout(60_000)
  const customer = await context.newPage()
  await customer.addInitScript(() => localStorage.setItem('dineflow-mute', 'true'))
  await customer.goto('/?table=8')
  const text = customer.getByRole('textbox', { name: 'Type what you’d say…' })
  if (!(await text.isVisible())) await customer.getByRole('button', { name: 'Type instead' }).click()
  await text.fill('Two idlis please')
  const turn = customer.waitForResponse((r) => r.url().endsWith('/conversations/message'))
  await customer.getByRole('button', { name: 'Send message' }).click()
  await turn
  const sid = (await customer.evaluate(() => sessionStorage.getItem('dineflow-table-8')))!
  await page.goto('/admin/inspector')
  await signIn(page, 'demo-admin', 'demo-admin-pass')
  const sessions = page.getByRole('navigation', { name: 'Inspected sessions' })
  await expect(sessions.getByText(sid.slice(0, 8))).toBeVisible()
  await sessions.getByText(sid.slice(0, 8)).click()
  await expect(page.getByText('Committed state now (read from SQLite)')).toBeVisible()
  await expect(page.locator('.inspector-live')).toContainText('2 × Idli')
  await page.screenshot({ path: 'test-results/workspace-inspector.png' })
})

test('kitchen accounts get only kitchen sections and never administrator data', async ({ page }) => {
  await page.goto('/admin')
  await signIn(page, 'demo-kitchen', 'demo-kitchen-pass')
  const nav = page.getByRole('navigation', { name: 'Administration sections' })
  await expect(page.getByRole('heading', { name: 'Menu management' })).toBeVisible()
  for (const hidden of ['Restaurant overview', 'Restaurant analytics', 'Intelligence Inspector', 'Device management',
    'API usage and budget']) {
    await expect(nav.getByRole('link', { name: hidden })).toHaveCount(0)
  }
  for (const shown of ['Menu management', 'Kitchen and orders', 'Staff assistance', 'Settings']) {
    await expect(nav.getByRole('link', { name: shown })).toBeVisible()
  }
  await expect(page.getByRole('button', { name: '+ Add New Dish' })).toHaveCount(0)
  for (const path of ['/admin/analytics', '/admin/inspector', '/admin/devices', '/admin/usage', '/admin/overview']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { name: 'Not available for your role' })).toBeVisible()
  }
  const statuses = await page.evaluate(async () =>
    Promise.all(
      ['/api/v1/admin/analytics', '/api/v1/inspector/sessions', '/api/v1/devices', '/api/v1/admin/summary'].map(
        async (url) => (await fetch(url)).status,
      ),
    ),
  )
  expect(statuses).toEqual([403, 403, 403, 403])
})

test('signed-out visitors see the sign-in form on every section', async ({ page }) => {
  for (const path of ['/admin', '/admin/analytics', '/admin/inspector', '/admin/devices']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { name: 'Staff sign in' })).toBeVisible()
    await expect(page.getByRole('navigation', { name: 'Administration sections' })).toHaveCount(0)
  }
})

test('the workspace fits a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/admin/overview')
  await signIn(page, 'demo-admin', 'demo-admin-pass')
  await expect(page.getByRole('navigation', { name: 'Administration sections' })).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)
  await page.screenshot({ path: 'test-results/workspace-phone.png', fullPage: false })
})
