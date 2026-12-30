import { test, expect } from '@playwright/test'

test('archive controls are explicit, local to one market and navigable on compact screens', async ({
  page,
}) => {
  const posts: unknown[] = []
  await page.route('**/api/maintain', async (route) => {
    posts.push(route.request().postDataJSON())
    await route.fulfill({ status: 400, json: { error: '模拟任务未启动' } })
  })
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const desk = page.getByRole('region', { name: '历史库管理' })
  await page.goto('/#/sources/cn')
  await expect(desk.getByText('个股长历史', { exact: true })).toBeVisible()
  await button('配置历史公告').click()
  const window = desk.getByRole('combobox', { name: '历史公告时间范围' })
  await expect(window).toHaveValue('180')
  await window.selectOption('365')
  expect(posts).toEqual([])
  await button('开始更新').click()
  await expect(page.getByText('模拟任务未启动')).toBeVisible()
  expect(posts).toEqual([{ action: 'notices', market: 'cn', span: 365, version: expect.any(Number) }])
  await button('本机回测').click()
  await expect(window).toHaveCount(0)
  await button('配置跨年代回测').click()
  await expect(desk).toContainText('中途停止保留旧报告')
  await button('开始回测').click()
  await expect.poll(() => posts.length).toBe(2)
  expect(posts[1]).toEqual({ action: 'study', market: 'cn', span: 0, version: expect.any(Number) })
  for (const width of [1440, 1080, 901, 680, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    expect(await desk.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
  }
  await button('资料更新').click()
  await button('查看历史公告').click()
  await expect(page.getByRole('region', { name: '历史公告检索' })).toBeVisible()
})
test('local history can be extended without starting an online archive job', async ({ page }) => {
  const posts: unknown[] = []
  let completed: Record<string, unknown> | undefined
  await page.route('**/api/status', async (route) => {
    if (!completed) return route.continue()
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), job: completed } })
  })
  await page.route('**/api/library?m=cn', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    data.archive.available = true
    data.archive.provisional = false
    await route.fulfill({ response, json: data })
  })
  await page.route('**/api/maintain', async (route) => {
    const request = route.request().postDataJSON()
    posts.push(request)
    completed = {
      id: 2701,
      mode: 'library',
      action: request.action,
      market: request.market,
      running: false,
      done: [{ market: request.market, id: request.version }],
      archiveUpdate: { stocks: 125, indices: 2 },
      errors: {},
      progress: 100,
    }
    await route.fulfill({ json: completed })
  })
  await page.goto('/#/sources/cn')
  const panel = page.getByRole('region', { name: '历史库管理' })
  const button = (name: string) => panel.getByRole('button', { name, exact: true })
  await button('配置个股长历史').click()
  await expect(button('仅用本机')).toHaveAttribute('aria-pressed', 'true')
  await expect(panel).toContainText('不联网')
  await button('联网补查').click()
  await expect(button('开始更新')).toBeVisible()
  await button('仅用本机').click()
  for (const width of [1440, 960, 785, 550, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    for (const part of [panel, panel.locator('.form'), panel.locator('.archive-modes')])
      expect(await part.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
  }
  expect(posts).toEqual([])
  await button('开始接续').click()
  await expect.poll(() => posts.length).toBe(1)
  expect(posts[0]).toEqual({ action: 'archive_local', market: 'cn', span: 0, version: expect.any(Number) })
  await expect(panel).toContainText('125 只股票')
})

test('maintenance never replaces a report when a local archive is missing', async ({ page }) => {
  await page.goto('/#/sources/hk')
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await button('本机回测').click()
  await button('配置双周期组合').click()
  const done = page.waitForResponse((r) => r.url().endsWith('/api/maintain'))
  await button('开始回测').click()
  const response = await done
  expect(response.status()).toBe(200)
  expect(await response.json()).toMatchObject({ mode: 'library', market: 'hk', action: 'joint' })
  await expect(page.locator('.job-box')).toContainText(/历史档案|历史基准|长历史/, { timeout: 15000 })
  await expect(button('配置双周期组合')).toBeEnabled()
})

test('F4 opens the latest local files and can return to the frozen release', async ({ page }) => {
  await page.goto('/#/terminal/us')
  await page.locator('.instrument-head').waitFor()
  await page.keyboard.press('F4')
  const table = page.locator('.finance.card')
  const button = (name: string) => table.getByRole('button', { name, exact: true })
  const year = table.getByLabel('选择统计年份')
  const day = table.getByLabel('选择统计日')
  await expect(year).toHaveValue('2026')
  await button('上一统计期').click()
  await expect(day).toHaveValue('2026-12-23')
  await button('下一统计期').click()
  await expect(day).toHaveValue('2026-12-24')
  await year.selectOption('2025')
  await expect(day).toHaveValue('2025-12-31')
  await expect(button('上一统计期')).toBeDisabled()
  await button('切回快照').click()
  await expect(year).toHaveCount(0)
  await expect(day).toHaveValue('2026-12-24')
  await button('查看最新归档').click()
  await expect(year).toBeVisible()
})
