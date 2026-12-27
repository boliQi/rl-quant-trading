import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('historical holding ranges are opt-in, auditable and scoped to the selected security', async ({
  page,
}) => {
  const calls: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('/api/windows?')) calls.push(r.url())
  })
  await page.goto('/#/home/cn')
  await page.getByText('查看完整计划', { exact: true }).first().click()
  const dialog = page.getByRole('dialog')
  const box = dialog.locator('.holding-windows')
  await expect(box).toBeVisible()
  expect(calls).toEqual([])
  await box.locator('.window-heading').click()
  await expect(box.locator('.window-stats')).toContainText('正收益占比')
  expect(calls[0]).toContain('h=63&years=0&band=1&similar=0')
  await box.getByRole('button', { name: '5 日', exact: true }).click()
  await expect(box.locator('.window-stats')).toContainText('正收益占比')
  expect(calls.at(-1)).toContain('h=5&years=0&band=1&similar=0')
  const groups = box.locator('.bins button:enabled')
  await groups.first().click()
  await expect(box.locator('table tbody tr').first()).toBeVisible()
  await expect(groups.first()).toHaveAttribute('aria-pressed', 'true')
  const download = page.waitForEvent('download')
  await box.getByRole('button', { name: '全部明细' }).click()
  const data = await download
  expect(data.suggestedFilename()).toContain('5日历史对照')
  const rows = (await readFile(await data.path(), 'utf8')).trim().split(/\r?\n/)
  expect(rows.length).toBeGreaterThan(90)
  expect(rows[0]).toContain('期间下探')
  expect(rows.at(-1)).toContain('A 股')
  await box.getByRole('button', { name: '显示全部' }).click()
  await box.getByLabel('下一页样本').click()
  await expect(box.locator('.pager-buttons')).toContainText('2 /')
  await box.getByRole('button', { name: '63 日', exact: true }).click()
  await box.getByLabel('持有期回看范围').selectOption('1')
  await box.getByLabel('限开盘区间').uncheck()
  await box.getByLabel('限相同趋势').check()
  await expect(box.locator('.period-summary')).toBeVisible()
  expect(calls.at(-1)).toContain('h=63&years=1&band=0&similar=1')
  await expect(box.locator('table')).toHaveCount(0)
  await expect(box).toContainText('60 日均线')
  await page.setViewportSize({ width: 375, height: 810 })
  expect(await box.evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBe(true)
  await dialog.getByText('行情走势', { exact: true }).click()
  await expect(box.locator('.window-heading')).toHaveAttribute('aria-expanded', 'false')
  await box.locator('.window-heading').click()
  await expect(box.locator('.window-stats')).toBeVisible()
})

test('a failed range request can be retried and outdated snapshots are rejected', async ({ page }) => {
  await page.goto('/#/home/us')
  await page.getByText('查看完整计划', { exact: true }).first().click()
  const box = page.getByRole('dialog').locator('.holding-windows')
  await page.route('**/api/windows?*', (route) => route.fulfill({ status: 200, json: { id: -1 } }), {
    times: 1,
  })
  await box.locator('.window-heading').click()
  await expect(box.getByRole('alert')).toContainText('行情已切换')
  await box.getByRole('button', { name: '重试' }).click()
  await expect(box.locator('.period-summary')).toBeVisible()
  await box.locator('.window-heading').click()
  await expect(box.locator('.period-summary')).toHaveCount(0)
})
