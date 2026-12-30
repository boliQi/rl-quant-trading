import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { counts, evidenceLabel, exportRows, priceIssue, type OpeningRow, type Review } from '../src/opening'

function item(j: number): OpeningRow {
  const values = [
    { quote: 23.1, daily: 23.1, quoteIssue: null, dailyIssue: null },
    { quote: 23.1, daily: 23.12, quoteIssue: null, dailyIssue: null },
    { quote: 23.1, daily: null, quoteIssue: null, dailyIssue: 'absent' },
    { quote: null, daily: 23.1, quoteIssue: 'bad', dailyIssue: null },
    { quote: null, daily: null, quoteIssue: 'adjusted', dailyIssue: 'absent' },
  ] as const
  const result = j === 1 ? 'conflict' : j === 4 ? 'adjusted' : 'inside'
  return {
    symbol: '60000' + j + '.SH',
    name: ['首个合成样本', '不同价格样本', '缺少日线样本', '缺少快照样本', '除权检查样本'][j],
    price: 23,
    low: 22.5,
    high: 23.4,
    funded: j !== 3,
    result,
    open: result === 'inside' ? 23.1 : null,
    gap: result === 'inside' ? 23.1 / 23 - 1 : null,
    inside: result === 'inside' ? true : null,
    evidence: values[j],
  }
}

function review(version: number, live: boolean, checked: boolean): Review {
  const day = '2026-12-25'
  const items = [0, 1, 2, 3, 4].map((i) => {
    const r = item(i)
    if (checked) return r
    delete r.evidence
    if (live) return { ...r, open: 23.1, gap: 0.004, inside: true, result: 'inside' as const }
    return { ...r, open: null, gap: null, inside: null, result: 'unread' as const }
  })
  const group = { created: '2026-12-25T08:20:00Z', version: 1, method: 'blend', items }
  return {
    id: version,
    day,
    through: day,
    entry: '2026-12-28',
    expires: '2027-01-04',
    dates: [day],
    opening: '2026-12-28T09:30:00+08:00',
    lists: { first: group, latest: { ...group, items: items.slice(1, 4) } },
    source: checked ? 'checked' : live ? 'quote' : 'none',
    online: true,
    readAt: live ? new Date().toISOString() : null,
    retryAt: null,
    checkFrom: live ? '2025-12-25T09:45:00+08:00' : null,
    checkedAt: checked ? new Date().toISOString() : null,
    checkAgain: checked ? new Date(Date.now() + 600000).toISOString() : null,
  }
}

test('daily comparisons distinguish two readings from two providers', () => {
  const r = review(1, true, true)
  const group = r.lists.first
  expect(group.items.map((p) => evidenceLabel(p, 'checked'))).toEqual([
    '两源一致',
    '冲突停判',
    '仅快照',
    '仅日线',
    '前收待核',
  ])
  expect(evidenceLabel(group.items[0], 'daily')).toBe('两处相符')
  const rows = exportRows(r, 'cn', '5')
  expect(rows).toHaveLength(8)
  expect(rows[1]).toContain(23.12)
  expect(rows[1]).toContain('冲突停判')
})

function guarding(): Review {
  const v = review(1, true, true)
  const items = v.lists.first.items
  const hold = items[3]
  Object.assign(hold, { funded: true, open: null, result: 'repeated', gap: null, inside: null })
  hold.evidence!.sameOpenDates = ['2026-12-22', '2026-12-25']
  items[2].evidence!.dailyIssue = 'range'
  items[1].evidence!.sameOpenDates = ['2026-12-24']
  return v
}

test('historical coincidences stay separate from confirmed prices and are exported', () => {
  const study = guarding()
  const items = study.lists.first.items
  expect(counts(items).known).toBe(2)
  expect(counts(items).unknown).toBe(3)
  expect(evidenceLabel(items[3], 'checked')).toBe('缺快照佐证')
  expect(priceIssue(items[2])).toContain('当前仅按快照判断')
  expect(priceIssue(items[1])).toContain('暂停判断')
  expect(priceIssue(items[1])).toContain('2026-12-24')
  const line = exportRows(study, 'cn', '5')[3]
  expect(line[15]).toBeNull()
  expect(line).toContain('同价待核')
  expect(line).toContain('2026-12-22、2026-12-25')
})

