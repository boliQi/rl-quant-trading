import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import type { Response as RiskData } from '../src/candidateRisk'
import type { Home } from '../src/types'

const endpoint = '**/api/candidate_risk?*'
const tab = (p: Page, name: string) => p.locator('.lens-tabs').getByRole('button', { name, exact: true })
const rows = (p: Page) => p.locator('.candidate-lens .lens-stock')
const name = (p: Page) => p.locator('.plan-preview .stock-name h2')
const graph = (p: Page) => p.locator('.candidate-distribution').getByRole('slider')
const riskLink = (p: Page) => p.getByRole('button', { name: '导出历史区间' })
const open = async (p: Page) => {
  await p.goto('/')
  await p.locator('.market-card').last().click()
  await p.locator('.plan-board .period button').first().click()
  await expect(tab(p, '行情')).toHaveAttribute('aria-pressed', 'true')
}
const errors: string[] = []
test.beforeEach(({ page }) => {
  errors.length = 0
  page.on('pageerror', (e) => errors.push(e.message))
})
test.afterEach(() => expect(errors).toEqual([]))

function sample(d: RiskData) {
  d.dates = [
    ['2023-03-03', '2023-03-06', '2023-03-10'],
    ['2023-03-10', '2023-03-13', '2023-03-17'],
    ['2023-03-17', '2023-03-20', '2023-03-24'],
  ]
  d.common = [0, 2]
  d.items.forEach((v, i) => {
    v.vol = (i + 1) / 10
    v.percentile = (i + 1) / (d.items.length + 1)
    v.reason = ''
    v.planned = 3
    v.series = [[-0.07, -0.072, -0.08], i === 1 ? null : [0.05, 0.048, 0.033], [0.011, 0.009, 0.01]]
  })
  return d
}

test('risk request uses the published plan, is lazy and does not reorder the plan', async ({ page }) => {
  const requests: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('/api/candidate_risk?')) requests.push(r.url())
  })
  await open(page)
  const picks = page.locator('.plan-board .candidate')
  const names = await picks.locator('.ticker b').allInnerTexts()
  const symbols = await picks.locator('.ticker small').allInnerTexts()
  expect(names.length).toBeGreaterThanOrEqual(2)
  await picks.nth(1).click()
  await expect(name(page)).toHaveText(names[1])
  expect(requests).toHaveLength(0)
  const res = page.waitForResponse((r) => r.url().includes('/api/candidate_risk?'))
  await tab(page, '风险').click()
  const data: RiskData = await (await res).json()
  expect(data.items.map((i) => i.symbol)).toEqual(symbols)
  expect(data.h).toBe(5)
  expect(data.years).toBe(5)
  await expect(rows(page)).toHaveCount(names.length)
  await expect(rows(page).nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.lens-note')).toContainText('往返 35 基点')
  await page.locator('.lens-explain summary').click()
  await expect(page.locator('.lens-explain')).toContainText(data.rated + ' 只')
  await expect(page.locator('.lens-explain')).toContainText(data.benchmark)
  await page.getByRole('button', { name: /按年化波动排序/ }).click()
  await tab(page, '行情').click()
  await expect(picks.locator('.ticker b')).toHaveText(names)
  await expect(name(page)).toHaveText(names[1])
  await tab(page, '风险').click()
  await expect(rows(page).locator('.ticker b')).toHaveText(names)
  expect(requests).toHaveLength(1)
  await page.getByLabel('风险回看年数').selectOption('3')
  await expect(rows(page)).toHaveCount(names.length)
  expect(requests[1]).toContain('years=3')
  await page.locator('.plan-board .period button').last().click()
  await expect(page.locator('.risk-period')).toContainText('63')
  await expect(page.locator('.candidate-lens .lens-stock').first()).toHaveAttribute('aria-pressed', 'true')
  expect(requests[2]).toContain('h=63')
  await page.locator('.market-card').first().click()
  await expect(page.locator('.lens-note')).toContainText('往返 50 基点')
  expect(requests[3]).toContain('m=cn')
  expect(requests).toHaveLength(4)
})

