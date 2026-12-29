import { readFile } from 'node:fs/promises'
import { test, expect } from '@playwright/test'
import { counts, marker, type OpeningRow } from '../src/opening'

function row(extra: Partial<OpeningRow> = {}): OpeningRow {
  return {
    symbol: '600000.SH',
    name: '合成样本',
    price: 10,
    low: 9.6,
    high: 10.4,
    open: 10.4,
    gap: 0.04,
    result: 'inside',
    inside: true,
    funded: true,
    ...extra,
  }
}

test('observation, missing quote and an unfilled slot have separate counts', () => {
  const rows = [
    row(),
    row({ funded: false }),
    row({ result: 'above', inside: false, open: 11 }),
    row({ result: 'inactive', open: null, inside: null }),
    row({ result: 'blocked', inside: false, open: 11 }),
  ]
  expect(counts(rows)).toEqual({
    funded: 4,
    known: 4,
    watch: 1,
    inside: 2,
    eligible: 1,
    blocked: 1,
    unknown: 1,
    missed: 1,
  })
  expect(marker(rows[0])['--point']).toEqual(marker(rows[0])['--hi'])
  expect(parseFloat(marker(rows[2])['--point'])).toBeGreaterThan(parseFloat(marker(rows[2])['--hi']))
  expect(marker(row({ low: 10, high: 10, open: 10 }))['--point']).toBe('50%')
})

test('published lists load locally with no broker or quote request', async ({ page }) => {
  let requests = 0,
    local = 0
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    if (r.url().includes('/api/opening_quote')) requests++
    if (r.url().includes('/api/opening_review')) local++
  })
  await page.goto('/')
  await page.getByRole('button', { name: '开盘核对', exact: true }).click()
  const modal = page.getByRole('dialog', { name: '首日开盘核对' })
  await expect(modal).toContainText('尚未开盘')
  await expect(modal.locator('.symbol').first()).toBeVisible()
  await expect(modal.getByRole('button', { name: '联网查开盘价' })).toHaveCount(0)
  for (const width of [320, 390, 768, 1380]) {
    await page.setViewportSize({ width, height: 842 })
    expect(await modal.evaluate((d) => d.clientWidth >= d.scrollWidth - 1)).toBeTruthy()
  }
  await page.keyboard.press('Escape')
  await expect(modal).toHaveCount(0)
  expect(requests).toBe(0)
  expect(local).toBe(1)
  expect(errors).toEqual([])
})

test('optional quote fetch sends only the period and version and shows both editions', async ({ page }) => {
  let calls = 0
  const current = [
    row({ symbol: '600000.SH', name: '首版甲' }),
    row({ symbol: '600001.SH', name: '观察乙', funded: false }),
    row({ symbol: '600002.SH', name: '高开丙', result: 'above', open: 10.5, inside: false, gap: 0.05 }),
    row({ symbol: '600003.SH', name: '缺价丁', result: 'absent', open: null, inside: null, gap: null }),
    row({ symbol: '600004.SH', name: '待核戊', result: 'conflict', open: null, inside: null, gap: null }),
  ]
  const day = '2026-12-25'
  const latest = [row({ name: '新版甲' }), row({ symbol: '600005.SH', name: '新增己', funded: false })]
  function sample(version: number, live: boolean) {
    const pending = (p: OpeningRow) => ({ ...p, open: null, inside: null, gap: null, result: 'unread' })
    return {
      id: version,
      dates: [day],
      day,
      entry: '2026-12-28',
      expires: '2027-01-04',
      opening: '2026-12-28T09:30:00+08:00',
      source: live ? 'quote' : 'none',
      through: day,
      readAt: live ? new Date().toISOString() : null,
      retryAt: live ? new Date(Date.now() + 180000).toISOString() : null,
      online: true,
      lists: {
        first: {
          created: '2026-12-25T16:00:00+08:00',
          method: 'blend',
          version: 1,
          items: live ? current : current.map(pending),
        },
        latest: {
          created: '2026-12-25T18:00:00+08:00',
          method: 'blend',
          version: 2,
          items: live ? latest : latest.map(pending),
        },
      },
    }
  }
  await page.route('**/api/opening_review?*', (route) =>
    route.fulfill({
      json: sample(Number(new URL(route.request().url()).searchParams.get('version')), false),
    }),
  )
  await page.route('**/api/opening_quote', (route) => {
    const req = route.request()
    const arg = req.postDataJSON()
    expect(req.method()).toBe('POST')
    expect(Object.keys(arg).sort()).toEqual(['day', 'h', 'market', 'version'])
    expect(arg.day).toBe(day)
    calls++
    return route.fulfill({ json: sample(arg.version, true) })
  })
  await page.goto('/')
  await page.getByRole('button', { name: '开盘核对', exact: true }).click()
  const modal = page.getByRole('dialog', { name: '首日开盘核对' })
  const trigger = modal.getByRole('button', { name: '联网查开盘价' })
  await expect(trigger).toBeVisible()
  expect(calls).toBe(0)
  await trigger.click()
  await expect(modal).toContainText('报价冲突')
  await expect(modal).toContainText('原模拟 4 只，区间内 1 只，区间外 1 只，待核 2 只')
  await expect(modal.getByRole('button', { name: /后再查/ })).toBeDisabled()
  await modal.getByRole('button', { name: '盘前更新版' }).click()
  await expect(modal).toContainText('新增己')
  await expect(modal).toContainText('两版共有 1 只')
  const download = page.waitForEvent('download')
  await modal.getByRole('button', { name: '导出开盘核对' }).click()
  const path = await (await download).path()
  const data = await readFile(path!, 'utf8')
  expect(data).toContain('首版甲')
  expect(data).toContain('报价冲突')
  expect(data).toContain('盘前更新版')
  expect(data).not.toContain('预算')
  expect(data.trim().split('\n')).toHaveLength(8)
  expect(calls).toBe(1)
})
