import { readFile } from 'node:fs/promises'
import { test, expect, type Page } from '@playwright/test'
import type { RankReport, Profile } from '../src/rankGroups'
const btn = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const errors: string[] = []
test.beforeEach(({ page }) => {
  errors.length = 0
  page.on('pageerror', (e) => errors.push(e.message))
})
test.afterEach(() => expect(errors).toEqual([]))

function profile(factor: number): Profile {
  return {
    groups: Array.from({ length: 10 }, (_, i) => ({
      group: i + 1,
      size: 303,
      observed: 303,
      adjusted: i === 9 ? 212 : 303,
      mean: (4 - i) * 0.001 * factor,
      median: 0.0001,
      positive: 0.413,
      residual: (4 - i) * 0.0005 * factor,
    })),
    spread: 0.009 * factor,
    relative: null,
    correlation: 0.103 * factor,
    neutralCorrelation: 0.012,
  }
}
function example(day: string, h: string, finished = true): RankReport {
  const first = { count: 3030, mean: -0.0003, combined: profile(1), price: profile(-1) }
  const gap = { ...first, combined: profile(-2) }
  const holding = { ...first, combined: profile(3) }
  return {
    day,
    market: 'cn',
    created: '2026-12-24T10:00:00+00:00',
    entry: '2026-12-25',
    expires: '2026-12-31',
    horizon: Number(h),
    method: 'blend',
    revision: 'sample',
    through: '2026-12-31',
    days: ['2026-12-31', day],
    size: 3030,
    issues: {},
    entryQuotes: 3012,
    exitQuotes: finished ? 2970 : null,
    values: day === '2026-12-31' ? {} : finished ? { session: first, gap, holding } : { session: first, gap },
  }
}
async function fixture(page: Page, finished = true) {
  const inputs: string[] = []
  await page.route('**/api/rank_groups?*', async (route) => {
    const q = new URL(route.request().url()).searchParams
    const { id } = await (await route.fetch()).json()
    inputs.push(q.get('day') ?? '')
    await route.fulfill({
      json: { id, report: example(q.get('day') || '2026-12-24', q.get('h')!, finished) },
    })
  })
  return inputs
}
async function navigate(page: Page) {
  await page.goto('/')
  await page.locator('.nav-link').filter({ hasText: '历史验证' }).click()
  await btn(page, '排序对照').click()
  await btn(page, '发布后跟踪').click()
  await btn(page, '全池分组').click()
}

test('empty full-pool observation never fabricates historical ranks', async ({ page }) => {
  await navigate(page)
  await expect(page.getByText('还没有盘前保存的全池排名')).toBeVisible()
  await btn(page, '计划分步').click()
  await expect(btn(page, '计划分步')).toHaveAttribute('aria-pressed', 'true')
  await expect(btn(page, '全池分组')).toHaveAttribute('aria-pressed', 'false')
})

test('first day and expiry are distinct and the opening link retains the date', async ({ page }) => {
  const inputs = await fixture(page, false)
  await page.goto('/')
  await btn(page, '开盘核对').click()
  await page.getByRole('dialog').getByRole('button', { name: '全池分组' }).click()
  await expect(page.getByText('已核对首日', { exact: true })).toBeVisible()
  expect(inputs).toHaveLength(1)
  expect(inputs[0]).toMatch(/^2026-12-\d{2}$/)
  await expect(btn(page, '持有至到期')).toBeDisabled()
  await expect(btn(page, '首日盘内')).toHaveAttribute('aria-pressed', 'true')
  await page.getByLabel('全池信号日').selectOption('2026-12-31')
  await expect(page.getByText('首日收盘核定后显示分组结果')).toBeVisible()
  await expect(btn(page, '导出各组')).toHaveCount(0)
  await page.locator('.period button[aria-pressed=false]').first().click()
  await expect(page.getByText('已核对首日', { exact: true })).toBeVisible()
  expect(inputs.at(-1)).toBe('')
})

test('compare ten original groups at every width, mark low coverage and export', async ({ page }) => {
  const inputs = await fixture(page)
  await navigate(page)
  const card = page.locator('.rank-groups')
  await expect(btn(page, '持有至到期')).toHaveAttribute('aria-pressed', 'true')
  await expect(card.locator('.pair')).toContainText('+2.70 个百分点')
  await btn(page, '开盘跳空').click()
  await expect(card.locator('.pair')).toContainText('-1.80 个百分点')
  await btn(page, '扣除行业平均').click()
  await expect(card.locator('.warn')).toContainText('90%')
  await card.locator('.bars button').nth(9).click()
  await expect(card.locator('aside')).toContainText('排名最后')
  await expect(card.locator('aside')).toContainText('212 只')
  const file = page.waitForEvent('download')
  await btn(page, '导出各组').click()
  const text = await readFile(await (await file).path(), 'utf8')
  expect(text.split('\r\n')).toHaveLength(61)
  expect(text).toContain('扣除行业后排名IC')
  for (const width of [320, 375, 390, 620, 810, 1024, 1440, 1920]) {
    await page.setViewportSize({ width, height: 820 })
    await expect.poll(() => card.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThan(2)
    if (width === 320 || width === 390) {
      await card.locator('summary').click()
      await expect(card.locator('summary')).toBeInViewport()
      await card.locator('summary').click()
      await card.locator('.bars button').nth(8).click()
      await expect(card.locator('aside h3')).toHaveText('第 9 组')
    }
  }
  expect(inputs).toHaveLength(1)
})
