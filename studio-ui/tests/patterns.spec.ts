import { test, expect } from '@playwright/test'
import type { Stock } from '../src/types'
import { applyPatterns, screens } from '../src/patterns'

test('trend rules accept intersections, unions and unknown data', () => {
  const rows = [{ patterns: ['hi63', 'hi20'] }, { patterns: ['hi20'] }, {}] as Stock[]
  expect(applyPatterns(rows, ['hi20', 'hi63'], true)).toHaveLength(2)
  expect(applyPatterns(rows, ['hi20', 'hi63'], false)).toHaveLength(1)
  expect(applyPatterns(rows, ['maUp'], true)).toHaveLength(0)
  expect(new Set(screens.flatMap((s) => s.items.map((x) => x[0]))).size).toBe(16)
})

test('technical filters keep active conditions visible and reload the saved relationship', async ({
  page,
}) => {
  await page.goto('/#/screener/cn')
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await button('技术选股').click()
  const controls = page.getByLabel('技术条件', { exact: true })
  await expect(controls).toContainText('已检查 24 只')
  await button('多头排列').click()
  await button('空头排列').click()
  await expect(page.getByText('没有符合条件的股票')).toBeVisible()
  await button('满足任一').click()
  await expect(button('满足任一')).toHaveAttribute('aria-pressed', 'true')
  await button('保存方案').click()
  await page.getByLabel('筛选方案名').fill('均线排列')
  await button('保存到A 股').click()
  const list = page.getByLabel('常用筛选方案')
  await expect(list).toHaveValue('均线排列')
  await page.reload()
  await list.selectOption('均线排列')
  for (const k of ['多头排列', '空头排列', '满足任一'])
    await expect(button(k)).toHaveAttribute('aria-pressed', 'true')
  page.once('dialog', (d) => d.accept())
  await page.getByLabel('移除筛选方案').click()
  await expect(list).not.toBeVisible()
  await button('技术选股').click()
  for (const w of [1440, 1130, 750, 390, 320]) {
    await page.setViewportSize({ width: w, height: 811 })
    expect(await page.locator('.content').evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
  }
  await button('总览').click()
  await expect(controls).toContainText('任一满足')
  await button('清除技术条件').click()
  await expect(controls).toHaveCount(0)
  await page.goto('/#/screener/us')
  await button('技术选股').click()
  await expect(controls).toContainText('提前收市')
  await expect(button('放量上涨')).toBeDisabled()
})