test('paired windows, stressed costs, chart keys, visible sort order and an auditable export', async ({
  page,
}) => {
  let calls = 0
  await page.route(endpoint, async (r) => {
    calls++
    const d: RiskData = await (await r.fetch()).json()
    await r.fulfill({ json: sample(d) })
  })
  await open(page)
  await tab(page, '风险').click()
  const r = rows(page)
  const plot = graph(page)
  await expect(r.first()).toContainText('-3.15%')
  await expect(r.first()).toContainText('0 / 2')
  await expect(page.locator('.lens-explain')).toContainText('样本少')
  await expect(plot).toHaveAttribute('aria-valuemax', '2')
  await expect(plot).toHaveAttribute('aria-valuenow', '2')
  await page.getByRole('button', { name: '定位最弱一期' }).click()
  await expect(plot).toHaveAttribute('aria-valuenow', '1')
  await expect(page.locator('.candidate-distribution .report')).toContainText('-7.20%')
  await page.getByLabel('加压费用').uncheck()
  await expect(r.first()).toContainText('1 / 2')
  await expect(plot).toHaveAttribute('aria-valuenow', '1')
  await expect(page.locator('.candidate-distribution .report')).toContainText('-7.00%')
  await page.getByLabel('同日对照').uncheck()
  await expect(r.first()).toContainText('2 / 3')
  await expect(r.nth(1)).toContainText('1 / 2')
  await expect(page.locator('.lens-explain')).toContainText('各股日期可不同')
  await expect(plot).toHaveAttribute('aria-valuemax', '3')
  await plot.press('End')
  await plot.press('ArrowLeft')
  await expect(plot).toHaveAttribute('aria-valuetext', /2023-03-13 至 2023-03-17/)
  const before = await r.locator('.ticker b').allInnerTexts()
  const sort = page.getByRole('button', { name: /按年化波动排序/ })
  await sort.click()
  await expect(r.locator('.ticker b')).toHaveText([...before].reverse())
  await expect(r.last()).toHaveAttribute('data-index', '0')
  await expect(r.last()).toHaveAttribute('aria-pressed', 'true')
  await r.first().press('ArrowDown')
  await expect(name(page)).toHaveText(before[before.length - 2])
  await sort.click()
  await expect(r.locator('.ticker b')).toHaveText(before)
  await expect(sort).toHaveAttribute('aria-label', /当前升序/)
  await page.getByRole('button', { name: '还原顺序' }).click()
  await r.first().click()
  await expect(r.first().locator('.vol i')).toBeVisible()
  const started = page.waitForEvent('download')
  await riskLink(page).click()
  const csv = await readFile(await (await started).path(), 'utf8')
  expect(csv.split('\r\n')).toHaveLength(before.length * 3)
  expect(csv).toContain('"各自日期","15","1"')
  expect(csv).toContain('"2023-03-13","2023-03-17","0.05"')
  expect(csv).not.toMatch(/持仓|模拟股数|预算|备注|shares|budget/i)
  expect(calls).toBe(1)
})

test('stale snapshots and invalid date intersections cannot show a prior chart', async ({ page }) => {
  let calls = 0
  await page.route(endpoint, async (r) => {
    const d = sample(await (await r.fetch()).json())
    if (++calls === 1) d.id++
    if (calls === 2) d.common.push(1)
    if (calls === 3) {
      d.items[1].reason = '最近的价格记录有分歧'
      d.items[1].series = [null, null, null]
      d.common = []
    }
    await r.fulfill({ json: d })
  })
  await open(page)
  await tab(page, '风险').click()
  const retry = page.getByRole('button', { name: '重试加载风险' })
  await expect(retry).toBeVisible()
  await expect(graph(page)).toHaveCount(0)
  await expect(riskLink(page)).toBeDisabled()
  await retry.click()
  await expect.poll(() => calls).toBe(2)
  await expect(retry).toBeVisible()
  await expect(rows(page)).toHaveCount(0)
  await retry.click()
  await expect(page.locator('.lens-note')).toContainText('最近的价格记录有分歧')
  await expect(page.locator('.lens-note')).toContainText('无共同区间')
  await expect(graph(page)).toHaveCount(0)
  await expect(riskLink(page)).toBeDisabled()
  await page.getByLabel('同日对照').uncheck()
  await expect(graph(page)).toHaveAttribute('aria-valuemax', '3')
  await expect(riskLink(page)).toBeEnabled()
  await rows(page).nth(1).click()
  await expect(graph(page)).toHaveCount(0)
  await expect(page.locator('.risk-message')).toContainText('最近的价格记录有分歧')
})

