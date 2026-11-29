import crypto from 'node:crypto'
import { defineConfig, devices } from '@playwright/test'

// one secret per run, shared with the test server (e2e/server.py) through the environment
const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
process.env.E2E_TOTP_SECRET ??= [...crypto.randomBytes(32)].map((b) => alphabet[b % 32]).join('')
const port = process.env.E2E_PORT ?? '8790'

export default defineConfig({
  testDir: 'e2e',
  workers: 1, // one shared test server; each spec uses its own account
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: { baseURL: `http://127.0.0.1:${port}`, ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 } },
  webServer: {
    // build the app for "/", then start the backend on a throwaway database
    command: `npm run build && ${process.env.PYTHON ?? '../.venv/bin/python'} e2e/server.py`,
    url: `http://127.0.0.1:${port}/api/auth/me`,
    env: { E2E_TOTP_SECRET: process.env.E2E_TOTP_SECRET, E2E_PORT: port },
    timeout: 120_000,
    reuseExistingServer: false,
  },
})
