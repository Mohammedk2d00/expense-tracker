import { expect, test } from '@playwright/test'
import { mainText, signIn, watchErrors } from './helpers'

// No internet: an expense added offline counts on the dashboard at once, the app still opens after a reload,
// and everything is sent (once) when the connection comes back. Signing out with unsent entries warns first.
test('expenses added offline count at once and sync when back online', async ({ page, context }) => {
  const noErrors = watchErrors(page)
  await signIn(page, 'erin')
  await page.goto('/categories')
  await page.getByLabel('New category').fill('Food')
  await page.getByRole('button', { name: 'Add' }).click()
  await expect(page.locator('.tag', { hasText: 'Food' })).toBeVisible()

  await page.goto('/')
  await page.evaluate(() => navigator.serviceWorker.ready)
  await page.reload() // now the service worker controls the page, so it can open offline later
  await expect(page.locator('.card.accent')).toContainText('$0.00')

  await context.setOffline(true)
  await page.getByRole('link', { name: 'Expenses' }).first().click()
  await page.getByRole('button', { name: 'Add expense' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Title').fill('Offline lunch')
  await dialog.getByLabel(/Amount/).fill('12')
  await dialog.locator('select').selectOption({ label: 'Food' })
  await dialog.getByRole('button', { name: 'Add expense' }).click()
  await expect(page.locator('.offline-bar')).toContainText('1 entry waiting to sync')
  await expect(page.locator('.tx', { hasText: 'Offline lunch' })).toContainText('Waiting to sync')

  await page.getByRole('link', { name: 'Dashboard' }).first().click()
  await expect(page.locator('.card.accent')).toContainText('-$12.00') // Left counts it straight away

  await page.reload() // opens from the service worker with no connection
  await expect(page.locator('.offline-bar')).toContainText("You're offline")
  await page.getByRole('link', { name: 'Expenses' }).first().click()
  await page.getByRole('button', { name: 'Add expense' }).click()
  await dialog.getByLabel('Title').fill('Offline taxi')
  await dialog.getByLabel(/Amount/).fill('3')
  await dialog.locator('select').selectOption({ label: 'Food' }) // category names kept for offline use
  await dialog.getByRole('button', { name: 'Add expense' }).click()
  await expect(page.locator('.offline-bar')).toContainText('2 entries waiting to sync')

  page.once('dialog', (d) => { expect(d.message()).toContain('not sent yet'); d.dismiss() })
  await page.goto('/settings').catch(() => undefined) // offline: a full navigation is served by the worker
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible() // dismissed: still signed in

  await context.setOffline(false)
  await expect(page.locator('.offline-bar')).toBeHidden()
  await page.goto('/expenses')
  await expect(page.locator('.tx', { hasText: 'Offline lunch' })).toHaveCount(1)
  await expect(page.locator('.tx', { hasText: 'Offline taxi' })).toHaveCount(1)
  expect(await mainText(page)).not.toContain('Waiting to sync')
  noErrors()
})