test('rapid changes and leaving risk discard outstanding responses', async ({ page }) => {
  let pending!: () => void
  const gate = new Promise<void>((r) => {
    pending = r
  })
  let notify!: () => void
  const first = new Promise<void>((r) => {
    notify = r
  })
  await page.route(endpoint, async (route) => {
    const d = sample(await (await route.fetch()).json())
    if (d.years === 5) {
      notify()
      await gate
      d.items[0].vol = 1.9
    }
    await route.fulfill({ json: d })
  })
  await open(page)
  await tab(page, '风险').click()
  await first
  await page.getByLabel('风险回看年数').selectOption('1')
  await expect(rows(page).first().locator('.vol')).toHaveText('10.0%')
  pending()
  await expect(page.getByLabel('风险回看年数')).toHaveValue('1')
  await tab(page, '资料').click()
  await expect(page.locator('.candidate-check')).toBeVisible()
  await expect(graph(page)).toHaveCount(0)
  await tab(page, '风险').click()
  await expect(rows(page).first().locator('.vol')).toHaveText('10.0%')
})

test('evidence follows the chosen stock, and both lenses work at phone and desktop widths', async ({
  page,
}) => {
  test.setTimeout(65_000)
  await page.route('**/api/home*', async (route) => {
    const d: Home = await (await route.fetch()).json()
    for (const item of d.markets.us.plans['5'].items) item.sizing.reason = '已有仓位缺少同日估值'
    await route.fulfill({ json: d })
  })
  await page.route(endpoint, async (route) =>
    route.fulfill({ json: sample(await (await route.fetch()).json()) }),
  )
  await open(page)
  const r = rows(page)
  await tab(page, '资料').click()
  await expect(r.first()).toBeVisible()
  const list = await r.locator('.ticker b').allInnerTexts()
  await r.nth(1).click()
  await expect(name(page)).toHaveText(list[1])
  await expect(page.locator('.candidate-check .item')).toHaveCount(3)
  const file = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出资料核查' }).click()
  const csv = await readFile(await (await file).path(), 'utf8')
  expect(csv).toContain('公告查询情况')
  expect(csv).toContain('新闻查询情况')
  expect(csv).toContain('策略限制')
  expect(csv.split('\r\n')[0]).not.toMatch(/持仓|模拟股数|预算|备注|shares|budget/i)
  expect(csv).not.toContain('已有仓位缺少同日估值')
  for (const [mode, field] of [
    ['资料', '资料核查'],
    ['风险', '净赚且跑赢'],
  ]) {
    await tab(page, mode).click()
    await page.getByRole('button', { name: '按' + field + '排序' }).click()
    for (const width of [320, 375, 390, 480, 630, 768, 902, 1024, 1366]) {
      await page.setViewportSize({ width, height: 840 })
      await expect
        .poll(
          () =>
            page.evaluate(() => {
              const nodes = document.querySelectorAll(
                '.lens-row, .lens-row > *, .lens-bar, .candidate-distribution > *, .risk-basis, .risk-period, .plan-preview',
              )
              return Math.max(...[...nodes].map((n) => n.scrollWidth - n.clientWidth))
            }),
          { message: mode + ' @ ' + width },
        )
        .toBeLessThanOrEqual(2)
      await expect(page.locator('.headings button.sorting svg')).toBeVisible()
      if (width === 390) {
        await r.first().click()
        await expect(page.locator('.plan-preview')).toBeInViewport()
        await page.getByRole('button', { name: '返回候选表' }).click()
        await expect(tab(page, mode)).toBeInViewport()
      }
    }
  }
})
