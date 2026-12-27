import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('announcement paths show the actual data cutoff, simultaneous disclosures and pending dates', async ({
  page,
}) => {
  await page.goto('/#/events/cn')
  await page.getByRole('button', { name: '公告检索', exact: true }).click()
  const list = page.getByRole('region', { name: '历史公告检索' })
  const first = list.getByRole('button', { name: '公告后走势', exact: true }).first()
  await first.click()
  const view = page.getByRole('region', { name: '公告后价格对照' })
  await expect(view).toContainText('起点 2026-12-22 收盘')
  await expect(view).toContainText('同一收盘区间还有 42 份公告')
  await expect(view).toContainText('未到期')
  await expect(view.locator('.reaction-chart canvas')).toBeVisible()
  await view.locator('summary').click()
  await expect(view.locator('details p')).toHaveCount(4)
  const download = page.waitForEvent('download')
  await view.getByRole('button', { name: '导出逐日数据' }).click()
  const csv = await readFile(await (await download).path(), 'utf8')
  expect(csv).toContain('超额百分点')
  expect(csv).toContain('2026-12-25')
  expect(csv).not.toContain('2026-12-28')
  await page.setViewportSize({ width: 320, height: 850 })
  expect(await view.evaluate((e) => e.clientWidth >= e.scrollWidth - 1)).toBe(true)
  await list.getByRole('button', { name: '收起走势', exact: true }).click()
  await expect(view).toHaveCount(0)
})
test('switching announcement rows discards an outdated price response', async ({ page }) => {
  await page.goto('/#/events/cn')
  await page.getByRole('button', { name: '公告检索', exact: true }).click()
  const list = page.getByRole('region', { name: '历史公告检索' })
  await page.route('**/api/filing_path?*', (route) => route.fulfill({ status: 200, json: { id: -1 } }), {
    times: 1,
  })
  await list.locator('article').first().getByRole('button', { name: '公告后走势' }).click()
  await expect(list.getByRole('alert')).toContainText('行情已变化')
  await list.locator('article').nth(1).getByRole('button', { name: '公告后走势' }).click()
  await expect(list.getByRole('alert')).toHaveCount(0)
  await expect(list.locator('.notice-move')).toHaveCount(1)
  await expect(list.locator('.notice-move')).toContainText('同一收盘区间')
  await list.getByRole('button', { name: '下一页公告' }).click()
  await expect(list.locator('.notice-move')).toHaveCount(0)
})
