import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import { attribution, exportImpact } from '../src/marketImpact'
import { type SessionData, validate } from '../src/sessionMoves'

function tick(total: number) {
  return { gap: 0, session: total, total, verified: true, adjusted: false }
}
function fixture(symbols: string[] = ['AAA', 'BBB', 'CCC', 'DDD', 'EEE'], date = '2026-12-29'): SessionData {
  const days = Array.from({ length: 127 }, (_, i) =>
    new Date(Date.parse(date) - (126 - i) * 86400000).toISOString().slice(0, 10),
  )
  const index = {
    name: '测试指数',
    values: Array.from({ length: 126 }, (_, i) => tick(i % 2 ? 0.02 : -0.01)),
  }
  return {
    id: 1,
    market: 'us',
    days,
    asOf: date,
    index,
    items: symbols.map((symbol, i) => ({
      name: i === 0 ? '首选候选公司证券名称很长' : '样本' + symbol,
      symbol,
      source: '本机',
      values: index.values.map((z, j) => tick((1 + z.total) ** 2 * (j === 121 ? 1.03 : 1) - 1)),
      impact: { pairs: 126, beta: 2, stockVol: 0.025, residualVol: 0.015, explained: 0.64 },
    })),
  }
}
test('the market projection compounds the same dates and subtracts in simple units', () => {
  const s = fixture()
  const a = s.items[0]
  validate(
    s,
    'us',
    1,
    s.items.map((z) => z.symbol),
  )
  const x = attribution(s, a, 5)
  const index = 1.02 ** 3 * 0.99 ** 2
  expect(x.total?.market).toBeCloseTo(index - 1, 12)
  expect(x.total?.stock).toBeCloseTo(index ** 2 * 1.03 - 1, 12)
  expect(x.total?.estimate).toBeCloseTo(index ** 2 - 1, 12)
  expect(x.total?.gap).toBeCloseTo(index ** 2 * 0.03, 12)
  expect(x.reason).toBe('')
  const exportTable = exportImpact(s, [x], 5)
  expect(exportTable.rows).toHaveLength(5)
  expect(exportTable.rows[4].slice(14, 16)).toEqual(s.days.slice(-2))
  expect(exportTable.rows[4][21]).toEqual(x.total?.gap)
  a.impact = { pairs: 126, beta: -1, stockVol: 0.025, residualVol: 0.015, explained: 0.64 }
  expect(attribution(s, a, 5).total?.estimate).toBeCloseTo(1 / index - 1, 12)
})

test('unavailable days create gaps on both sides, 90 percent is checked for each interval', () => {
  const d = fixture(),
    a = d.items[0]
  d.index.values[125] = { reason: 'missing' }
  a.values[125] = { reason: 'idle' }
  a.values[124] = { reason: 'listing' }
  a.impact!.pairs = 124
  const s = attribution(d, a, 5)
  expect(s.matched).toBe(3)
  expect(s.history.at(-1)?.warning).toContain('个股成交不足、指数日线缺失')
  expect(s.history.every((z) => z.total === null)).toBeTruthy()
  const t = attribution(d, a, 20)
  expect(t.matched).toBe(18)
  expect(t.total?.estimate).toBeCloseTo((1.02 * 0.99) ** 18 - 1, 12)
  expect(t.history[17].total).toEqual(t.total)
  expect(t.history[18].total).toBeNull()
  expect(t.full).toBe(false)
  a.values[107] = { reason: 'pending' }
  a.impact!.pairs--
  expect(attribution(d, a, 20).total).toBeNull()
  expect(attribution(d, a, 63).total).not.toBeNull()
})

test('malformed estimates, stale pair counts, coverage and flat returns withhold attribution', () => {
  const d = fixture(),
    a = d.items[0]
  const good = { pairs: 126, beta: 1.0, stockVol: 0.025, residualVol: 0.015, explained: 0.64 }
  for (const invalid of [
    undefined,
    { ...good, beta: NaN },
    { ...good, pairs: 125 },
    { ...good, stockVol: 0 },
    { ...good, residualVol: -1 },
    { ...good, explained: 0.75 },
  ]) {
    a.impact = invalid
    const x = attribution(d, a, 5)
    expect(x.total).toBeNull()
    expect(x.fit).toBeNull()
    expect(x.reason).toContain('缺少')
  }
  a.impact = { pairs: 126, reason: 'flat' }
  expect(attribution(d, a, 63).reason).toContain('变化太小')
  a.impact = { ...good, beta: 1e6 }
  const over = attribution(d, a, 63)
  expect(over.reason).toContain('范围')
  expect(over.history.every((z) => !z.total)).toBeTruthy()
  a.values.fill({ reason: 'missing' }, 0, 22)
  a.impact = { pairs: 104, reason: 'coverage' }
  expect(attribution(d, a, 5).reason).toContain('105')
  a.values[21] = tick(0)
  a.impact = { ...good, pairs: 105 }
  expect(attribution(d, a, 5).total).not.toBeNull()
  expect(attribution(d, a, 126).total).toBeNull()
  d.days.shift()
  a.values.shift()
  d.index.values.shift()
  a.impact = { pairs: 105, reason: 'coverage' }
  expect(attribution(d, a, 5).reason).toContain('126')
})

