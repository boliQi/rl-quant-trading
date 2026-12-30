import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { common, custom, testMix, exportMix } from '../src/basketRisk'
import { type SessionData, validate } from '../src/sessionMoves'

function make(codes = ['A', 'B', 'C', 'D', 'E'], date = '2026-12-30', gaps = 0): SessionData {
  const days = Array.from({ length: 127 }, (_, i) =>
    new Date(Date.parse(date) - (126 - i) * 86400000).toISOString().slice(0, 10),
  )
  const daily = (a: number) =>
    Array.from({ length: 126 }, (_, i) => {
      const x = i % 2 ? a : -a
      return { total: x, session: x, gap: 0, adjusted: false, verified: true }
    })
  const items: SessionData['items'] = codes.map((symbol, i) => ({
    symbol,
    name: i ? '测试' + symbol : '证券名称很长的样例股份有限公司',
    values: daily(i === 0 ? 0.08 : 0.02),
    source: '本机',
  }))
  items[0].values.fill({ reason: 'idle' }, 0, gaps)
  const equal = Array(5).fill(0.2)
  const auto = gaps > 21 ? equal : [0.1, 0.225, 0.225, 0.225, 0.225]
  const negative = 63 - Math.ceil(gaps / 2)
  const sd = [0.08, 0.02, 0.02, 0.02, 0.02]
  return {
    id: 13,
    market: 'us',
    asOf: date,
    days,
    index: { name: '基准', values: daily(0.01) },
    items,
    basket: {
      pairs: 126 - gaps,
      declines: Array(5).fill(negative),
      reason: gaps > 21 ? 'coverage' : undefined,
      volatility: sd.map((x) => x * Math.sqrt((126 - gaps) / (125 - gaps))),
      downside: sd.map((x) => x * Math.sqrt(negative / (126 - gaps))),
      methods: { equal, downside: auto, volatility: auto },
      criteria: { length: 126, minimum: 105, negative: 20, floor: 0.1, limit: 0.3 },
    },
  }
}

test('weighted losses and attribution share the exact same dates', () => {
  const d = make()
  validate(
    d,
    'us',
    13,
    d.items.map((v) => v.symbol),
  )
  const v = common(d)!
  const mix = v.stats.methods.downside
  const t = testMix(v.rows, mix)
  const x = t.stats!
  expect(x.mine.worstCount).toEqual(7)
  expect(x.mine.tail).toBeCloseTo(-0.026, 10)
  expect(x.equal.tail).toBeCloseTo(-0.032, 10)
  expect(x.stress.reduce((a, b) => a + b, 0)).toBeCloseTo(x.mine.tail, 12)
  expect(x.stress[0]).toBeCloseTo(-0.008, 12)
  expect(x.worst[0].day).toBe(d.days[1])
  const f = exportMix(d, mix, 'downside', t.history)
  expect(f.rows).toHaveLength(126)
  expect(f.rows.every((row) => row.length === f.columns.length)).toBe(true)
  for (const w of [
    [0, 0, 0, 0, 0],
    ['', 1, 1, 1, 1],
    [-1, 4, 4, 4, 4],
    [NaN, 1, 1, 1, 1],
    [3, 1],
    [101, 1, 1, 1, 1],
  ])
    expect(custom(w)).toBeNull()
  expect(custom([2, 0, 0, 3, 0])).toEqual([0.4, 0, 0, 0.6, 0])
})

test('short histories and mismatched day counts fail closed', () => {
  const first = make(undefined, undefined, 21)
  const testable = common(first)!
  const t = testMix(testable.rows, [0, 0.25, 0.25, 0.25, 0.25])
  expect(t.stats?.mine.count).toBe(105)
  expect(t.history[0].value).toBeNull()
  expect(t.history[0].parts.every((x) => x === null)).toBe(true)
  const missing = common(make(undefined, undefined, 22))!
  expect(testMix(missing.rows, [0.2, 0.2, 0.2, 0.2, 0.2]).stats).toBeNull()
  first.basket!.declines[4]++
  expect(common(first)).toBeNull()
  const bad = make()
  bad.basket!.methods.equal[3] = 0.3
  expect(common(bad)).toBeNull()
})

