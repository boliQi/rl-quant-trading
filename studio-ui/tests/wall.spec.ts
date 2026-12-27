import { expect, test } from '@playwright/test'
import { alignCandles, slot } from '../src/wall'
import type { Bar } from '../src/types'
import { num } from '../src/format'

test('wall lines never shift sessions after a missing trade', () => {
  const a: Bar[] = [
    ['a', 10, 11, 9, 10, 100, null],
    ['c', 10, 14, 9, 13, 200, null],
    ['d', 14, 15, 11, 12, 300, null],
  ]
  const list = { symbol: 'A', name: 'A', color: 'blue', bars: a }
  const out = alignCandles(list, [
    ['a', 200],
    ['b', 210],
    ['c', 220],
    ['d', 250],
  ])
  expect(out[1].bar).toBeNull()
  expect(out[1].line).toBe(10.5)
  expect(out[2].change).toBeNull()
  expect(out[3].change).toBeCloseTo(12 / 13 - 1)
  expect(out[3].market).toBeCloseTo(0.25)
  expect(out[3].rate).toBeCloseTo(0.2)
  expect(out[3].excess).toBeCloseTo(-0.05)
  expect(out[3].ma5).toBeNull()
  const missing = alignCandles(list, [
    ['b', 10],
    ['c', 13],
  ])
  expect(missing[1].line).toBeNull()
  expect(missing[1].rate).toBeNull()
  expect(slot(8, 172, 4)).toBe(0)
  expect(slot(33, 172, 4)).toBe(1)
  expect(slot(108, 172, 4)).toBe(3)
  expect(slot(7, 172, 4)).toBeUndefined()
  expect(num(-0.000001)).toBe('0.00')
  expect(num(0.000001, 2, true)).toBe('0.00')
})

test('F8 compares four daily charts, synchronizes hovers, locks and releases the date', async ({ page }) => {
  await page.goto('/#/terminal/cn')
  await expect(page.locator('.quote-workspace')).toBeVisible()
  await page.keyboard.press('F8')
  const box = page.locator('.candle-wall')
  await expect(box.locator('article')).toHaveCount(4)
  const slider = box.getByRole('slider', { name: '联动交易日' })
  await expect(slider).toHaveValue('63')
  await box
    .locator('.canvas')
    .first()
    .click({ position: { x: 60, y: 24 } })
  const date = await slider.getAttribute('aria-valuetext')
  await expect(box.locator('.guide.fixed')).toHaveCount(4)
  await box
    .locator('.canvas')
    .last()
    .hover({ position: { x: 120, y: 36 } })
  expect(new Set(await box.locator('time').allTextContents())).toEqual(new Set([date]))
  await box.getByLabel('下一个交易日').click()
  await expect(slider).not.toHaveAttribute('aria-valuetext', date!)
  await box.getByLabel('回到最近交易日').click()
  await expect(slider).toHaveValue('63')
  await page.locator('.windows').getByText('20 日', { exact: true }).click()
  await expect(slider).toHaveValue('20')
  await box.getByText('沪深 300', { exact: true }).click()
  await expect(box.getByText('沪深 300', { exact: true })).toHaveAttribute('aria-pressed', 'false')
  await page.keyboard.press('F8')
  await expect(box).not.toBeVisible()
  await page.getByRole('button', { name: '多股同屏' }).click()
  await page.setViewportSize({ width: 375, height: 810 })
  await expect(box.locator('canvas').first()).toBeVisible()
  expect(await page.locator('.content').evaluate((n) => n.scrollWidth - n.clientWidth)).toBeLessThanOrEqual(1)
  const symbol = await box.locator('article').first().getAttribute('data-symbol')
  await box.locator('.ticker').first().click()
  await expect(page.locator('.quote-workspace')).toContainText(symbol!)
})
