import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import {
  batchCurves,
  batchExport,
  matchingBatch,
  totalsAt,
  type BatchPath,
  type BatchPoint,
} from '../src/batchPath'
import { priceIssue, type OpeningRow } from '../src/opening'
import type { Edition } from '../src/types'

function reference(h = 5): Edition {
  const meta = {
    who: '股票样本',
    market: 'cn',
    horizon: h,
    day: '2026-12-24',
    entry: '2026-12-25',
    expires: h === 5 ? '2026-12-31' : '2027-04-01',
    id: 10,
    created: '2026-12-24T08:14:00+00:00',
    budget: 5000,
    independent: true,
    label: '跟踪中',
    due: false,
  }
  const item = {
    symbol: '600001.SH',
    name: '测试企业',
    shares: 100,
    low: 9.5,
    high: 10.2,
    costBps: 30,
    observation: { last: '2026-12-29' },
  }
  return {
    ...meta,
    items: [item, { ...item, symbol: '600002.SH', name: '观察样本', shares: 0, why: '仅限观察' }],
  } as unknown as Edition
}
function response(ref: Edition, version = 7): BatchPath {
  function bar(day: string, i: number, gap: boolean): BatchPoint {
    const base = {
      state: 'active',
      close: 10.1,
      net: 0.04,
      stressed: 0.038,
      gross: 0.043,
      sinceFirst: 0,
      index: 0.01,
      inside: true,
      invalidOn: null,
      reviewOn: null,
    }
    const one = { ...base, inside: false }
    const absent = {
      ...one,
      state: 'stale',
      close: null,
      net: null,
      index: null,
      stressed: null,
      gross: null,
      sinceFirst: null,
      inside: null,
    }
    const n = (value: number) => (gap ? null : value)
    const shift = i === 0 ? 0 : 0.01
    return {
      day,
      sequence: i + 1,
      known: !gap,
      priced: gap ? 1 : 2,
      matched: gap ? 1 : 2,
      items: [{ ...base, net: 0.04 + shift * 2, stressed: 0.038 + shift * 2 }, gap ? absent : one],
      portfolio: 0.008 + shift * 0.4,
      benchmark: 0.002,
      exposure: 1000,
      funded: 1,
      triggered: 1,
      label: '跟踪中',
      all: n(0.04 + shift),
      index: n(0.01),
      band: n(0.02 + shift),
      bandIndex: n(0.005),
      stressed: n(0.038 + shift),
      bandStressed: n(0.019 + shift),
    }
  }
  return {
    market: ref.market,
    day: ref.day,
    horizon: ref.horizon,
    entry: ref.entry,
    expires: ref.expires,
    edition: ref.id,
    through: '2026-12-29',
    computed: '2026-12-29T10:01:00Z',
    opened: true,
    version,
    items: ref.items.map((v, i) => ({
      symbol: v.symbol,
      previous: 9.9,
      open: i ? 10.6 : 10,
      firstClose: 10.1,
      inside: i === 0,
      gap: 0.01,
      session: 0.01,
    })),
    rows: [bar('2026-12-25', 0, false), bar('2026-12-28', 1, true), bar('2026-12-29', 2, false)],
  }
}

test('the curve breaks at missing observations, and stress never rescales actual budgets', () => {
  const ref = reference(),
    data = response(ref)
  expect(matchingBatch(data, ref, 7)).toBe(true)
  const curve = batchCurves(data, 'all', false)
  expect(curve.value.path.match(/M/g)).toHaveLength(2)
  expect(curve.base.path).not.toContain('L')
  expect(curve.values[1]).toEqual({ value: null, base: null, active: null })
  expect(totalsAt(data.rows[0], 'band', true).value).toBeCloseTo(0.019)
  expect(totalsAt(data.rows[0], 'band', false).active).toBeCloseTo(0.015)
  expect(totalsAt(data.rows[1], 'portfolio', true)).toEqual(totalsAt(data.rows[1], 'portfolio', false))
  expect(batchCurves(data, 'portfolio', true).value.path.match(/L/g)).toHaveLength(2)
  const file = batchExport(ref, data)
  expect(file.rows).toHaveLength(6)
  for (const line of file.rows) expect(line).toHaveLength(file.labels.length)
  const first = { ...data, through: data.entry, rows: [data.rows[0]] }
  expect(batchCurves(first, 'all', true).x(0)).toBe(500)
  expect(matchingBatch(first, ref, 7)).toBe(true)
})

test('mixed editions, stale snapshots, missing dates and silent zero fills are rejected', () => {
  const record = reference(),
    data = response(record)
  expect(matchingBatch(data, record, 8)).toBe(false)
  expect(matchingBatch({ ...data, edition: 11 }, record, 7)).toBe(false)
  expect(matchingBatch({ ...data, through: record.expires }, record, 7)).toBe(false)
  expect(matchingBatch({ ...data, items: [...data.items].reverse() }, record, 7)).toBe(false)
  for (const broken of [{ sequence: 3 }, { day: data.entry }, { matched: 2 }, { band: 0 }, { known: true }]) {
    const copy = structuredClone(data)
    Object.assign(copy.rows[1], broken)
    expect(matchingBatch(copy, record, 7)).toBe(false)
  }
  expect(priceIssue({ result: 'adjusted' } as OpeningRow)).toContain('无法确定原因')
  expect(priceIssue({ result: 'conflict' } as OpeningRow)).toContain('分歧')
  expect(priceIssue({ result: 'unread', exDate: { estimated: true } } as OpeningRow)).toContain('预估')
})

