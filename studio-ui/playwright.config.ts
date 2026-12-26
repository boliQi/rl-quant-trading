import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:18769'
const python = process.env.STUDIO_PYTHON || 'python'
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
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: '"' + python + '" ../tests/studio/browser_server.py',
    url: baseURL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
