import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('history reprices the registered position, verifies exports and never reuses it in a different market', async ({
  page,
}) => {
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const lab = page.getByRole('region', { name: '历史压力测试工作台' })
  const own = lab.getByLabel('压力测试仓位')
  await page.goto('/#/book/cn')
  await button('已有仓位').click()
  await page.getByLabel('查找已持有股票').fill('600000')
  await page.locator('.inventory .options button').first().click()
  await page.getByLabel('持有股数').fill('120')
  await page.getByLabel('仓位风险预留').fill('5')
  await page.getByText('登记仓位', { exact: true }).click()
  await expect(page.locator('.inventory tbody')).toContainText('120')
  try {
    await button('历史压力测试').click()
    await own.selectOption('held')
    const table = lab.getByRole('table', { name: '历史情景逐股影响' })
    await expect(table).toContainText('600000.SH')
    await expect(table.getByRole('row')).toHaveCount(2)
    await expect(lab.locator('.plot canvas').first()).toBeVisible()
    await expect(lab.locator('.comparison')).toContainText('537 个窗口')
    const result = lab.getByRole('group', { name: '选择历史压力情景' })
    await result.getByText('回撤最深').click()
    await expect(result.getByText('回撤最深')).toHaveAttribute('aria-pressed', 'true')
    const download = async (label: string) => {
      const [file] = await Promise.all([page.waitForEvent('download'), button(label).click()])
      return readFile(await file.path(), 'utf8')
    }
    const parts = await download('导出拆解')
    expect(parts).toContain('600000.SH')
    expect(parts).toContain('回撤最深')
    expect(parts.trim().split(/\r?\n/)).toHaveLength(2)
    await lab.getByRole('group', { name: '压力周期' }).getByText('5 日', { exact: true }).click()
    await expect(lab.locator('.comparison')).toContainText('595 个窗口')
    const rows = await download('导出窗口')
    expect(rows).toContain('仅登记持仓')
    expect(rows.trim().split(/\r?\n/)).toHaveLength(596)
    await lab.getByLabel('压力测试历史范围').selectOption({ label: '近 1 年' })
    await expect(lab.locator('.comparison')).not.toContainText('595 个窗口')
    await lab.locator('summary').click()
    await expect(lab.locator('.coverage')).toContainText('逐股计数')
    for (const width of [1380, 1080, 850, 705, 390, 320]) {
      await page.setViewportSize({ width, height: 880 })
      for (const el of [lab, lab.locator('.stage'), lab.locator('.table-scroll'), lab.locator('.bar')]) {
        expect(await el.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
      }
    }
    await lab.getByRole('group', { name: '压力市场' }).getByText('港股').click()
    await expect(lab).toContainText('没有已登记或分配了模拟股数的证券')
    await expect(lab).not.toContainText('600000.SH')
    await expect(lab.locator('.plot')).toHaveCount(0)
    await expect(button('导出窗口')).toHaveCount(0)
    await button('关闭历史压力测试').click()
    await expect(lab).toHaveCount(0)
  } finally {
    await page.setViewportSize({ width: 1440, height: 900 })
    await button('移除仓位').click()
    await page.getByText('确认移除仓位').click()
    await expect(page.locator('.inventory tbody')).toHaveCount(0)
  }
})

test('a changed snapshot is rejected and a fresh read restores the selected scope', async ({ page }) => {
  const host = page.getByRole('region', { name: '历史压力测试工作台' })
  let stale = true
  await page.route('**/api/pressure?**', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    if (stale) json.revision += 1
    await route.fulfill({ json })
  })
  await page.goto('/#/book/us')
  await page.getByRole('button', { name: '历史压力测试', exact: true }).click()
  await expect(host).toContainText('当前计划或仓位已改变')
  await expect(host.getByText('导出窗口')).toHaveCount(0)
  stale = false
  await host.getByLabel('压力测试仓位').selectOption('held')
  await expect(host).toContainText('没有已登记或分配了模拟股数的证券')
  await expect(host.locator('.bar')).toContainText('USD')
})