const button = (page: Page, name: string) =>
  page.locator('.move-dialog').getByRole('button', { name, exact: true })
async function open(page: Page, single = false) {
  const errors: string[] = []
  let requests = 0
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/api/session_moves?*', async (r) => {
    const d: SessionData = await (await r.fetch()).json()
    requests++
    const input = fixture(
      d.items.map((v) => v.symbol),
      d.asOf,
    )
    if (input.items.length > 1) {
      input.items[0].values[125] = { reason: 'conflict' }
      input.items[0].impact!.pairs = 125
    }
    await r.fulfill({ json: { ...input, id: d.id, market: d.market } })
  })
  await page.goto('/')
  await page.locator('.market-card').last().click()
  if (single) {
    await page.locator('.plan-board .candidate').first().press('Enter')
    const drawer = page.locator('.drawer')
    await drawer.getByRole('button', { name: '行情走势', exact: true }).click()
    await drawer.locator('.move-trigger').click()
  } else await page.locator('.board-links .move-trigger').click()
  await button(page, '大盘影响').click()
  const lens = page.locator('.impact')
  await expect(lens).toBeVisible()
  return {
    lens,
    verify: () => {
      expect(requests).toBe(1)
      expect(errors).toEqual([])
    },
  }
}

test('candidate detail, comparison table and audit file retain selection and missing observations', async ({
  page,
}) => {
  const { lens, verify } = await open(page)
  const choices = lens.locator('.choice')
  const count = await choices.count()
  expect(count).toBeGreaterThan(1)
  await choices.first().click()
  await button(page, '5 日').click()
  await expect(lens.getByRole('status')).toContainText('不足九成')
  await expect(lens.locator('.sums strong')).toHaveText(['—', '—', '—'])
  await lens.locator('.daily summary').click()
  await expect(lens.locator('tbody tr')).toHaveCount(5)
  await expect(lens.locator('tbody tr').first()).toContainText('行情有分歧')
  await choices.nth(1).click()
  await expect(lens.locator('.chart canvas')).toBeVisible()
  await expect(lens.locator('.plot .note')).toContainText('64.00%')
  const x = attribution(fixture(), fixture().items[1], 5)
  await expect(lens.locator('.sums strong').last()).toHaveText('+' + (100 * x.total!.gap).toFixed(2))
  await button(page, '隔夜与日内').click()
  await expect(page.locator('.move-dialog .history h3')).toHaveText(/样本/)
  await button(page, '大盘影响').click()
  await expect(choices.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(button(page, '5 日')).toHaveAttribute('aria-pressed', 'true')
  const event = page.waitForEvent('download')
  await button(page, '导出对照').click()
  const download = await event
  const csv = await readFile(await download.path(), 'utf8')
  expect(csv.split('\r\n')).toHaveLength(5 * count + 1)
  expect(csv).toContain('个股行情有分歧')
  expect(csv).toContain('个股减估计(小数)')
  expect(download.suggestedFilename()).toContain('5日')
  await button(page, '126 日').click()
  await expect(lens.locator('.sums strong').first()).not.toHaveText('—')
  await lens.locator('.daily summary').click()
  for (const width of [1280, 922, 891, 768, 420, 390, 320]) {
    await page.setViewportSize({ width, height: 740 })
    await expect
      .poll(() =>
        page
          .locator('.move-dialog,.impact .plot,.impact .table,.impact .choice,.impact .estimates')
          .evaluateAll((nodes) => Math.max(...nodes.map((el) => el.scrollWidth - el.clientWidth))),
      )
      .toBeLessThan(2)
  }
  await choices.first().click()
  await expect(lens.locator('.plot .sums')).toBeInViewport()
  await button(page, '返回候选').click()
  await expect(choices.first()).toBeFocused()
  await expect(choices.first()).toBeInViewport()
  verify()
})
test('a single instrument has all four windows and no candidate switcher', async ({ page }) => {
  const { lens, verify } = await open(page, true)
  await expect(lens.locator('.choice')).toHaveCount(0)
  await lens.locator('.daily summary').click()
  for (const n of [5, 20, 63, 126]) {
    await button(page, n + ' 日').click()
    await expect(lens.locator('tbody tr')).toHaveCount(n)
    await expect(lens.locator('.chart canvas')).toBeVisible()
  }
  await page.keyboard.press('Escape')
  await expect(page.locator('.drawer')).toBeVisible()
  verify()
})
