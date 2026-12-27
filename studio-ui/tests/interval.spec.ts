import { test, expect } from '@playwright/test'
import { measure, barAt, selectDates } from '../src/interval'
import type { Bar } from '../src/types'

test('real observations only, precise endpoints, drawdown, recovery and missing benchmark', () => {
  const bars: Bar[] = [100, 125, 75, 128, 122].map((v, i) => [
    '2026-12-' + [10, 11, 14, 15, 16][i],
    v,
    v + 2,
    v - 2,
    v,
    100 + i,
    i === 4 ? null : 1000 + i * 10,
  ])
  expect(selectDates(bars, '2026-12-12', '2026-12-15')).toEqual({ from: 2, to: 3 })
  expect(selectDates(bars, '2026-12-12', '2026-12-13')).toBeUndefined()
  const a = measure(bars, 1, 4)!
  expect(a.gain).toBeCloseTo(0.22)
  expect(a.drawdown).toBeCloseTo(-0.4)
  expect(a.peak).toEqual(bars[1])
  expect(a.low).toEqual(bars[2])
  expect(a.high).toEqual(bars[3])
  expect(a.recovery).toBe(bars[3][0])
  expect(a.volume).toBe(410)
  expect(a.rising).toBe(2)
  expect(a.relative).toBeNull()
  expect(a.reference).toBeNull()
  expect(measure(bars, 2, 3, true)!.relative).toBeCloseTo(128 / 75 - 1030 / 1020)
  expect(measure(bars, 0, 4)!.gain).toBeNull()
  const b = { from: 1, to: 3, width: 120, height: 80, low: 73, high: 130 }
  expect([-1, 0, 39, 40, 119, 140].map((x) => barAt(x, b, 5))).toEqual([1, 1, 1, 2, 3, 3])
})

test('the selected interval works from both dates and a reverse drag', async ({ page }) => {
  await page.goto('/#/terminal/cn')
  const trigger = page.getByRole('button', { name: '区间统计', exact: true })
  await trigger.click()
  const view = page.getByRole('dialog', { name: '日线区间统计' })
  await view.getByRole('button', { name: '5 日', exact: true }).click()
  await expect(view).toContainText('5 根日线')
  await expect(view).toContainText('相对沪深 300')
  const wait = page.waitForEvent('download')
  await view.getByRole('button', { name: '导出区间日线' }).click()
  expect((await wait).suggestedFilename()).toMatch(/^区间统计-.*\.csv$/)
  await view.getByLabel('统计止日').fill('1900-01-01')
  await expect(view.getByRole('alert')).toContainText('没有日线')
  await expect(view.getByRole('button', { name: '导出区间日线' })).toBeDisabled()
  await view.getByRole('button', { name: '图上框选' }).click()
  const chart = page.locator('.range-catcher')
  const b = (await chart.boundingBox())!
  await page.mouse.move(b.x + b.width * 0.69, b.y + 20)
  await page.mouse.down()
  await page.mouse.move(b.x + b.width * 0.22, b.y + 60, { steps: 3 })
  await expect(chart.locator('.region')).toBeVisible()
  await page.mouse.up()
  await expect(view).toBeVisible()
  await expect(view.getByRole('alert')).toHaveCount(0)
  expect(
    (await view.getByLabel('统计起日').inputValue()) < (await view.getByLabel('统计止日').inputValue()),
  ).toBeTruthy()
  for (const width of [960, 375, 320]) {
    await page.setViewportSize({ width, height: 710 })
    expect(await view.evaluate((x) => x.scrollWidth - x.clientWidth)).toBeLessThan(2)
  }
  await page.keyboard.press('Escape')
  await expect(view).toHaveCount(0)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.keyboard.press('F2')
  await trigger.click()
  await expect(view).toContainText('变动点数')
  await expect(view).not.toContainText('累计成交量')
})
