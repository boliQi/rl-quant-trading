import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import type { FundingTable } from '../src/candidateActivity'

const endpoint = '**/api/candidate_activity?*'
const tab = (p: Page, label: string) =>
  p.locator('.lens-tabs').getByRole('button', { name: label, exact: true })
const chart = (p: Page) => p.locator('.funding-plot').getByRole('slider')
const rows = (p: Page) => p.locator('.funding .lens-stock')
async function open(p: Page) {
  await p.goto('/')
  await p.locator('.market-card').last().click()
  await p.locator('.plan-board .period button').first().click()
  await expect(tab(p, '行情')).toHaveAttribute('aria-pressed', 'true')
}
function fill(x: FundingTable) {
  const start = new Date(x.asOf + 'T00:00:00Z').getTime()
  x.days = Array.from({ length: 78 }, (_, i) =>
    new Date(start - (i + 1) * 86400000).toISOString().slice(0, 10),
  )
  x.day = x.days[0]
  x.adjacent = x.days.slice(1).map((_, i) => i !== 4)
  x.breaks = 1
  x.source = 'FINRA'
  x.url = 'https://www.finra.org/'
  x.fetched = x.asOf + 'T00:01:05Z'
  x.items.forEach((q, i) => {
    q.series = x.days.map((_, n) => (!n && !i ? null : [30 + i + n / 10, 300 + i * 10 + n, 1000]))
    q.latest = q.series[0]?.[0] ?? null
    q.short = null
    q.long = null
    q.n = i ? 78 : 77
    q.percentile = i ? 0 : null
  })
  return x
}
const errors: string[] = []
test.beforeEach(({ page }) => {
  errors.length = 0
  page.on('pageerror', (e) => errors.push(e.message))
})
test.afterEach(() => expect(errors).toEqual([]))

test('activity requests are lazy, use the frozen order, keep absent values and do not extend to the future', async ({
  page,
}) => {
  let reads = 0
  await page.route(endpoint, async (route) => {
    reads++
    await route.fulfill({ json: fill(await (await route.fetch()).json()) })
  })
  await open(page)
  const means = await page.locator('.plan-board .candidate .ticker small').allInnerTexts()
  expect(reads).toBe(0)
  const answer = page.waitForResponse((r) => r.url().includes('/api/candidate_activity?'))
  await tab(page, '资金').click()
  const values: FundingTable = await (await answer).json()
  expect(values.items.map((v) => v.symbol)).toEqual(means)
  await expect(rows(page)).toHaveCount(means.length)
  await expect(rows(page).first()).toContainText('无记录')
  await expect(page.locator('.flow-now')).toContainText('本期无记录')
  await expect(chart(page)).toHaveAttribute('aria-valuenow', '60')
  await expect(page.locator('.funding-plot .pin')).toHaveCount(0)
  await chart(page).press('ArrowLeft')
  await expect(chart(page)).toHaveAttribute('aria-valuenow', '59')
  await expect(chart(page)).toHaveAttribute('aria-valuetext', values.days[1] + ' 30.10%')
  await rows(page).nth(1).click()
  await expect(chart(page)).toHaveAttribute('aria-valuetext', values.days[1] + ' 31.10%')
  await chart(page).press('Home')
  await expect(chart(page)).toHaveAttribute('aria-valuenow', '1')
  await page.getByRole('button', { name: '返回最新报告' }).click()
  await expect(chart(page)).toHaveAttribute('aria-valuenow', '60')
  await page.getByRole('button', { name: '按卖空占比排序' }).click()
  await expect(rows(page).first()).toContainText(means.at(-1)!)
  await expect(rows(page).last()).toContainText(means[0])
  await page.getByRole('button', { name: '还原顺序' }).click()
  await expect(rows(page).first()).toContainText(means[0])
  await tab(page, '风险').click()
  await expect(chart(page)).toHaveCount(0)
  await tab(page, '资金').click()
  await expect(rows(page).first()).toBeVisible()
  expect(reads).toBe(1)
})