async function prepare(page: Page, stale = false) {
  let calls = 0
  await page.route('**/api/forward?*', async (route) => {
    const answer = await route.fetch()
    const source = await answer.json()
    await route.fulfill({
      response: answer,
      json: { ...source, count: 1, rows: [reference(Number(source.horizon))] },
    })
  })
  await page.route('**/api/batch_path?*', async (route) => {
    const args = new URL(route.request().url()).searchParams
    const data = response(reference(Number(args.get('h'))), Number(args.get('version')))
    if (stale && !calls) data.version++
    calls++
    await route.fulfill({ json: data })
  })
  await page.goto('/#/journal/cn')
  await page.getByRole('button', { name: '逐日复盘' }).click()
  return page.locator('.batch-path')
}

test('chart, prices, amounts and CSV remain synchronized on small screens', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const panel = await prepare(page)
  const summary = panel.locator('.reading')
  await expect(summary).toContainText('2026-12-29')
  await expect(summary).toContainText('+5.00%')
  await panel.getByLabel('前一个收盘日').click()
  await expect(summary).toContainText('2026-12-28')
  await expect(summary).toContainText('该日留空')
  await expect(panel.locator('.mark-grid tbody tr').last()).toContainText('缺当日价')
  await panel.getByRole('button', { name: '模拟资金' }).click()
  await expect(summary).toContainText('模拟触发 1 / 1 只')
  await expect(summary).toContainText('+1.20%')
  await panel.getByRole('button', { name: '只算区间内' }).click()
  await panel.getByRole('checkbox', { name: /往返再加/ }).check()
  await panel.getByLabel('选择复盘收盘日').press('Home')
  await expect(summary).toContainText('+1.90%')
  await expect(summary).toContainText('+0.50%')
  await panel.getByRole('button', { name: '查看分段 · 观察样本' }).click()
  await expect(panel.locator('.split-details')).toContainText('仅限观察')
  const save = page.waitForEvent('download')
  await panel.getByRole('button', { name: '导出逐日数据' }).click()
  const lines = (await readFile(await (await save).path(), 'utf8')).trim().split('\r\n')
  expect(lines).toHaveLength(7)
  expect(lines[0]).toContain('模拟资金回报')
  expect(lines[4]).toContain('缺当日价')
  for (const width of [1440, 1040, 875, 640, 390, 320]) {
    await page.setViewportSize({ width, height: 844 })
    expect(await page.evaluate(() => document.body.scrollWidth)).toBe(width)
    expect(
      await panel
        .locator(
          '.reading,.chart-area,.steps,.path-pick,.numbers,.path-heading,.path-actions,.mark-grid .table-scroll',
        )
        .evaluateAll((a) => a.filter((t) => t.clientWidth > 0 && t.scrollWidth > t.clientWidth + 1).length),
    ).toBe(0)
  }
  expect(errors).toEqual([])
})

test('the opening dialog separates a pre-open distribution clue from conflicting quotes', async ({
  page,
}) => {
  await page.route('**/api/opening_review?*', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    const group = data.lists.first
    const item = group.items[0]
    item.exDate = { observed: '2026-12-23T10:03:00Z', source: '合成分红日历', estimated: true }
    item.result = 'adjusted'
    group.items.push({
      ...item,
      exDate: undefined,
      symbol: '600008.SH',
      name: '另一样本',
      result: 'conflict',
    })
    await route.fulfill({ response, json: data })
  })
  await page.goto('/')
  await page.getByRole('button', { name: '开盘核对', exact: true }).click()
  const modal = page.getByRole('dialog', { name: '首日开盘核对' })
  const notes = modal.getByRole('region', { name: '核价说明' })
  await expect(notes).toContainText('合成分红日历')
  await expect(notes).toContainText('预估除权除息线索')
  await expect(notes).toContainText('分歧')
  const start = page.waitForEvent('download')
  await modal.getByLabel('导出开盘核对').click()
  const csv = await readFile(await (await start).path(), 'utf8')
  expect(csv).toContain('合成分红日历')
  expect(csv).toContain('口径待核')
  expect(csv).toContain('报价冲突')
})

test('a changed market version clears the previous chart and enables retry', async ({ page }) => {
  const panel = await prepare(page, true)
  await expect(panel).toContainText('批次、行情或核价结果有变化')
  await expect(panel.locator('.chart-area')).toHaveCount(0)
  await expect(panel.getByRole('button', { name: '导出逐日数据' })).toBeDisabled()
  await panel.getByRole('button', { name: '重试' }).click()
  await expect(panel.locator('.reading')).toContainText('2026-12-29')
})

test('the overview links to the exact local edition without starting any live price requests', async ({
  page,
}) => {
  let calls = 0
  page.on('request', (r) => {
    if (/opening_(quote|verify)/.test(r.url())) calls++
  })
  await page.goto('/')
  const btn = page.getByRole('button', { name: '查看本期逐日复盘', exact: true }).first()
  await expect(btn).toBeVisible()
  const day = (await btn.getAttribute('title'))?.match(/\d{4}-\d{2}-\d{2}/)?.[0]
  expect(day).toBeTruthy()
  await btn.click()
  const panel = page.locator('.batch-path')
  await expect(panel.locator('.steps')).toBeVisible()
  await expect(panel.getByLabel('选择首版信号日')).toHaveValue(day!)
  await panel.getByRole('button', { name: '开盘核对', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '首日开盘核对' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('combobox')).toHaveValue(day!)
  expect(calls).toBe(0)
})
