import { readFile } from 'node:fs/promises'
import { test, expect } from '@playwright/test'

test('cross-listed company links retain listing clocks, origin links, filters and a separate drawer', async ({
  page,
}) => {
  const issues: string[] = []
  page.on('pageerror', (e) => issues.push(e.message))
  const writes: string[] = []
  page.on('request', (e) => {
    if (e.method() === 'POST') writes.push(e.url())
  })
  await page.goto('/#/events/cn')
  await page.getByRole('button', { name: '多地上市', exact: true }).click()
  const book = page.getByRole('region', { name: '多地上市公司' })
  const stream = book.getByRole('region', { name: '多地信息时间线' })
  const find = book.getByLabel('搜索多地上市公司')
  await expect(book).toContainText('匹配 1 家')
  await find.fill('unknown')
  await expect(book).toContainText('当前范围没有匹配项')
  await find.fill('sim0')
  await expect(stream.locator('.listing')).toHaveCount(3)
  await expect(stream.locator('h2')).toContainText('2026-12-25 15:00')
  const choose = (s: string) => stream.getByRole('button', { name: '以' + s + '为参照' })
  await choose('00700.HK').click()
  await expect(stream.locator('h2')).toContainText('2026-12-24 12:10')
  await choose('SIM0').click()
  await expect(stream.locator('h2')).toContainText('2026-12-25 02:00')
  const archived = stream.getByLabel('搜索多地标题或来源')
  await archived.fill('立案调查测试')
  await expect(stream.locator('article')).toHaveCount(1)
  await expect(stream.locator('article')).toContainText('标题待核')
  await stream.getByLabel('仅其他市场').check()
  await expect(stream.locator('article')).toHaveCount(1)
  await choose('600000.SH').click()
  await expect(stream.locator('article')).toHaveCount(0)
  await choose('SIM0').click()
  await stream.getByLabel('收盘后').check()
  await expect(stream.locator('article')).toHaveCount(0)
  await stream.getByLabel('收盘后').uncheck()
  const download = page.waitForEvent('download')
  await stream.getByRole('button', { name: '导出多地信息' }).click()
  const result = await download
  expect(result.suggestedFilename()).toContain('SIM0')
  const content = await readFile(await result.path(), 'utf8')
  expect(content.trim().split('\n')).toHaveLength(2)
  expect(content).toContain('600000.SH')
  expect(content).toContain('2026-12-25T02:00:00+08:00')
  expect(content).toContain('AN2026122101.html')
  expect(content).not.toContain('undefined')
  await archived.clear()
  await stream.getByLabel('仅其他市场').uncheck()
  await stream.locator('.appointments summary').click()
  await expect(stream).toContainText('财报测试日程')
  await stream.locator('.coverage summary').click()
  await expect(stream).toContainText('公告索引')
  for (const width of [1540, 1120, 820, 690, 430, 375, 320]) {
    await page.setViewportSize({ width, height: 840 })
    expect(
      await page
        .locator('.issuer,.issuer article,.issuer .pager,.directory,.directory aside')
        .evaluateAll((els) => Math.max(...els.map((s) => s.scrollWidth - s.clientWidth))),
    ).toBeLessThan(2)
  }
  await page.setViewportSize({ width: 1460, height: 900 })
  await stream.locator('.listing .company').last().click()
  const drawer = page.locator('.drawer')
  await drawer.getByRole('button', { name: '多地上市', exact: true }).click()
  await expect(drawer.locator('.issuer .tally')).toContainText('SIM0')
  await drawer.getByRole('button', { name: '研究计划', exact: true }).click()
  await drawer.getByRole('button', { name: '核对多地信息' }).click()
  await expect(drawer.locator('.issuer .listing')).toHaveCount(3)
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await book.getByLabel('返回信息追踪').click()
  await expect(page.getByRole('heading', { name: '市场环境' })).toBeVisible()
  expect(writes.filter((s) => /settings|watch|save|refresh/.test(s))).toEqual([])
  expect(issues).toEqual([])
})

test('a failed company lookup clears the previous selection and a new search restores the timeline', async ({
  page,
}) => {
  await page.route('**/api/issuers', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    const second = json.groups[0].map((q: { symbol: string; name: string }) => ({
      ...q,
      symbol: q.symbol + 'X',
      name: '另一个公司',
    }))
    json.groups.push(second)
    await route.fulfill({ response, json })
  })
  await page.route('**/api/issuer?**', async (route) => {
    if (route.request().url().includes('600000.SHX')) {
      await route.fulfill({ status: 400, json: { error: '模拟发行人不可用' } })
    } else {
      const response = await route.fetch()
      await route.fulfill({ response })
    }
  })
  await page.goto('/#/events/cn')
  await page.getByRole('button', { name: '多地上市', exact: true }).click()
  const book = page.locator('.directory')
  await expect(book.locator('.company-list button')).toHaveCount(2)
  await book.locator('.company-list button').filter({ hasText: '另一个公司' }).click()
  await expect(book.locator('.issuer .empty')).toContainText('重试')
  await expect(book.locator('.issuer .listing')).toHaveCount(0)
  await book.getByLabel('搜索多地上市公司').fill('模拟企业00')
  await expect(book.locator('.issuer .listing')).toHaveCount(3)
})
