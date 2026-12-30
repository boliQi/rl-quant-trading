import { test, expect, type Page } from '@playwright/test'

const pageFile = { state: 'present', size: 402000 } as const
const fixture = {
  id: 'a'.repeat(64),
  day: '2026-01-05',
  title: '周度记录',
  question: '这次查了哪些资料？',
  finding: '三项资料已交叉核对。',
  limit: '未到期的计划不计算完整收益。',
  topic: 'overview',
  stage: 'interim',
  markets: ['cn', 'hk', 'us'],
  periods: ['5', '63'],
  page: pageFile,
  bundle: { state: 'present', size: 2588117 },
  file: '知衡投研-周度记录-20260105.html',
}
const more = {
  ...fixture,
  id: 'b'.repeat(64),
  title: '报价检查',
  question: '两边的开盘一样吗？',
  finding: '有一项价格未能对齐。',
  limit: '仅供排查。',
  topic: 'data',
  stage: 'snapshot',
  periods: ['5'],
  markets: ['hk'],
  bundle: null,
  file: '知衡投研-报价检查-20260105.html',
}
const names = (page: Page) => ({
  shelf: page.getByRole('region', { name: '本机研究报告' }),
  btn: (name: string) => page.getByRole('button', { name, exact: true }),
  query: page.getByRole('searchbox', { name: '搜索报告' }),
  summary: page.getByRole('article', { name: '报告摘要' }),
})
async function load(page: Page) {
  const { shelf, btn } = names(page)
  await page.goto('/#/validation/cn')
  await btn('研究报告').click()
  await expect(shelf).toBeVisible()
}
test('local studies only launch on demand and filter independently from the active market', async ({
  page,
}) => {
  const { shelf, query, btn, summary } = names(page)
  const calls: unknown[] = []
  await page.route('**/api/report_shelf', (r) =>
    r.fulfill({ json: { reports: [fixture, more], canOpen: true } }),
  )
  await page.route('**/api/local_report', (r) => {
    const body = r.request().postDataJSON()
    calls.push(body)
    return r.fulfill({
      json:
        body.operation === 'verify'
          ? { page: { ...pageFile, state: 'verified' }, bundle: null }
          : { opened: true },
    })
  })
  await load(page)
  await expect(summary).toContainText(fixture.finding)
  await expect(summary).toContainText('阶段结果')
  await expect(summary).toContainText('ZIP')
  await expect(shelf).toContainText('找到 2 份')
  await shelf.getByLabel('报告市场').selectOption('us')
  await expect(shelf).toContainText('找到 1 份')
  await shelf.getByLabel('报告市场').selectOption('hk')
  await shelf.getByLabel('报告周期').selectOption('63')
  await expect(shelf).toContainText('找到 1 份')
  await shelf.getByLabel('报告周期').selectOption('5')
  await shelf.getByRole('button', { name: '数据核对', exact: true }).click()
  await expect(summary).toContainText(more.question)
  await expect(summary).not.toContainText('ZIP')
  await query.fill('无此报告')
  await btn('清除筛选').click()
  await expect(shelf).toContainText('找到 2 份')
  await query.fill('价格未能对齐')
  await expect(summary).toContainText('归档结果')
  expect(calls).toEqual([])
  await btn('核验文件').click()
  await expect(summary).toContainText('核验相符')
  await btn('打开报告').click()
  await expect(summary).toContainText('已请求系统打开报告')
  await btn('所在文件夹').click()
  await expect(summary).toContainText('已请求打开本机')
  expect(calls).toEqual(['verify', 'open', 'folder'].map((operation) => ({ id: more.id, operation })))
  await query.fill('')
  await shelf.getByRole('button', { name: /周度记录/ }).click()
  await expect(summary).toContainText('待核验')
  await expect(summary).not.toContainText('核验相符')
})
test('report filters remain readable on narrow screens and changed files cannot open', async ({ page }) => {
  const { shelf, btn, summary } = names(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route('**/api/report_shelf', (r) =>
    r.fulfill({ json: { canOpen: true, reports: [fixture, more] } }),
  )
  await page.route('**/api/local_report', (r) =>
    r.fulfill({ json: { page: { state: 'changed', size: 1 }, bundle: null } }),
  )
  await load(page)
  const choice = shelf.getByLabel('选择研究报告')
  await choice.selectOption(more.id)
  await expect(summary).toContainText(more.finding)
  await btn('核验文件').click()
  await expect(btn('打开报告')).toBeDisabled()
  await expect(summary).toContainText('文件有变')
  await choice.selectOption(fixture.id)
  await expect(btn('打开报告')).toBeEnabled()
  await expect(summary).not.toContainText('文件有变')
  for (const width of [320, 360, 430, 768, 900, 1024, 1280, 1920]) {
    await page.setViewportSize({ width, height: 900 })
    await expect.poll(() => shelf.evaluate((n) => n.scrollWidth - n.clientWidth)).toBeLessThan(2)
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth))
      .toBeLessThan(2)
  }
})
test('missing index, unsuccessful requests and stale selection are recoverable', async ({ page }) => {
  const { btn, summary, shelf } = names(page)
  let attempt = 0
  await page.route('**/api/report_shelf', (r) => {
    attempt++
    if (attempt === 1) return r.fulfill({ status: 400, json: { error: '目录暂不可用' } })
    return r.fulfill({ json: { reports: attempt === 2 ? [] : [more], canOpen: attempt === 3 } })
  })
  await page.route('**/api/local_report', (r) =>
    r.fulfill({ status: 400, json: { error: '报告目录已更新，请刷新后重试' } }),
  )
  await load(page)
  await expect(shelf).toContainText('目录暂不可用')
  await btn('刷新目录').click()
  await expect(shelf).toContainText('还没有登记研究报告')
  await btn('刷新目录').click()
  await btn('打开报告').click()
  await expect(summary).toContainText('报告目录已更新')
  await btn('刷新目录').click()
  await expect(summary).toContainText('请从项目目录')
  await expect(btn('打开报告')).toHaveCount(0)
  await expect(btn('核验文件')).toBeEnabled()
})
