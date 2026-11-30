import { expect, test } from '@playwright/test'
import { signIn, totp, watchErrors } from './helpers'

// The admin account: password + authenticator code, locked-down cookie, fresh code for account changes, sign-out.
test('admin sign-in, sudo mode and sign-out', async ({ page }) => {
  const noErrors = watchErrors(page)
  await signIn(page, 'owner', 'owner passphrase 123', totp() === '000000' ? '111111' : '000000', false)
  await expect(page.getByRole('alert')).toContainText('Wrong username, password or code')
  await expect(page.getByLabel(/Authenticator code/)).toHaveValue('')        // a code is single-use

  await page.getByLabel(/Authenticator code/).fill(totp())
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Overview')).toBeVisible()
  const cookie = (await page.context().cookies()).find((c) => c.name === '__Host-session')
  expect(cookie).toMatchObject({ path: '/', secure: true, httpOnly: true, sameSite: 'Strict' })
  expect(await page.evaluate(() => document.cookie)).not.toContain('session')

  await page.goto('/settings')
  await expect(page.getByText('Failed sign-in')).toBeVisible()               // the wrong code shows in the activity
  page.on('dialog', (d) => d.accept(d.message().includes('authenticator') ? totp(undefined, 1) : undefined))
  await page.getByLabel('New username').fill('sara')
  await page.getByLabel('Their password').fill('sara passphrase 99')
  await page.getByRole('button', { name: 'Add person' }).click()             // asks for a fresh code first
  const sara = page.locator('.person').filter({ has: page.getByText('sara', { exact: true }) })
  await expect(sara).toContainText('Member · password only')

  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  expect((await page.request.get('/api/expenses')).status()).toBe(401)
  noErrors()
})
