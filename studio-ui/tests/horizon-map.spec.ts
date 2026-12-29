import { test, expect, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { arrange, checkPool, sortDual, subsetFor, rankGroup, type RankingPick } from '../src/horizonMap'
import type { Stock } from '../src/types'

const board = (p: Page) => p.locator('.horizon-board')
const cells = (p: Page) => board(p).locator('button.zone-cell')
const amount = (s: string) => Number(s.replaceAll(',', '').trim()) || 0
const rows = (p: Page) => board(p).locator('tbody tr')
const issues: string[] = []
test.beforeEach(({ page }) => {
  issues.length = 0
  page.on('pageerror', (e) => issues.push(e.message))
})
test.afterEach(() => expect(issues).toEqual([]))

async function enter(p: Page) {
  await p.goto('/')
  await p.locator('.market-card').last().click()
  await p.locator('.board-links').getByRole('button', { name: '周期对照' }).click()
  await expect(board(p)).toBeVisible()
}

test('two full permutations and a constant universe are required before filtering', () => {
  const s = Array.from(
    { length: 13 },
    (_, i) =>
      ({
        symbol: 'x' + i,
        market: 'hk',
        date: '2026-12-29',
        short: 40 + i,
        long: 60 - i,
        periodRanks: [i + 1, 13 - i, 13 - i, i + 1],
        change: i === 5 ? null : i,
      }) as Stock,
  )
  const check = (xs: Stock[]) => checkPool(xs, 'hk', '2026-12-29', 13)
  expect(check(s)).toEqual({ size: 13, blend: true })
  expect(check(s.slice(1))).toBeNull()
  expect(checkPool(s, 'cn', '2026-12-29', 13)).toBeNull()
  expect(checkPool(s, 'hk', '2026-12-28', 13)).toBeNull()
  const { rows, cells } = arrange(s, 13, 'composite', new Set(['x12', 'x5']), new Set(['x5']))
  expect(cells.reduce((a, b) => a + b, 0)).toBe(13)
  expect(rows.filter((x) => subsetFor('both', x))).toHaveLength(0)
  for (const [pick, n] of [
    ['short', 3],
    ['long', 3],
    ['plans', 2],
    [20, 2],
  ] as [RankingPick, number][]) {
    expect(rows.filter((x) => subsetFor(pick, x))).toHaveLength(n)
  }
  const subset = arrange(s.slice(0, 2), 13, 'composite', new Set(), new Set())
  expect(subset.cells[20]).toBe(2)
  expect(
    sortDual(rows, 'gap', false)
      .slice(0, 2)
      .map((r) => r.short),
  ).toEqual([1, 13])
  for (const asc of [true, false]) expect(sortDual(rows, 'change', asc).at(-1)?.stock.symbol).toBe('x5')
  expect(rows.find((x) => x.planned === '两期')?.stock.symbol).toBe('x5')
  expect(Array.from({ length: 13 }, (_, i) => rankGroup(i + 1, 13))).toEqual([
    0, 0, 0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 4,
  ])
  s[0].periodRanks = [1, 13, 2, 1]
  expect(check(s)?.blend).toBe(false)
  s[0].periodRanks = [3, 13, 13, 1]
  expect(check(s)).toBeNull()
})

test('dashboard opens both plan lists, cells select exact names, period buttons, watch and CSV agree', async ({
  page: p,
}) => {
  await enter(p)
  const zone = board(p)
  await expect(cells(p)).toHaveCount(25)
  await expect(zone.locator('.picks .on')).toContainText('计划候选')
  expect(await rows(p).count()).toBeGreaterThan(0)
  expect(await rows(p).count()).toBeLessThanOrEqual(10)
  const first = rows(p).first()
  for (const [i, title] of ['短期 5 日', '长期 63 日'].entries()) {
    const c = first.locator('.rank-button').nth(i)
    const symbol = (await c.getAttribute('aria-label'))!.split(' ')[0]
    await c.click()
    await expect(p.locator('.drawer')).toContainText(symbol)
    await expect(p.locator('.drawer .tabs .on')).toHaveText('研究计划')
    await expect(p.locator('.drawer .period-line .on')).toHaveText(title)
    await p.getByRole('button', { name: '关闭个股详情' }).click()
  }
  const all = (await cells(p).allTextContents()).map(amount)
  await zone.getByRole('button', { name: '清除周期分组' }).first().click()
  const n = all.reduce((x, y) => x + y, 0)
  expect(n).toBeGreaterThan(5)
  await zone.locator('th.v-short button').click()
  expect(amount(await first.locator('.v-short b').innerText())).toBe(1)
  await zone.locator('th.v-short button').click()
  expect(amount(await first.locator('.v-short b').innerText())).toBe(n)
  await zone.getByRole('button', { name: '本页自选' }).click()
  await expect(p.locator('dialog[open]')).toContainText('加入自选')
  await p.getByRole('button', { name: '关闭分组窗口' }).click()
  const max = all.indexOf(Math.max(...all))
  await cells(p).nth(max).focus()
  await p.keyboard.press('Enter')
  await expect(cells(p).nth(max)).toHaveAttribute('aria-pressed', 'true')
  await expect(rows(p)).toHaveCount(Math.min(all[max], 15))
  const ready = p.waitForEvent('download')
  await zone.getByRole('button', { name: '导出 CSV' }).click()
  const out = await ready
  const csv = await readFile(await out.path(), 'utf8')
  expect(out.suggestedFilename()).toContain('周期对照-us-')
  const records = csv.trim().split(/\r?\n/).slice(1)
  expect(records).toHaveLength(all[max])
  for (const row of records) {
    const fields = row.slice(1, -1).split('","')
    expect(fields[2]).toBe('综合排名')
    expect(amount(fields[4])).toBe(n)
    const s = amount(fields[8]),
      l = amount(fields[9])
    expect(rankGroup(s, n) + rankGroup(l, n) * 5).toBe(max)
    expect(amount(fields[10])).toBe(Math.abs(s - l))
  }
  await cells(p).nth(max).click()
  const q = p.getByRole('searchbox', { name: '筛选名称或代码' })
  await q.fill('ZZZ_no_stock_12345')
  await expect(zone).toContainText('当前条件下没有可比较的股票')
  await expect(zone.getByRole('button', { name: '导出 CSV' })).toBeDisabled()
  await zone.getByRole('button', { name: '查看已评分股票' }).click()
  await expect(zone.locator('.picks .on')).toContainText('全部')
  await expect(q).toHaveValue('')
  await expect(cells(p)).toHaveCount(25)
})

test('stale market and duplicate median ranks cannot feed a comparison', async ({ page: p }) => {
  await p.route('**/api/stocks?*', async (route) => {
    const response = await route.fetch()
    const book = await response.json()
    if (book.market === 'us') book.id += 1
    if (book.market === 'cn') {
      for (const item of book.items) if (item.periodRanks) item.periodRanks[0] = 1
    }
    if (book.market === 'hk') {
      for (const item of book.items) if (item.periodRanks) item.periodRanks = item.periodRanks.slice(0, 2)
    }
    await route.fulfill({ response, json: book })
  })
  await enter(p)
  await expect(board(p)).toContainText('双周期名次尚未齐备')
  await expect(rows(p)).toHaveCount(0)
  const toggles = p.locator('.section-switch button')
  await toggles.nth(0).click()
  await expect(board(p)).toContainText('双周期名次尚未齐备')
  await toggles.nth(1).click()
  await expect(cells(p)).toHaveCount(25)
  await expect(board(p).getByRole('button', { name: '量价融合' })).toBeDisabled()
})

test('rank map keeps both periods usable with filters open or collapsed and in dark mode', async ({
  page: p,
}) => {
  await enter(p)
  const zone = board(p)
  await expect(cells(p)).toHaveCount(25)
  await p.locator('.theme-btn').click()
  for (const width of [1920, 1366, 1080, 824, 430, 390, 320]) {
    await p.setViewportSize({ width, height: 820 })
    const toggle = zone.locator('.zone-switch')
    if ((await toggle.isVisible()) && (await toggle.getAttribute('aria-expanded')) === 'false')
      await toggle.click()
    await expect(cells(p).first()).toBeVisible()
    expect(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
    expect(
      await zone
        .locator('.zone-grid,.pair-scroll,.map-tools,.pair-status,.picks')
        .evaluateAll((nodes) =>
          nodes.filter((e) => e.scrollWidth > e.clientWidth + 2).map((e) => e.className),
        ),
    ).toEqual([])
  }
  await zone.locator('.zone-switch').click()
  await expect(cells(p).first()).toBeHidden()
  await expect(rows(p).first().locator('.v-long b')).toBeVisible()
  await p.getByRole('button', { name: '展开筛选' }).click()
  await expect(p.getByRole('searchbox', { name: '筛选名称或代码' })).toBeVisible()
  await p.getByRole('button', { name: '收起筛选' }).click()
  await expect(p.getByRole('searchbox', { name: '筛选名称或代码' })).toBeHidden()
})
