import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'

const btn = (p: Page, name: string) => p.getByRole('button', { name, exact: true })
async function open(p: Page) {
  await p.goto('/')
  await p.locator('.market-card').last().click()
  await p.locator('.period button').last().click()
  await p.locator('.nav-link').filter({ hasText: '历史验证' }).click()
  await btn(p, '排序对照').click()
  await btn(p, '时段检验').click()
}
function report() {
  const one = (mean: number | null) => ({
    mean,
    n: mean == null ? 0 : 120,
    interval: mean == null ? null : [mean - 0.05, mean + 0.05],
  })
  const spread = { ic: one(0.01), spread: one(0.006) }
  const moves = { gap: spread, session: spread, remaining: spread, holding: spread }
  const match = {
    ...spread,
    ic: one(0.015),
    spread: one(0.008),
    icVsRolling: one(0.005),
    icVsBlend: one(0.005),
    icVsDuplicate: one(0.005),
    spreadVsRolling: one(0.002),
    spreadVsDuplicate: one(null),
    spreadVsBlend: one(0.002),
  }
  const methods = {
    rolling: moves,
    blend: moves,
    duplicate: moves,
    split: { gap: match, session: match, remaining: match, holding: match },
  }
  const pool = { methods, eligible: 8000, sessions: 140, seen: 7500 }
  const val = { regular: 0.1, stress: 0.08, zero: 0.06, drawdown: -0.24, entered: 65, held: 2, credited: 0 }
  const pairs = { med: 0.006, wins: 38, losses: 25, n: 63 }
  function scores(x: number) {
    const book = { rolling: val, duplicate: val, blend: val, split: { ...val, stress: x } }
    return {
      methods: book,
      checks: { stress: true, zero: false, risk: true },
      changes: {
        stress: {
          rolling: pairs,
          duplicate: { ...pairs, med: -0.01 },
          blend: pairs,
          index: pairs,
          fund: null,
        },
      },
    }
  }
  const base = { five: scores(0.09), ten: scores(0.093), ceiling: scores(0.085) }
  const lag5 = { ...base, ceiling: scores(0.111) }
  const series = [0.1, 0.08, 0.06, -0.25, 2, 45, 0]
  const paths = { rolling: series, duplicate: series, blend: series, split: series }
  const all = { five: paths, ten: paths, ceiling: paths }
  function window(h: number, wide = false) {
    return {
      pool,
      start: wide ? '2025-01-02' : '2016-01-04',
      end: '2026-12-24',
      arms: wide ? { base } : { base, lag5 },
      checks: { gain: true, bounds: null, base: false },
      offsets: Array.from({ length: h }, (_, i) => ({
        start: String(i),
        entry: '2016-01-05',
        end: '2026-10-20',
        cycles: 42,
        signals: 41,
        arms: { base: all, lag5: all },
        fund: null,
        index: 0.11,
      })),
    }
  }
  const sc = (wide = false) => ({
    asOf: '2026-12-24',
    retained: false,
    tests: { '5': window(5, wide), '63': window(63, wide) },
  })
  return {
    market: 'us',
    asOf: '2026-12-24',
    cost: 15,
    extra: 20,
    fund: 'SPY',
    index: '标普 500',
    scopes: { full: sc(), '2016': sc(), wide: sc(true) },
    passed: { '5': false, '63': false },
    stale: true,
    note: '',
  }
}
test('session study is optional and never starts a calculation by itself', async ({ page }) => {
  const writes: string[] = []
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().includes('maintain')) writes.push(r.url())
  })
  await open(page)
  const card = page.locator('.sessions')
  await expect(card).toContainText('还没有时段检验')
  await expect(btn(page, '开始本机检验')).toBeEnabled()
  expect(writes).toEqual([])
})
test('paired session returns keep market, interval, cash and export aligned', async ({ page }) => {
  const failures: string[] = [],
    calls: string[] = []
  page.on('pageerror', (e) => failures.push(e.message))
  await page.route('**/api/sorting_sessions?*', (r) => {
    calls.push(r.request().url())
    return r.fulfill({ json: { report: report() } })
  })
  await open(page)
  const card = page.locator('.sessions')
  await expect(card.locator('.session-note')).toContainText('行情或方法已更新')
  await expect(btn(page, '2023 年起')).toBeDisabled()
  await expect(card.locator('.main-kpis')).toContainText('+0.60 pp')
  await expect(card.locator('.main-kpis')).toContainText('+9.00%')
  await expect(card.locator('.versus')).toContainText('无同日数据')
  await btn(page, '2016 年起').click()
  await expect(card.locator('.stamps')).toContainText('与全期重合')
  await page.getByLabel('参考排序').selectOption('duplicate')
  await expect(card.locator('.main-kpis')).toContainText('-1.00 pp')
  await btn(page, '首尾差').click()
  await expect(card.locator('.holding .confidence')).toContainText('有效日期不足')
  await page.getByLabel('组合构成').selectOption('ceiling')
  await expect(card.locator('.main-kpis')).toContainText('+8.50%')
  await page.getByLabel('并购情形').selectOption('lag5')
  await expect(card.locator('.main-kpis')).toContainText('+11.10%')
  await expect(card.locator('.path-footer')).toContainText('滞留折零')
  await page.getByRole('button', { name: /查看 63 个起点/ }).click()
  await expect(card.locator('.offsets tbody tr')).toHaveCount(63)
  let file = page.waitForEvent('download')
  await btn(page, '导出起点').click()
  const text = await readFile(await (await file).path(), 'utf8')
  expect(text.split('\r\n')).toHaveLength(253)
  expect(text).toContain('并购延后 5 日')
  expect(text).toContain('前五限上沿')
  file = page.waitForEvent('download')
  await btn(page, '导出分段').click()
  const ranks = await readFile(await (await file).path(), 'utf8')
  expect(ranks.split('\r\n')).toHaveLength(57)
  expect(ranks).toContain('拆分减重复总涨跌')
  await btn(page, '当前池').click()
  await expect(page.getByLabel('并购情形')).toHaveCount(0)
  await expect(card.locator('.offsets')).toHaveCount(0)
  await expect(card.locator('.stamps')).toContainText('含存续偏差')
  await expect(card.locator('.main-kpis')).toContainText('+8.50%')
  await page.locator('.period button').first().click()
  await page.getByRole('button', { name: /查看 5 个起点/ }).click()
  await expect(card.locator('.offsets tbody tr')).toHaveCount(5)
  await card.locator('summary').click()
  for (const width of [320, 390, 540, 730, 820, 1024, 1280, 1920]) {
    await page.setViewportSize({ width, height: 820 })
    await expect.poll(() => card.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThan(2)
  }
  await btn(page, '历史全期').click()
  await expect(page.getByLabel('并购情形')).toHaveValue('base')
  expect(calls).toHaveLength(1)
  expect(failures).toEqual([])
})
