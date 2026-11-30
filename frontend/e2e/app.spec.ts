import { expect, test, type Page } from '@playwright/test'
import { mainText, signIn, watchErrors } from './helpers'

async function addEntry(page: Page, kind: 'expense' | 'income', title: string, amount: string, category?: string) {
  await page.getByRole('button', { name: `Add ${kind}` }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Title').fill(title)
  await dialog.getByLabel('Amount').fill(amount)
  if (category) await dialog.getByLabel('Category').selectOption({ label: category })
  await dialog.getByRole('button', { name: `Add ${kind}` }).click()
  await expect(page.locator('main').getByText(title, { exact: true })).toBeVisible()
}

// The everyday flow for a password-only account: categories, expenses, filters, edit, income, budgets, dashboard.
test('everyday use', async ({ page }) => {
  const noErrors = watchErrors(page)
  page.on('dialog', (d) => d.accept())
  await signIn(page, 'alice')
  await expect(page.getByText('Nothing spent this month.')).toBeVisible()

  await page.goto('/expenses')
  await expect(page.getByText('Expenses need a category')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Add expense' })).toBeDisabled()

  await page.goto('/categories')
  for (const name of ['Food', 'Transport']) {
    await page.getByLabel('New category').fill(name)
    await page.getByRole('button', { name: 'Add' }).click()
    await expect(page.locator('main').getByText(name, { exact: true })).toBeVisible()
  }
  await page.getByLabel('New category').fill('food')
  await page.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByRole('alert')).toContainText('already exists')

  await page.goto('/expenses')
  await addEntry(page, 'expense', 'Pizza', '30', 'Food')
  await addEntry(page, 'expense', 'Bus', '20', 'Transport')
  await expect(page.locator('h1')).toContainText('$50.00')

  await page.getByRole('button', { name: 'Transport', exact: true }).click()
  await expect(page.locator('main').getByText('Pizza', { exact: true })).toBeHidden()
  await expect(page).toHaveURL(/category=\d+/)
  await page.reload()
  await expect(page.locator('main').getByText('Bus', { exact: true })).toBeVisible()
  await expect(page.locator('main').getByText('Pizza', { exact: true })).toBeHidden()
  await page.getByRole('button', { name: 'Clear' }).click()

  await page.getByRole('button', { name: 'Edit Pizza' }).click()
  await expect(page.getByRole('dialog').getByLabel('Title')).toHaveValue('Pizza')
  await page.getByRole('dialog').getByLabel('Title').fill('Burger')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.locator('main').getByText('Burger', { exact: true })).toBeVisible()

  await page.goto('/income')
  await addEntry(page, 'income', 'Salary', '200')

  await page.goto('/budgets')
  await page.getByLabel('Monthly limit for Food').fill('25')
  await page.locator('section').filter({ hasText: 'Food' }).first().getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Over budget')).toBeVisible()

  await page.goto('/')
  await expect(page.getByText('Recent transactions')).toBeVisible()
  await expect.poll(() => mainText(page)).toContain('$150')                  // left = 200 - 50
  await expect(page.locator('canvas')).toHaveCount(2)

  await page.goto('/categories')
  await page.getByRole('button', { name: 'Delete Food' }).click()
  await expect(page.getByRole('alert')).toContainText('still has expenses')

  await page.goto('/expenses')
  await page.getByRole('button', { name: 'Delete Bus' }).click()
  await expect(page.getByText('Deleted "Bus"')).toBeVisible()

  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.locator('.bottom-nav')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  noErrors()
})

// On a phone the one-line forms used to squeeze their text box to a sliver (the new-category box was 30px wide)
test('text boxes stay usable on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 })
  await signIn(page, 'alice')
  await page.goto('/categories')
  const box = await page.getByLabel('New category').boundingBox()
  expect(box!.width).toBeGreaterThan(250)
})
