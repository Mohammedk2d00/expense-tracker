import { expect, test, type Page } from '@playwright/test'
import { mainText, signIn, watchErrors } from './helpers'

async function add(page: Page, kind: 'expense' | 'income', title: string, amount: string, currency: string, category?: string) {
  await page.goto(kind === 'income' ? '/income' : '/expenses')
  await page.getByRole('button', { name: `Add ${kind}` }).click()
  const d = page.getByRole('dialog')
  await d.getByLabel('Title').fill(title)
  await d.getByRole('radio', { name: currency }).click()
  await d.getByLabel('Amount').fill(amount)
  if (category) await d.getByLabel('Category').selectOption({ label: category })
  await d.getByRole('button', { name: `Add ${kind}` }).click()
  await expect(page.locator('main').getByText(title, { exact: true })).toBeVisible()
}

// IQD salary, USD and IQD spending, savings, and a USD goal fed by dinars (the server's "live" rate is fixed at 1,500).
test('two currencies, savings and goals', async ({ page }) => {
  const noErrors = watchErrors(page)
  await signIn(page, 'bob')
  await page.goto('/settings')
  await expect(page.getByText('1 USD = 1,500 IQD')).toBeVisible()
  await page.getByRole('radiogroup', { name: 'Main currency' }).getByRole('radio', { name: 'IQD' }).click()
  await expect(page.getByText('Totals now in IQD')).toBeVisible()

  await page.goto('/categories')
  await page.getByLabel('New category').fill('Food')
  await page.getByRole('button', { name: 'Add' }).click()
  await page.getByRole('radio', { name: 'savings' }).click()
  await page.getByLabel('New category').fill('Car fund')
  await page.getByRole('button', { name: 'Add' }).click()
  await expect(page.locator('main').getByText('Car fund', { exact: true })).toBeVisible()

  await add(page, 'income', 'Salary', '1500000', 'IQD')
  await add(page, 'expense', 'Lunch', '50', 'USD', 'Food')
  await expect.poll(() => mainText(page)).toContain('≈ IQD 75,000')
  await add(page, 'expense', 'Car savings', '300000', 'IQD', 'Car fund')

  await page.goto('/')
  await expect(page.getByText('Recent transactions')).toBeVisible()
  for (const amount of ['IQD 1,500,000', 'IQD 75,000', 'IQD 300,000', 'IQD 1,125,000'])  // income, spent, put aside, left
    await expect.poll(() => mainText(page)).toContain(amount)

  await page.goto('/goals')
  await page.getByRole('button', { name: 'New goal' }).click()
  const g = page.getByRole('dialog')
  await g.getByLabel('Goal', { exact: true }).fill('New car')
  await g.getByRole('radio', { name: 'USD' }).click()
  await g.getByLabel('Target amount').fill('5000')
  await g.getByRole('button', { name: 'Create goal' }).click()
  await expect.poll(() => mainText(page)).toContain('of $5,000.00')
  await expect.poll(() => mainText(page)).toContain('$200')                 // 300,000 IQD at 1,500
  noErrors()
})
