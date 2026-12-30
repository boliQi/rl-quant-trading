import { readFile } from 'node:fs/promises'
import { test, expect, type Page } from '@playwright/test'
import { calendarGrid, dayHeading, nextDate, tasks, type ReviewSchedule } from '../src/reviewDates'

async function show(page: Page, pageName = 'journal') {
  await page.goto('/#/' + pageName + '/cn')
  const wait = page.waitForResponse((r) => r.url().endsWith('/api/review_calendar'))
  await page.getByRole('button', { name: '复核日历', exact: true }).click()
  const response = await wait
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as ReviewSchedule
}

test('months always use a Monday start, including leap years and days spanning the New Year', () => {
  const dec = calendarGrid('2026-12')
  expect(dec).toHaveLength(35)
  expect(dec.indexOf('2026-12-01')).toBe(1)
  expect(calendarGrid('2026-11')).toHaveLength(42)
  expect(calendarGrid('2028-02').filter(Boolean)).toHaveLength(29)
  expect(dayHeading('2027-01-01')).toBe('1 月 1 日 · 周五')
  expect(nextDate([], '2026-12-31')).toBe('2026-12-31')
})

test('the book links to all six first editions, filters Beijing dates and opens the matching batch', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const data = await show(page, 'book')
  expect(data.batches).toHaveLength(6)
  const all = tasks(data)
  expect(all).toHaveLength(27)
  const calendar = page.locator('.review-dates')
  await expect(calendar.locator('.quick-count')).toContainText('6')
  await expect(calendar.locator('.date-tabs small')).toContainText('27 项')
  await page.getByRole('group', { name: '日历市场' }).getByRole('button', { name: '美股' }).click()
  await page.getByRole('group', { name: '日历周期' }).getByRole('button', { name: '63 日' }).click()
  await calendar.getByRole('button', { name: '只看到期' }).click()
  const t = all.find((x) => x.batch.market === 'us' && x.batch.h === '63' && x.check.kind === 'expiry')!
  expect(t.date).not.toBe(t.check.day)
  const article = calendar.locator('article')
  await expect(article).toHaveCount(1)
  await expect(article.locator('.local')).toContainText(t.check.day)
  await expect(calendar.getByRole('button', { name: t.date + ' 1 项' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  const wait = page.waitForEvent('download')
  await calendar.getByRole('button', { name: '导出日程' }).click()
  const csv = await readFile(await (await wait).path(), 'utf-8')
  const lines = csv.split(/\r?\n/)
  expect(lines).toHaveLength(2)
  expect(lines[0]).toContain('北京时间')
  expect(lines[1]).toContain(t.date)
  expect(lines[1]).toContain(t.check.day)
  expect(lines[1]).not.toMatch(/股数|预算|undefined|NaN/)
  const arrow = article.getByRole('button', { name: /首版逐日复盘/ })
  await arrow.click()
  await expect(page.locator('.batch-path select[aria-label="选择首版信号日"]')).toHaveValue(t.batch.day)
  await expect(page).toHaveURL(/journal\/us$/)
  await page.getByRole('button', { name: '复核日历', exact: true }).click()
  await expect(arrow).toBeFocused()
  await calendar.getByRole('button', { name: '全部节点' }).click()
  await calendar.getByRole('button', { name: '下一个有日程的月份' }).click()
  await expect(calendar.locator('.calendar-month header strong')).toContainText('2027')
  await calendar.getByRole('button', { name: '上一个有日程的月份' }).click()
  await expect(calendar.locator('.calendar-month header strong')).toContainText('2026')
  expect(errors).toEqual([])
})

test('due and future checks stay distinct and incomplete quotes survive mobile filtering', async ({
  page,
}) => {
  await page.route('**/api/review_calendar', async (route) => {
    const response = await route.fetch()
    const data = (await response.json()) as ReviewSchedule
    const b = data.batches.find((x) => x.market === 'cn' && x.h === '5')!
    b.picks = [
      { symbol: 'A', name: '模拟甲', funded: false },
      { symbol: 'B', name: '模拟乙', funded: false },
    ]
    data.batches = [b]
    data.created = b.events[1].at
    data.nextChange = b.events[2].at
    data.skipped.cn = 1
    b.events[0].state = 'opened'
    Object.assign(b.events[1], {
      state: 'check',
      priced: 1,
      matched: 1,
      issues: [{ symbol: 'A', reason: '前收待查' }],
    })
    await route.fulfill({ response, json: data })
  })
  await page.setViewportSize({ width: 320, height: 720 })
  await show(page)
  const root = page.locator('.review-dates')
  await expect(root).toContainText('1 批记录')
  await expect(root.locator('.quick-issues')).toContainText('1')
  await root.getByRole('button', { name: '待查资料', exact: true }).click()
  await expect(root.locator('article')).toHaveCount(1)
  await expect(root.locator('.issue')).toHaveText('A · 前收待查')
  await expect(root.locator('.event-meta')).toContainText('全部观察')
  await expect(root.locator('.event-evidence')).toContainText('1 / 2')
  for (const width of [320, 390, 768, 981, 1280]) {
    await page.setViewportSize({ width, height: 800 })
    expect(await page.evaluate(() => document.body.scrollWidth - innerWidth)).toBeLessThan(2)
    expect(await root.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThan(2)
  }
  await root.getByLabel('仅有模拟名额').check()
  await expect(root.locator('article')).toHaveCount(0)
  await expect(root.getByRole('button', { name: '导出日程' })).toBeDisabled()
  await root.getByRole('button', { name: '查看全部日程' }).click()
  await root.getByRole('button', { name: /查看今天/ }).click()
  await expect(root.locator('article')).toHaveCount(2)
  await root.getByRole('button', { name: /仅看待查和后续/ }).click()
  await expect(root.locator('article')).toHaveCount(1)
  await expect(root.locator('.issue')).toBeVisible()
})

test('calendar does not accept a changed market edition or untrustworthy storage position', async ({
  page,
}) => {
  let wrong = true
  await page.route('**/api/home', async (route) => {
    const response = await route.fetch(),
      data = await response.json()
    await route.fulfill({ response, json: { ...data, freeMiB: 950 } })
  })
  await page.route('**/api/review_calendar', async (route) => {
    const response = await route.fetch(),
      data = await response.json()
    if (wrong) data.versions.us += 1
    await route.fulfill({ response, json: data })
  })
  await show(page)
  const calendar = page.locator('.review-dates')
  await expect(calendar).toContainText('行情版本已变化')
  await expect(calendar.locator('article')).toHaveCount(0)
  wrong = false
  await calendar.getByRole('button', { name: '重试' }).click()
  await expect(calendar.locator('.month-grid')).toBeVisible()
  await page.getByRole('button', { name: '更多更新选项' }).click()
  await expect(page.locator('.space-caption')).toContainText('950 MiB')
  await page.getByRole('button', { name: '数据源与扩充范围' }).click()
  await expect(page.locator('[role=status]').filter({ hasText: '研究库所在磁盘' })).toContainText('950 MiB')
})