test('a stale activity version, a different name or disordered report dates require a new load', async ({
  page,
}) => {
  let n = 0
  await page.route(endpoint, async (route) => {
    const data = fill(await (await route.fetch()).json())
    n++
    if (n === 1) data.id++
    if (n === 2) data.items[0].symbol = 'MISSING'
    if (n === 3) data.days[2] = data.days[1]
    if (n === 4) data.items[0].series.pop()
    await route.fulfill({ json: data })
  })
  await open(page)
  await tab(page, '资金').click()
  for (let i = 0; i < 4; i++) {
    const retry = page.getByRole('button', { name: '重试加载资金' })
    await expect(retry).toBeVisible()
    await expect(page.getByRole('button', { name: '导出候选资金' })).toBeDisabled()
    await expect(chart(page)).toHaveCount(0)
    await retry.click()
  }
  await expect(chart(page)).toBeVisible()
})

test('the export keeps missing observations and the original allocation order without local holdings', async ({
  page,
}) => {
  await page.route(endpoint, async (route) =>
    route.fulfill({ json: fill(await (await route.fetch()).json()) }),
  )
  await open(page)
  const securities = await page.locator('.plan-board .candidate .ticker small').allInnerTexts()
  await tab(page, '资金').click()
  await page.getByRole('button', { name: '按历史分位排序' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出候选资金' }).click()
  const csv = await readFile(await (await download).path(), 'utf-8')
  const lines = csv.trim().split(/\r?\n/)
  expect(lines).toHaveLength(securities.length * 78 + 1)
  expect(lines[0]).not.toMatch(/预算|仓位|成本价/)
  expect(lines[1]).toContain(securities[0])
  expect(lines[1]).toContain('无记录')
  expect(lines[2]).toContain('已匹配')
})

test('an absent filing is shown at the selected date even when older rows exist', async ({ page }) => {
  let source: FundingTable | undefined
  await page.route(endpoint, async (route) => {
    source = fill(await (await route.fetch()).json())
    await route.fulfill({ json: source })
  })
  let requested: URL | undefined
  await page.route('**/api/activity?*', async (route) => {
    const query = new URL(route.request().url())
    requested = query
    const x = source!
    const id = x.items[0].symbol
    const sheets = x.days.map((day) => ({
      day,
      url: x.url,
      venues: '',
      fetched: x.fetched,
      total: 4,
      complete: true,
    }))
    const items = sheets
      .slice(1)
      .map((v) => ({
        symbol: id,
        name: id,
        sector: '',
        day: v.day,
        reported: 1000,
        shortVolume: 300,
        volumeRatio: 30,
        exempt: 8,
      }))
    await route.fulfill({
      json: {
        id: x.id,
        market: x.market,
        source: x.source,
        url: x.url,
        day: x.day,
        archive: false,
        sheets,
        items,
        breaks: 1,
        breakAfter: [x.days[4]],
      },
    })
  })
  await open(page)
  await tab(page, '资金').click()
  await expect(chart(page)).toBeVisible()
  await page.locator('.funding-plot').getByText('逐期明细').focus()
  await page.keyboard.press('Enter')
  const area = page.locator('.finance.single')
  await expect(area).toContainText('未匹配到这只股票')
  expect(requested!.searchParams.get('archive')).toBe('0')
  expect(requested!.searchParams.get('symbol')).toBe(source!.items[0].symbol)
  expect(requested!.searchParams.get('day')).toBe(source!.day)
  await expect(area.locator('.series strong')).toHaveText('无记录')
  await expect(area).toContainText('折线在缺期或口径变化处断开')
  await expect(area.locator('tbody tr').first()).toContainText(source!.days[1])
  await page.getByRole('button', { name: '关闭个股详情' }).click()
  await expect(chart(page)).toHaveAttribute('aria-valuenow', '60')
})

test('the funding view stays within phone and desktop widths', async ({ page }) => {
  await page.route(endpoint, async (route) =>
    route.fulfill({ json: fill(await (await route.fetch()).json()) }),
  )
  await open(page)
  await tab(page, '资金').click()
  await expect(chart(page)).toBeVisible()
  for (const w of [320, 375, 415, 540, 680, 842, 990, 1280, 1440]) {
    await page.setViewportSize({ width: w, height: 864 })
    await expect
      .poll(() =>
        page.evaluate(() =>
          Math.max(
            document.documentElement.scrollWidth - window.innerWidth,
            ...Array.from(
              document.querySelectorAll(
                '.funding-plot,.flow-nav,.lens-row,.lens-bar,.plan-preview,.headings button,.chart-box,.readout',
              ),
            ).map((e) => e.scrollWidth - e.clientWidth),
          ),
        ),
      )
      .toBeLessThanOrEqual(3)
  }
})
