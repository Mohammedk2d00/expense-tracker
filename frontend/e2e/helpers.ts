import crypto from 'node:crypto'
import { expect, type Page } from '@playwright/test'

export const SECRET = process.env.E2E_TOTP_SECRET!

// RFC 6238 code, like the authenticator app
export function totp(secret = SECRET, offset = 0) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  const bits = [...secret.replace(/=+$/, '')].map((c) => alphabet.indexOf(c).toString(2).padStart(5, '0')).join('')
  const key = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)))
  const msg = Buffer.alloc(8)
  msg.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + offset))
  const h = crypto.createHmac('sha1', key).update(msg).digest()
  const o = h[h.length - 1] & 15
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0')
}

export async function signIn(page: Page, username: string, password = `${username} passphrase 123`, code = '', expectOk = true) {
  await page.addInitScript(() => sessionStorage.setItem('intro-seen', '1')) // skip the intro animation
  await page.goto('/')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(password)
  if (code) await page.getByLabel(/Authenticator code/).fill(code)
  await page.getByRole('button', { name: 'Sign in' }).click()
  // wait for the sign-in to finish before the test navigates (leaving early cancels the request)
  if (expectOk) await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeHidden()
}

// fail the test on any JavaScript error or Content-Security-Policy violation
export function watchErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => { if (/Content Security Policy|Refused to/i.test(m.text())) errors.push(m.text()) })
  return () => expect(errors).toEqual([])
}

export const mainText = async (page: Page) => (await page.locator('main').innerText()).replace(/ /g, ' ')
