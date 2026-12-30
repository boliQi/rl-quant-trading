import { defineConfig } from '@playwright/test'
import { mkdtempSync, realpathSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'

const baseURL = 'http://127.0.0.1:18769'
const python = process.env.STUDIO_PYTHON || 'python'
const diagnostics = process.env.STUDIO_TEST_DIAGNOSTICS === '1'

// Playwright can terminate the Python server before TemporaryDirectory exits on Windows.
// Give only this run's server an isolated temp folder owned by the parent process.
function serverEnvironment() {
  if (process.env.TEST_WORKER_INDEX !== undefined) return undefined
  const root = realpathSync(tmpdir())
  const folder = mkdtempSync(join(root, 'zhiheng-e2e-'))
  process.once('exit', () => {
    if (dirname(folder) === root) {
      rmSync(folder, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 })
    }
  })
  return { TMPDIR: folder, TMP: folder, TEMP: folder }
}

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 35_000,
  retries: 0,
  use: {
    baseURL,
    browserName: 'chromium',
    locale: 'zh-CN',
    viewport: { width: 1440, height: 900 },
    channel: process.env.STUDIO_BROWSER || (process.platform === 'win32' ? 'msedge' : undefined),
    screenshot: diagnostics ? 'only-on-failure' : 'off',
    trace: diagnostics ? 'retain-on-failure' : 'off',
  },
  webServer: {
    command: '"' + python + '" -B ../tests/studio/browser_server.py',
    env: serverEnvironment(),
    url: baseURL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
