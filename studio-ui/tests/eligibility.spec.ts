import { test, expect } from '@playwright/test'
import { gateMetric, reasonCounts } from '../src/eligibility'
import type { MarketData, Stock } from '../src/types'

const reason = '20 日成交额中位数不足'
const size = '低于市值门槛或市值缺失'
test('shortfalls are relative to the published floor and do not assign a value to missing data', () => {
  const sample = {
    market: 'hk',
    currency: 'HKD',
    constraints: { minTurnover: 15000000, minPrice: 1, minCap: 3000000000, researchCap: 1000000000 },
  } as MarketData
  const r = gateMetric(reason, sample)!
  expect(r.distance({ amount20: 12000000 } as Stock)).toBe('差 20.0%')
  expect(r.distance({ amount20: 14999999 } as Stock)).toContain('<0.1%')
  expect(gateMetric(size, sample)?.distance({ cap: null } as Stock)).toBe('无法核对')
  expect(gateMetric(size, sample)?.distance({ cap: 900000000 } as Stock)).toBe('差 10.0%')
  expect(gateMetric('低价证券风控', sample)?.distance({ price: 0.7 } as Stock)).toBe('差 30.0%')
  expect(gateMetric('无有效成交', sample)).toBeUndefined()
  expect(reasonCounts([{ reason: '' }, { reason }, { reason }, { reason: size }] as Stock[])).toEqual([
    [reason, 2],
    [size, 1],
  ])
})
test('unrated list exposes the first failed rule and sorts the nearest lower value first', async ({
  page,
}) => {
  await page.route('**/api/stocks?m=cn', async (route) => {
    const result = await route.fetch()
    const body = await result.json()
    const rows = [
      { amount20: 42000000 },
      { amount20: 59000000 },
      { amount20: 48000000 },
      { cap: null },
      { cap: 10000000 },
    ]
    body.items = rows.map((values, i) => ({
      ...body.items[i],
      short: null,
      long: null,
      reason: i < 3 ? reason : size,
      ...values,
    }))
    await route.fulfill({ response: result, json: body })
  })
  await page.goto('/#/screener/cn')
  await page.getByRole('button', { name: /未评分 [0-9]/ }).click()
  const area = page.getByRole('region', { name: '未评分分布' })
  await expect(area).toContainText('5 只未评分')
  await area.getByRole('button', { name: /成交额中位数不足/ }).click()
  const rows = page.locator('.history-table tbody tr')
  await expect(rows).toHaveCount(3)
  await expect(rows.first()).toContainText('差 1.7%')
  await expect(page.getByLabel('首个未评分原因')).toHaveValue(reason)
  await area.getByRole('button', { name: /市值缺失/ }).click()
  await expect(rows).toHaveCount(2)
  await expect(rows.last()).toContainText('无法核对')
  await area.getByRole('button', { name: '不限原因' }).click()
  await expect(rows).toHaveCount(5)
  await page.setViewportSize({ width: 320, height: 815 })
  expect(await area.evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBe(true)
})