test('a possible repeated daily price shows its dates without a simulated entry', async ({ page }) => {
  await page.route('**/api/opening_review?*', (r) =>
    r.fulfill({
      json: { ...guarding(), id: Number(new URL(r.request().url()).searchParams.get('version')) },
    }),
  )
  await page.goto('/')
  await page.getByRole('button', { name: '开盘核对', exact: true }).click()
  const modal = page.getByRole('dialog', { name: '首日开盘核对' })
  await modal.getByRole('button', { name: '报价来源' }).click()
  await expect(modal).toContainText('同价待核')
  await expect(modal).toContainText('开盘越界')
  await expect(modal).toContainText('缺快照佐证')
  await expect(modal.getByRole('region', { name: '核价说明' })).toContainText('2026-12-22、2026-12-25')
  await modal.getByRole('button', { name: '观察区间' }).click()
  await expect(modal.locator('.data-row').filter({ hasText: '同价待核' }).locator('.axis')).toHaveCount(0)
  for (const width of [320, 390, 820, 1180]) {
    await page.setViewportSize({ width, height: 800 })
    await expect.poll(() => modal.evaluate((d) => d.scrollWidth - d.clientWidth)).toBeLessThan(2)
  }
})

test('quote first, then explicit second source, keep both observations on conflict', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (err) => errors.push(err.message))
  let count = 0
  await page.route('**/api/opening_review?*', (r) =>
    r.fulfill({ json: review(Number(new URL(r.request().url()).searchParams.get('version')), false, false) }),
  )
  await page.route('**/api/opening_quote', (r) =>
    r.fulfill({ json: review(r.request().postDataJSON().version, true, false) }),
  )
  await page.route('**/api/opening_verify', async (r) => {
    count++
    const arg = r.request().postDataJSON()
    expect(r.request().method()).toBe('POST')
    expect(Object.keys(arg).sort()).toEqual(['day', 'h', 'market', 'version'])
    expect(arg.day).toBe('2026-12-25')
    await r.fulfill({ json: review(arg.version, true, true) })
  })
  await page.goto('/')
  await page.getByRole('button', { name: '开盘核对', exact: true }).click()
  const modal = page.getByRole('dialog', { name: '首日开盘核对' })
  const button = (name: string) => modal.getByRole('button', { name, exact: true })
  await expect(button('用日线复核')).toHaveCount(0)
  await button('联网查开盘价').click()
  await expect(button('用日线复核')).toBeVisible()
  await page.setViewportSize({ width: 320, height: 650 })
  await expect(button('用日线复核')).toBeInViewport()
  expect(await modal.evaluate((d) => d.scrollTop)).toBe(0)
  expect(count).toBe(0)
  await button('用日线复核').click()
  await expect(button('报价来源')).toHaveAttribute('aria-pressed', 'true')
  await expect(modal).toContainText('两源一致 1 / 5')
  await expect(modal).toContainText('冲突 1 只')
  await expect(modal.locator('.discrepancy')).toContainText('23.12')
  await expect(modal.locator('.discrepancy')).toContainText('23.10')
  await expect(modal).toContainText('仅日线')
  await expect(modal).toContainText('仅快照')
  await expect(modal.getByRole('button', { name: /后复核/ })).toBeDisabled()
  for (const width of [320, 390, 722, 1366]) {
    await page.setViewportSize({ width, height: 890 })
    await expect(button('报价来源')).toBeVisible()
    expect(await modal.evaluate((d) => d.scrollWidth <= d.clientWidth + 1)).toBeTruthy()
    await button('观察区间').click()
    await expect(modal.locator('.discrepancy')).toContainText('报价冲突')
    await expect(modal.locator('.discrepancy .axis')).toHaveCount(0)
    await button('报价来源').click()
  }
  await button('盘前更新版').click()
  await expect(modal).toContainText('两源一致 0 / 3')
  const exported = page.waitForEvent('download')
  await button('导出开盘核对').click()
  const data = await readFile((await (await exported).path())!, 'utf8')
  expect(data).toContain('23.12')
  expect(data).toContain('日线复核时间')
  expect(data).toContain('冲突停判')
  expect(data.trim().split('\n')).toHaveLength(9)
  expect(count).toBe(1)
  expect(errors).toEqual([])
})
