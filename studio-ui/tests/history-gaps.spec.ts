import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { gapKeys, gapLabels } from '../src/historyChecks'
import type { Stock } from '../src/types'

test('a daily coverage gap is independent of chart length and can be inspected or exported', async ({
  page,
}) => {
  await page.route('**/api/home*', async (route) => {
    const resp = await route.fetch()
    const data = await resp.json()
    Object.assign(data.markets.cn.coverage, {
      pendingCloses: 1,
      missingHistories: 5,
      historyGroups: { gapDaily: 1, gapQuote: 2, gapRange: 1, gapRecheck: 1 },
    })
    await route.fulfill({ response: resp, json: data })
  })
  await page.route('**/api/stocks?m=cn', async (route) => {
    const resp = await route.fetch()
    const data = await resp.json()
    data.items = data.items.slice(0, 6).map((row: Stock, i: number) => ({
      ...row,
      historyGap: [...gapKeys, 'gapQuote', null][i],
      historyDays: i === 5 ? 0 : 480,
      short: null,
      long: null,
      reason: '尚未载入历史',
    }))
    await route.fulfill({ response: resp, json: data })
  })
  await page.goto('/#/sources/cn')
  const panel = page.getByRole('region', { name: '当期日线缺口' })
  const total = panel.getByRole('button', { name: /当期日线待补/ })
  await expect(total).toContainText('5')
  await expect(panel.getByRole('button', { name: /报价不全/ })).toContainText('2')
  for (const width of [1440, 970, 390, 320]) {
    await page.setViewportSize({ width, height: 844 })
    await expect(panel).toBeVisible()
    expect(await panel.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(1)
    expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(width)
  }
  await panel.getByRole('button', { name: /价格冲突/ }).click()
  const select = page.getByLabel('有效日线长度')
  const rows = page.locator('.history-table tbody tr')
  await expect(select).toHaveValue('gapRange')
  await expect(rows).toHaveCount(1)
  await expect(rows.first().locator('.gap-note')).toHaveText('价格冲突')
  await expect(page.locator('.gap-help')).toContainText('历史图表')
  for (const key of gapKeys) {
    await select.selectOption(key)
    await expect(rows).toHaveCount(key === 'gapQuote' ? 2 : 1)
    await expect(rows.first().locator('.gap-note')).toHaveText(gapLabels[key])
  }
  await select.selectOption('empty')
  await expect(rows).toHaveCount(1)
  await expect(page.locator('.gap-note')).toHaveCount(0)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#/sources/cn')
  await total.click()
  await expect(select).toHaveValue('gaps')
  await expect(rows).toHaveCount(5)
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出 CSV', exact: true }).click()
  const file = await download
  const data = await readFile(await file.path(), 'utf8')
  expect(data).toContain('当期日线缺口')
  for (const key of gapKeys) expect(data).toContain(gapLabels[key])
  expect(data.trim().split(/\r?\n/)).toHaveLength(6)
})

test('complete or legacy coverage keeps the research screen compact', async ({ page }) => {
  await page.goto('/#/sources/cn')
  await expect(page.getByRole('heading', { name: '研究覆盖' })).toBeVisible()
  await expect(page.getByRole('region', { name: '当期日线缺口' })).toHaveCount(0)
})
