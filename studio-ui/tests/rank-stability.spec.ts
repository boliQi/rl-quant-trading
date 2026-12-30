import { readFile } from 'node:fs/promises'
import { test, expect, type Page } from '@playwright/test'
import { rankTrial, type RankPeriod, type RankTrial } from '../src/rankStability'
import type { MarketData } from '../src/types'

function sample(method = 'blend'): RankPeriod {
  const rows = Array.from({ length: 24 }, (_, i) => {
    const rank = i + 1
    const alt = rank === 4 ? 6 : rank === 6 ? 4 : rank
    const alt2 = rank === 5 ? 7 : rank === 7 ? 5 : rank
    const blend = [rank, alt, rank, alt2, rank]
    const overall = method === 'blend' ? blend : Array(5).fill(rank)
    return {
      name: '测试企业' + rank,
      sector: '制造',
      symbol: String(600000 + i) + '.SH',
      blend,
      pooled: rank,
      overall,
      scores: overall.map((r) => 100 - r),
    }
  })
  return {
    method,
    priceWeight: 62,
    universe: 40,
    training: { rows: 700, sessions: 14, lastLabel: '2024-12-17', split: '2025-01-01' },
    seeds: [109, 110, 111, 112, 113],
    rows,
  }
}
test('ranking sensitivity counts a stock once and does not change unrelated rankings', () => {
  const cur = sample()
  const sorted = rankTrial(cur, 'overall', 5)
  expect([sorted.every.length, sorted.union.length, sorted.median, sorted.changed]).toEqual([3, 7, 0, 4])
  expect(sorted.rows[4]).toMatchObject({ best: 5, last: 7, span: 2, times: 4 })
  const other = sample('rolling')
  expect(rankTrial(other, 'overall', 10).changed).toBe(0)
  expect(rankTrial(other, 'blend', 10).changed).toBe(4)
  expect(rankTrial(other, 'blend', 100).n).toBe(24)
})
async function setup(page: Page, stale = false) {
  let s: MarketData
  await page.route('**/api/home*', async (route) => {
    const response = await route.fetch(),
      d = await response.json()
    s = d.markets.cn
    await route.fulfill({ response, json: d })
  })
  await page.route('**/api/rank_stability?m=cn', async (route) => {
    const report: RankTrial = {
      market: 'cn',
      snapshot: stale ? s.id - 1 : s.id,
      asOf: s.asOf,
      created: s.created,
      periods: { '5': sample(), '63': sample('rolling') },
    }
    await route.fulfill({ json: { report } })
  })
  await page.goto('/#/home/cn')
  await page.locator('.period button').first().click()
  await page.locator('.lens-tabs').getByRole('button', { name: '风险', exact: true }).click()
  await page.locator('.board-links').getByRole('button', { name: '排名稳定', exact: true }).click()
  return page.getByRole('region', { name: '当期排名稳定性' })
}
test('risk shortcut compares all reruns, allows drilldown and exports the current filter', async ({
  page,
}) => {
  const panel = await setup(page)
  const controls = panel.getByRole('group', { name: '排名稳定性口径' })
  const rows = panel.locator('.measure')
  await expect(rows).toHaveCount(7)
  await expect(controls.getByText('综合名次')).toHaveAttribute('aria-pressed', 'true')
  await rows.nth(4).click()
  const focus = panel.getByRole('complementary', { name: '个股复算详情' })
  await expect(focus).toContainText('测试企业5')
  await expect(focus.locator('tbody tr')).toHaveCount(5)
  await expect(focus.locator('.stat')).toContainText('2 位')
  await panel.getByLabel('稳定性入围范围').selectOption('tenth')
  await expect(rows).toHaveCount(3)
  await panel.getByRole('button', { name: '全部评分', exact: true }).click()
  await expect(rows).toHaveCount(10)
  await panel.getByRole('button', { name: '对照下一页' }).click()
  await expect(rows.first()).toContainText('测试企业11')
  await panel.getByLabel('稳定性排序').selectOption('span')
  await expect(rows.first()).toContainText('测试企业4')
  await panel.getByRole('searchbox').fill('600006.sh')
  await expect(rows).toHaveCount(1)
  await expect(focus).toContainText('测试企业7')
  const waiting = page.waitForEvent('download')
  await panel.getByRole('button', { name: '导出对照' }).click()
  const file = await waiting
  const lines = (await readFile(await file.path(), 'utf8')).trim().split('\r\n')
  expect(lines).toHaveLength(2)
  expect(lines[0]).toContain('原训练(109)综合名次')
  expect(lines[0]).toContain('复算4(113)融合名次')
  expect(lines[1]).toContain('测试企业7')
  await page.locator('.period button').last().click()
  await expect(panel).toContainText('树模型未参与评分')
  await expect(controls.getByText('融合名次')).toHaveAttribute('aria-pressed', 'true')
  await expect(rows).toHaveCount(7)
  await controls.getByText('综合名次').click()
  await expect(rows).toHaveCount(5)
  for (const width of [1440, 1080, 890, 680, 455, 390, 320]) {
    await page.setViewportSize({ width, height: 860 })
    expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(width)
    expect(
      await panel
        .locator('.matrix,.measure,.figures,aside')
        .evaluateAll((nodes) => nodes.filter((n) => n.scrollWidth > n.clientWidth + 1).length),
    ).toBe(0)
  }
})
test('a different snapshot cannot be presented as a fresh ranking trial', async ({ page }) => {
  const panel = await setup(page, true)
  await expect(panel).toContainText('换一次训练')
  await expect(panel.locator('.measure')).toHaveCount(0)
  await expect(panel.getByRole('button', { name: '本机复算两个周期' })).toBeEnabled()
})
