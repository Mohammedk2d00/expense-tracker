import { expect, test } from '@playwright/test'
import { mainText, signIn, watchErrors } from './helpers'

// Repeating items: set up rent once, it shows as due on the dashboard, one tap (with a changed amount) adds it.
test('repeating rent is added from the dashboard', async ({ page }) => {
  const noErrors = watchErrors(page)
  await signIn(page, 'dave')
  await page.goto('/categories')
  await page.getByLabel('New category').fill('Home')
  await page.getByRole('button', { name: 'Add' }).click()
  await expect(page.locator('.tag', { hasText: 'Home' })).toBeVisible()

  await page.goto('/repeating')
  await page.getByRole('button', { name: 'New' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Title').fill('Rent')
  await dialog.getByLabel('Usual amount').fill('500')
  await dialog.getByLabel('Category').selectOption({ label: 'Home' })
  await dialog.getByLabel('Day of the month').fill(String(new Date().getDate())) // due today
  await dialog.getByRole('button', { name: 'Start repeating' }).click()
  await expect(page.locator('main').getByText('day ' + new Date().getDate())).toBeVisible()

  await page.goto('/')
  await page.getByRole('button', { name: 'Add Rent' }).click()
  await dialog.getByLabel(/Amount/).fill('520')
  await dialog.getByRole('button', { name: 'Add expense' }).click()
  await expect(page.getByRole('heading', { name: 'Due soon' })).toBeHidden() // next one is a month away
  expect(await mainText(page)).toContain('−$520.00')
  noErrors()
})
