import { test, expect } from '@playwright/test'
import { frame, align, type OverlayReport } from '../src/overlay'

const days = [
  '2025-12-29',
  '2025-12-30',
  '2025-12-31',
  '2026-01-02',
  '2026-01-05',
  '2026-01-06',
  '2026-01-07',
]
function series(symbol: string, list: number[]) {
  return {
    symbol,
    name: symbol,
    points: list.map((v, i): [string, number] => [days[i], v]).filter((p) => p[1] > 0),
  }
}
const fixture: OverlayReport = {
  id: 1,
  market: 'cn',
  asOf: days[6],
  benchmark: series('b', [20, 22, 20, 21, 19, 22, 24]),
  stocks: [series('x', [100, 90, 110, 0, 99, 121, 110]), series('y', [0, 0, 25, 26, 22, 20, 0])],
}
test('aligned overlay clips both edges, skips holes and measures spread in percentage points', () => {
  const rows = frame(fixture)
  const window = align(rows, '全部')!
  expect(window.days).toEqual(days.slice(2, 6))
  expect(window.clipped).toBe(true)
  expect(window.matched).toBe(3)
  const [x, b, y] = window.lines
  expect(x.missing).toBe(1)
  expect(x.changes[1]).toBeNull()
  expect(x.spreads[1]).toBeNull()
  expect(x.losses[1]).toBeNull()
  expect(x.changes[2]).toBeCloseTo(-0.1)
  expect(b.changes[1]).toBeCloseTo(0.05)
  expect(x.spreads[2]).toBeCloseTo(-0.05)
  expect(x.worst).toBeCloseTo(-0.1)
  expect(y.worst).toBeCloseTo(20 / 26 - 1)
  expect(align(rows, '自定', days[1], days[3])).toBeNull()
  expect(align(rows, '自定', days[4], days[2])).toBeNull()
  expect(align(rows, '自定', days[3], days[5])!.days).toEqual(days.slice(4, 6))
})
test('preset periods use a base close and detect short samples or invalid duplicate dates', () => {
  const rows = frame({ ...fixture, stocks: fixture.stocks.slice(0, 1) })
  expect(align(rows, '5日')!.days).toEqual(days.slice(1))
  expect(align(rows, '5日')!.partial).toBe(false)
  expect(align(rows, '年初')!.days).toEqual(days.slice(2))
  expect(align(rows, '63日')!.partial).toBe(true)
  expect(align(frame({ ...fixture, benchmark: series('b', []) }), '全部')).toBeNull()
  const b = series('b', [2, 2])
  b.points.push([days[1], 4])
  expect(() => frame({ ...fixture, benchmark: b })).toThrow(/同一天/)
})
test('overlay a peer with the market, export, adjust dates and return to candles', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/#/terminal/cn')
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await button('叠加').click()
  const panel = page.locator('.overlay-pane')
  await expect(panel.locator('.value')).toHaveCount(2)
  await expect(panel.locator('canvas').first()).toBeVisible()
  await button('添加对比').click()
  const input = page.getByRole('searchbox', { name: '搜索对比股票' })
  await input.fill('6000')
  await expect(panel.locator('.choices button').first()).toBeVisible()
  await input.press('ArrowDown')
  await input.press('Enter')
  await expect(panel.locator('.value')).toHaveCount(3)
  await button('相对大盘').click()
  await expect(panel.locator('.overlay-bottom')).toContainText('百分点')
  await panel.getByRole('button', { name: '5日', exact: true }).click()
  await expect(panel.locator('.range')).toContainText('6 / 6')
  await button('自定').click()
  const start = page.getByLabel('叠加起始日')
  const end = page.getByLabel('叠加结束日')
  await start.fill(await end.inputValue())
  await expect(panel).toContainText('不足两个共同收盘日')
  await panel.getByRole('button', { name: '全部', exact: true }).click()
  await panel.getByRole('button', { name: '回撤', exact: true }).click()
  const done = page.waitForEvent('download')
  await button('导出叠加对比').click()
  expect((await done).suggestedFilename()).toContain('-叠加-')
  await panel.getByRole('button', { name: /移除对比/ }).click()
  await expect(panel.locator('.value')).toHaveCount(2)
  for (const width of [1440, 1150, 1024, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    expect(await panel.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
  }
  await button('日K').click()
  await expect(page.locator('.k-chart canvas').first()).toBeVisible()
  await expect(panel).toHaveCount(0)
  expect(errors).toEqual([])
})
