import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { parseConditions, applyConditions, flags } from '../src/conditions'
import type { Market, Stock } from '../src/types'

const rows: Stock[] = [
  {
    long: 76,
    short: 65,
    price: 51,
    pe: 17.5,
    cap: 1e10,
    change: 2.3,
    roe: 20,
    r20: 0.04,
    dd1y: -0.16,
    newsCount: 3,
    patterns: ['beat5', 'maUp'],
    reportDate: { day: '2026-12-01', days: 7 },
  },
  {
    long: 70,
    short: 50,
    price: 9.9,
    pe: -7,
    cap: null,
    change: -2.4,
    r20: -0.045,
    dd1y: null,
    newsChecked: true,
    patterns: ['lo20'],
  },
  { long: null, short: null, r20: null, newsIncomplete: true, pe: null },
] as Stock[]
function query(s: string, m: Market = 'cn') {
  const result = parseConditions(s, m)
  expect(result.error).toBe('')
  return applyConditions(rows, result)
}
test('combined filters apply in order and interpret percentage points consistently', () => {
  const report = query('长期分 ≥ 70，近 20 日涨幅 > 0，有新闻')
  expect(report.trail.map((x) => x.remaining)).toEqual([2, 1, 1])
  expect(report.rows).toEqual([rows[0]])
  expect(query('短期评分不低于65分且20日涨幅=4% 并且 当日涨跌>2%').rows).toEqual([rows[0]])
  expect(query('roe 大于等于 20%，Pe < 18，市值≥100亿元，未来7天有财报').rows).toEqual([rows[0]])
  expect(query('5日跑赢指数，5日线上穿20日线，近1年最大回撤≤16%').rows).toEqual([rows[0]])
  expect(query('近20日涨幅 ≤ −4.5%，股价小于10元，20日新低，新闻条数=0').rows).toEqual([rows[1]])
  expect(query('PE < 35').rows).toEqual([rows[0]])
  expect(query('市值>99亿港元', 'hk').rows).toEqual([rows[0]])
  expect(query('市值>99亿美元', 'us').rows).toEqual([rows[0]])
  expect(query('未来6天有财报').rows).toEqual([])
  expect(query('长期评分在71分以上，最近20日涨幅5%以下').rows).toEqual([rows[0]])
  for (const name of flags) expect(parseConditions(name, 'cn').error, name).toBe('')
})
test('no silent fallback for unparsed commands, mismatched markets, nulls, invalid units or unsupported operators', () => {
  for (const s of [
    '市值>10',
    '股价>10港元',
    'ROE>2亿',
    '长期分>100',
    '未来91天有解禁',
    '成交额>10%',
    '近1年最大回撤<-2%',
    '近1年最大回撤<0.9倍',
    '有新闻，',
    '有新闻 或 有公告',
    '市盈率≤25 且 未来肯定上涨',
    'constructor',
    '市值>1亿元，alert(1)',
    '有新闻，'.repeat(8) + '有新闻',
  ]) {
    const parsed = parseConditions(s, 'cn')
    expect(parsed.error, s).toBeTruthy()
    expect(applyConditions(rows, parsed).rows).toHaveLength(0)
  }
  expect(parseConditions('未来30日解禁', 'hk').error).toBeTruthy()
  expect(query('长期分≤100').rows).toEqual(rows.slice(0, 2))
})

test('one-sentence screen intersects existing filters, blocks invalid exports and persists with a preset', async ({
  page,
}) => {
  await page.goto('/#/screener/cn')
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await button('一句话选股').click()
  const input = page.getByLabel('选股条件句')
  await button('中长期与财报').click()
  await expect(page.locator('.sentence .path button')).toHaveCount(3)
  await page.getByRole('button', { name: /移除条件 营收同比/ }).click()
  await expect(input).not.toHaveValue(/营收/)
  await input.fill('市值>20港元，未知指标')
  await expect(page.locator('.sentence [role=alert]')).toBeVisible()
  await expect(button('导出 CSV')).toBeDisabled()
  await button('保存方案').click()
  await page.getByLabel('筛选方案名').fill('条件句样本')
  await expect(button('保存到A 股')).toBeDisabled()
  const text = '长期分≥0，收盘价>0'
  await input.fill(text)
  await expect(page.locator('.catalog tbody tr').first()).toBeVisible()
  await button('保存到A 股').click()
  const list = page.getByLabel('常用筛选方案')
  await expect(list.locator('option').filter({ hasText: '条件句样本' })).toHaveCount(1)
  await button('重置').click()
  await expect(input).toHaveCount(0)
  await list.selectOption({ label: '条件句样本' })
  await expect(input).toHaveValue(text)
  const d = page.waitForEvent('download')
  await button('导出 CSV').click()
  const csv = await readFile(await (await d).path(), 'utf8')
  expect(csv).toContain('选股条件句')
  expect(csv).toContain(text)
  await page.setViewportSize({ width: 320, height: 820 })
  await page.getByText('支持的条件', { exact: true }).click()
  expect(await page.evaluate(() => document.body.scrollWidth <= 320)).toBe(true)
  await button('一句话选股').click()
  await expect(page.getByText('编辑条件句')).toBeVisible()
  await button('清空条件句').click()
  await expect(page.locator('.sentence')).toHaveCount(0)
  await list.selectOption({ label: '条件句样本' })
  page.once('dialog', (d) => d.accept())
  await page.getByLabel('移除筛选方案').click()
  await expect(list.locator('option').filter({ hasText: '条件句样本' })).toHaveCount(0)
})
