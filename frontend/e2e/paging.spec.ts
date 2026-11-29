import fs from 'node:fs'
import { expect, test } from '@playwright/test'
import { mainText, signIn, watchErrors } from './helpers'

// carol has 120 expenses (seeded by e2e/server.py): Load more, totals over all matches, one trend request, CSV export.
test('long lists, dashboard requests and CSV export', async ({ page }) => {
  const noErrors = watchErrors(page)
  const calls: string[] = []
  page.on('request', (r) => { if (r.url().includes('/api/')) calls.push(r.url()) })
  await signIn(page, 'carol')
  await expect(page.getByText('Recent transactions')).toBeVisible()
  await page.goto('/?month=2026-10')
  await expect(page.locator('canvas')).toHaveCount(2)
  expect(calls.filter((u) => u.includes('/reports/trend')).length).toBeGreaterThan(0)
  expect(calls.filter((u) => /reports\/monthly\?month=2026-0[5-9]/.test(u))).toEqual([])  // no per-month reports any more

  await page.goto('/expenses')
  await expect(page.locator('.tx')).toHaveCount(50)
  await expect.poll(() => mainText(page)).toContain('120 entries')
  // the exact total (the visible number counts up, its accessible label is final straight away)
  const total = () => page.locator('h1 [aria-label]').getAttribute('aria-label')
  const header = await total()
  await page.getByRole('button', { name: /Load more \(70 older\)/ }).click()
  await expect(page.locator('.tx')).toHaveCount(100)
  await page.getByRole('button', { name: /Load more/ }).click()
  await expect(page.locator('.tx')).toHaveCount(120)
  await expect(page.getByRole('button', { name: /Load more/ })).toHaveCount(0)
  expect(await total()).toBe(header)                                          // the total always covered everything

  await page.getByRole('button', { name: 'Rent', exact: true }).click()
  await expect(page.locator('.tx')).toHaveCount(6)
  const [download] = await Promise.all([page.waitForEvent('download'),
    page.getByRole('link', { name: 'Export expense as CSV' }).click()])
  const lines = fs.readFileSync((await download.path())!, 'utf8').replace(/^﻿/, '').trim().split(/\r?\n/)
  expect(lines[0]).toBe('date,title,category,amount,currency,iqd_per_usd')
  expect(lines.slice(1)).toHaveLength(6)
  expect(lines.slice(1).every((l) => l.includes(',Rent,450.00,USD,'))).toBe(true)
  noErrors()
})