async function open(page: Page, gaps = 2) {
  let count = 0
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/api/session_moves?*', async (route) => {
    const d: SessionData = await (await route.fetch()).json()
    const sample = make(
      d.items.map((i) => i.symbol),
      d.asOf,
      gaps,
    )
    count++
    await route.fulfill({ json: { ...sample, id: d.id, market: d.market } })
  })
  await page.goto('/')
  await page.locator('.market-card').last().click()
  await page.locator('.board-links .move-trigger').click()
  const dialog = page.locator('.move-dialog')
  const press = (name: string) => dialog.getByRole('button', { name, exact: true })
  await press('五股试算').click()
  const lens = dialog.locator('.basket')
  await expect(lens).toBeVisible()
  return {
    lens,
    press,
    check: () => {
      expect(count).toBe(1)
      expect(errors).toEqual([])
    },
  }
}
test('presets, custom fractions, missing values and same-day details use the original request', async ({
  page,
}) => {
  const { lens, press, check } = await open(page)
  const cards = lens.locator('.cards')
  await expect(cards).toContainText('-3.20%')
  await press('按下行风险').click()
  await expect(cards).toContainText('-2.60%')
  await expect(lens.locator('button.strip')).toHaveCount(7)
  const last = lens.locator('button.strip').last()
  await last.click()
  await expect(last).toHaveAttribute('aria-pressed', 'true')
  await expect(lens.locator('.details')).toContainText(await last.locator('span').first().innerText())
  await press('自己分配').click()
  const controls = lens.getByRole('spinbutton')
  await expect(controls).toHaveCount(5)
  await controls.first().fill('0')
  await expect(cards).toContainText('-2.00%')
  await controls.nth(2).fill('')
  await expect(lens.getByRole('alert')).toBeVisible()
  await expect(press('导出试算')).toBeDisabled()
  await controls.nth(2).fill('20')
  const file = page.waitForEvent('download')
  await press('导出试算').click()
  const download = await file
  const buf = await readFile(await download.path(), 'utf8')
  expect(buf).toContain('成交不足')
  expect(buf).not.toMatch(/NaN|Infinity|undefined/)
  expect(buf.split('\r\n')).toHaveLength(127)
  await press('重置').click()
  await expect(cards).toContainText('-3.20%')
  await lens.locator('.about summary').click()
  for (const width of [1280, 968, 955, 768, 440, 390, 371, 320]) {
    await page.setViewportSize({ width, height: 767 })
    await expect
      .poll(() =>
        page
          .locator('.move-dialog,.basket,.basket article,.basket .entry,.basket .strip,.basket .cards')
          .evaluateAll((xs) => Math.max(...xs.map((n) => n.scrollWidth - n.clientWidth))),
      )
      .toBeLessThanOrEqual(1)
  }
  check()
})
test('coverage threshold prevents risk estimates, gaps remain available for review', async ({ page }) => {
  const { lens, press, check } = await open(page, 22)
  await expect(lens).toContainText('104 / 126')
  await expect(press('按下行风险')).toBeDisabled()
  await expect(press('自己分配')).toBeDisabled()
  await expect(press('导出缺口')).toBeEnabled()
  await expect(lens.locator('.cards')).toHaveCount(0)
  await lens.locator('.gaps summary').click()
  await expect(lens.locator('.gaps p')).toHaveCount(22)
  check()
})

test('the risk tab opens the basket directly without changing the quote view', async ({ page }) => {
  const { lens, press } = await open(page)
  await press('关闭涨跌拆解').click()
  const tools = page.getByRole('group', { name: '候选视角' })
  await tools.getByRole('button', { name: '风险', exact: true }).click()
  await page.locator('.board-links').getByRole('button', { name: '五股试算' }).click()
  await expect(lens).toBeVisible()
  await expect(press('五股试算')).toHaveAttribute('aria-pressed', 'true')
  await press('关闭涨跌拆解').click()
  await tools.getByRole('button', { name: '行情', exact: true }).click()
  await page.locator('.board-links').getByRole('button', { name: '涨跌拆解' }).click()
  await expect(press('隔夜与日内')).toHaveAttribute('aria-pressed', 'true')
})
