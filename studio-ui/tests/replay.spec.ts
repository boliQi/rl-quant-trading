import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

function station(page: Page) {
  const host = page.getByRole('region', { name: '历史回放工作台' })
  const panel = host.getByRole('region', { name: '历史行情观察' })
  const button = (name: string) => host.getByRole('button', { name, exact: true })
  const input = host.getByLabel('检索历史行情')
  const date = host.getByLabel('回放观察日')
  const source = host.getByLabel('选择回放档案')
  const future = host.getByRole('region', { name: '观察日后的实际表现' })
  const save = async (name: string) => {
    const [download] = await Promise.all([page.waitForEvent('download'), button(name).click()])
    return readFile(await download.path(), 'utf8')
  }
  return { host, panel, button, input, date, source, future, save }
}

test('switching between present and former listings never joins their histories', async ({ page }) => {
  const { host, panel, button, input, source } = station(page)
  await page.goto('/#/sources/cn')
  await page.getByRole('region', { name: '历史库管理' }).getByText('历史回放', { exact: true }).click()
  await input.fill('600000.SH')
  await expect(panel.locator('h2')).toContainText('模拟企业00')
  await button('当前资料').click()
  const dialog = page.getByRole('dialog').first()
  await dialog.getByRole('button', { name: '历史回放', exact: true }).click()
  await expect(dialog).not.toBeVisible()
  await expect(input).toHaveValue('600000.SH')
  await host.getByRole('group', { name: '同代码独立档案' }).getByText('A 股退市档案').click()
  await expect(panel.locator('h2')).toHaveText('600000.SH')
  await expect(panel).not.toContainText('模拟企业00')
  await expect(panel).toContainText('450 个成交日')
  await expect(panel).toContainText('后复权')
  await expect(button('当前资料')).toHaveCount(0)
  await expect(panel.getByRole('button', { name: '分时', exact: true })).toHaveCount(0)
  await button('周K').click()
  await button('MACD').click()
  await source.selectOption('live')
  await expect(panel.locator('h2')).toContainText('模拟企业00')
  await input.fill('无此档案')
  await expect(panel).toHaveCount(0)
  await button('清空筛选').click()
  await expect(panel).toBeVisible()
  await button('回放目录下一页').click()
  await expect(host.locator('.pages')).toContainText('2 / 3')
})

test('reveal and CSV are scoped to the displayed observation and reset when moving', async ({ page }) => {
  const { host, panel, button, input, date, future, save } = station(page)
  await page.goto('/#/replay/cn')
  await input.fill('600001.SH')
  await expect(panel.locator('h2')).toContainText('600001.SH')
  const start = await date.inputValue()
  await expect(future).toHaveCount(0)
  const csv = await save('导出已显示日线')
  const before = csv.trim().split(/\r?\n/)
  expect(before).toHaveLength(1 + 600 - 63)
  expect(before[0]).not.toContain('指定终点')
  expect(before.at(-1)).toContain(start)
  await button('查看后续').click()
  await expect(future).toContainText('上证综指')
  await expect(future.getByRole('button', { name: '63 日' })).toHaveAttribute('aria-pressed', 'true')
  await future.getByRole('button', { name: '5 日', exact: true }).click()
  await expect(future.getByRole('button', { name: '5 日', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  const after = await save('导出后续')
  expect(after.trim().split(/\r?\n/)).toHaveLength(1 + 6 + 64)
  const end = after.trim().split(/\r?\n/).at(-1)!.split('","')[13]
  expect(end > start).toBeTruthy()
  expect(csv).not.toContain(end)
  await date.fill(end)
  await expect(future).toHaveCount(0)
  await expect(button('查看后续')).toBeDisabled()
  await expect(button('导出已显示日线')).toBeDisabled()
  await button('取消修改').click()
  await host.getByLabel('回放步长').selectOption({ label: '63 日' })
  await button('向后查看 63 个成交日').click()
  await expect(date).toHaveValue(end)
  await expect(button('下一个成交日')).toBeDisabled()
  await button('查看后续').click()
  await expect(future).toContainText('指数尚无完整区间')
  await button('上一个成交日').click()
  await expect(future).toHaveCount(0)
  await expect(date).not.toHaveValue(end)
  await button('回到默认观察日').click()
  await expect(date).toHaveValue(start)
})

test('a stale reply cannot cross markets or reveal a changed price series', async ({ page }) => {
  const { host, panel, button, input, future } = station(page)
  await page.route('**/api/replay?**', async (route) => {
    const resp = await route.fetch()
    const data = await resp.json()
    if (data.outcomes.length) data.chart[0][4] += 5
    await route.fulfill({ json: data })
  })
  await page.goto('/#/replay/cn')
  await input.fill('600000.SH')
  await button('查看后续').click()
  await expect(host).toContainText('观察日价格或对照指数已变化')
  await expect(future).toHaveCount(0)
  await expect(panel).toHaveCount(0)
  await host.getByRole('button', { name: '重新读取目录', exact: true }).click()
  await expect(panel).toBeVisible()
  await page.goto('/#/replay/us')
  await expect(host.locator('h2').first()).toContainText('美股')
  await expect(input).toHaveValue('')
  await host.getByLabel('2000 年前').check()
  await expect(panel.locator('h2')).toHaveText('OLD')
  await expect(panel).toContainText('1998-01-02')
})

test('narrow replay cards retain both dates, results and independent sources', async ({ page }) => {
  const { host, button, input, future } = station(page)
  await page.setViewportSize({ width: 320, height: 800 })
  await page.goto('/#/replay/cn')
  await input.fill('600999.SH')
  await expect(host.locator('.play h2')).toHaveText('600999.SH')
  await button('查看后续').click()
  await expect(future).toContainText('终点超出个股档案')
  await expect(future).toContainText('齐全')
  for (const width of [320, 390, 680, 1100, 1450]) {
    await page.setViewportSize({ width, height: 780 })
    for (const el of [host, future, future.locator('.table-scroll')]) {
      expect(await el.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
    }
  }
  await button('隐藏后续').click()
  await expect(future).toHaveCount(0)
})
