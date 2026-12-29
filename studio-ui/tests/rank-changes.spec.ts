import { test, expect, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import {
  checkedRanks,
  movers,
  arrangeRows,
  inView,
  type Snapshot,
  type RankChanges,
  type Pair,
} from '../src/rankChanges'

const zone = (p: Page) => p.locator('.rank-moves')
const rows = (p: Page) => zone(p).locator('tbody tr')
const errors: string[] = []
test.beforeEach(({ page }) => {
  errors.length = 0
  page.on('pageerror', (error) => errors.push(error.message))
})
test.afterEach(() => expect(errors).toEqual([]))

function comparison(book: Snapshot, h: number, day = ''): RankChanges {
  const { market, asOf, id } = book
  const sorted = book.items.filter((s) => s.periodRanks?.[0] != null)
  const n = sorted.length,
    once = book.items.find((s) => s.periodRanks?.[0] == null)
  const composite: Record<string, Pair> = {},
    price: Record<string, Pair> = {}
  for (const s of sorted) {
    const r = s.periodRanks![h === 5 ? 0 : 1]!
    composite[s.symbol] = r === n ? [null, n, null, null] : [n - r, r, n - r, r]
    price[s.symbol] = r === n ? [null, n, null, null] : [r, r, r, r]
  }
  if (once) price[once.symbol] = composite[once.symbol] = [n, null, null, null]
  const days = ['2024-03-13', '2024-03-12']
  return {
    market,
    id,
    asOf,
    h,
    report: {
      day: day || days[0],
      days,
      created: '2024-03-14T00:00:00Z',
      before: n - 1 + Number(!!once),
      after: n,
      shared: n - 1,
      distance: 2,
      method: 'blend',
      relisted: [],
      oldVersion: !!day,
      price,
      composite,
    },
  }
}

test('deduplicates and validates the two universes, preserves missing and reused symbols', () => {
  const book = {
    market: 'us',
    asOf: '2024-03-15',
    id: 4,
    items: Array.from({ length: 23 }, (_, i) => ({
      symbol: 'Z' + i,
      market: 'us',
      date: '2024-03-15',
      change: 1,
      short: 1,
      periodRanks: i === 22 ? undefined : [i + 1, 22 - i],
    })),
  } as Snapshot
  const view = comparison(book, 5)
  const verify = (v: RankChanges) => checkedRanks(v, book, '5', '', 22)
  expect(verify(view)).toBe(view)
  for (const modify of [
    (v: RankChanges) => (v.h = 63),
    (v: RankChanges) => v.id++,
    (v: RankChanges) => v.report!.shared--,
    (v: RankChanges) => v.report!.days.push(v.asOf),
    (v: RankChanges) => (v.report!.days[1] = '2024-02-30'),
    (v: RankChanges) => (v.report!.price!.Z2[2] = null),
    (v: RankChanges) => (v.report!.composite.Z4[1] = 4),
    (v: RankChanges) => v.report!.relisted.push('Z0'),
    (v: RankChanges) => {
      v.report!.composite.Z0[2] = 20
      v.report!.composite.Z1[2] = 21
    },
  ]) {
    const copy = structuredClone(view)
    modify(copy)
    expect(() => verify(copy)).toThrow()
  }
  const list = movers(view.report!, 'composite', 10, '5', book.items, new Set(['Z1']), book.asOf)
  expect(list.filter((r) => inView(r, 'newTop')).map((r) => r.move)).toEqual([20, 18, 16])
  expect(list.filter((r) => inView(r, 'down'))).toHaveLength(10)
  expect(list.find((r) => r.plan)?.stock.symbol).toBe('Z1')
  expect(list.find((r) => inView(r, 'absent'))?.score).toBeNull()
  expect(list.find((r) => inView(r, 'fresh'))?.move).toBeNull()
  for (const desc of [true, false])
    expect(
      arrangeRows(list, 'move', desc)
        .slice(-2)
        .every((r) => r.move === null),
    ).toBe(true)
  const example = structuredClone(view.report!)
  example.relisted = ['Z0']
  example.shared--
  example.composite.Z0 = [21, 1, null, null]
  for (let i = 1; i <= 20; i++) example.composite['Z' + i][3] = i
  example.price = null
  example.method = null
  verify({ ...view, report: example })
  expect(movers(example, 'composite', 5, '5', book.items.slice(0, 1), new Set(), book.asOf)[0].flag).toBe(
    'unmatched',
  )
})

async function enter(p: Page, modify?: (v: RankChanges) => void | Promise<void>) {
  await p.goto('/')
  await p.locator('.market-card').last().click()
  const stocks = await p.request.get('/api/stocks?m=us', { headers: { 'X-Zhiheng': '1' } })
  expect(stocks.ok()).toBe(true)
  const book: Snapshot = await stocks.json()
  await p.route('**/api/rank_changes?*', async (route) => {
    const q = new URL(route.request().url()).searchParams
    const v = comparison(book, Number(q.get('h')), q.get('day') || '')
    await modify?.(v)
    await route.fulfill({ json: v })
  })
  await p.locator('.board-links').getByRole('button', { name: '排名变化' }).click()
  await expect(zone(p)).toBeVisible()
  return book
}

test('drill down from plans into the chosen horizon, switch sources, export every match', async ({
  page: p,
}) => {
  const book = await enter(p)
  const area = zone(p)
  const n = comparison(book, 5).report!.shared
  await expect(area.locator('.extra-picks .picked')).toContainText('计划候选')
  expect(await rows(p).count()).toBeGreaterThan(0)
  expect(await rows(p).count()).toBeLessThanOrEqual(5)
  await area.locator('.period button').first().click()
  await expect(area.locator('.extra-picks .picked')).toContainText('计划候选')
  await area.locator('.newTop').click()
  const first = rows(p).first()
  await expect(first.locator('.r-before')).toHaveText(String(n))
  await expect(first.locator('.r-after')).toHaveText('1')
  await expect(first.locator('.r-move')).toHaveText('+' + (n - 1))
  const code = await first.getAttribute('data-code')
  await first.locator('.r-after button').click()
  await expect(p.locator('.drawer')).toContainText(code!)
  await expect(p.locator('.drawer .period-line .on')).toContainText('短期')
  await p.getByRole('button', { name: '关闭个股详情' }).click()
  await first.getByRole('checkbox').check()
  await expect(area.locator('.tools')).toContainText('对比 1/4')
  await area.getByRole('button', { name: '本页自选' }).click()
  await expect(p.locator('dialog[open]')).toContainText('加入自选')
  await p.getByRole('button', { name: '关闭分组窗口' }).click()
  await area.getByLabel('名次分界').selectOption('50')
  await area.getByLabel('选择前期收盘日').selectOption('2024-03-12')
  await expect(area.locator('.warn')).toContainText('评分版本不同')
  await expect(rows(p)).toHaveCount(Math.min(15, Math.floor(n / 2)))
  await area.locator('th.r-after button').click()
  await expect(first.locator('.r-after')).toHaveText(String(Math.floor(n / 2)))
  const download = p.waitForEvent('download')
  await area.getByRole('button', { name: '导出 CSV' }).click()
  const saved = await download
  expect(saved.suggestedFilename()).toContain('排名变化-us-5日-2024-03-12-')
  const data = (await readFile(await saved.path(), 'utf8')).trim().split(/\r?\n/).slice(1)
  expect(data).toHaveLength(Math.floor(n / 2))
  for (const row of data) {
    const v = row.slice(1, -1).split('","')
    expect(v[2]).toBe('2024-03-12')
    expect(Number(v[11])).toBe(n)
    expect(Number(v[17]) - Number(v[18])).toBe(Number(v[19]))
    expect(v[20]).toMatch(/新进.*50%/)
  }
  await area.locator('.mode button').last().click()
  await expect(rows(p)).toHaveCount(0)
  await expect(area.getByRole('button', { name: '导出 CSV' })).toBeDisabled()
  await area.locator('.remain').click()
  await expect(first.locator('.r-move')).toHaveText(/^[-+]?0$/)
  if (book.items.some((s) => !s.periodRanks?.[0])) {
    await area.getByRole('button', { name: '查看退出评分池' }).click()
    await expect(rows(p)).toHaveCount(1)
    await expect(first.locator('.r-move')).toHaveText('仅前期有分')
    await expect(first.locator('.r-before')).toContainText('全池')
    await expect(first.locator('.r-after')).toHaveText('—')
  }
})

test('a stalled response, a stale version and a first day never show somebody else’s ranks', async ({
  page: p,
}) => {
  let sent = 0
  let release!: () => void
  const wait = new Promise<void>((resolve) => (release = resolve))
  await enter(p, async (v) => {
    sent++
    if (sent === 1) {
      v.id++
      await wait
    } else if (sent === 2) v.id++
    else if (sent === 3) {
      v.report = null
      v.reason = 'first'
    } else {
      v.report!.price = null
      v.report!.method = null
    }
  })
  await expect.poll(() => sent).toBe(1)
  await zone(p).locator('.period button:not(.on)').click()
  await expect(zone(p)).toContainText('行情有变化')
  await expect(rows(p)).toHaveCount(0)
  await zone(p).getByRole('button', { name: '重新加载' }).click()
  await expect(zone(p)).toContainText('还没有前一期的完整排名')
  await zone(p).locator('.period button:not(.on)').click()
  await expect(rows(p).first()).toBeVisible()
  release()
  await expect(zone(p).locator('.mode button').last()).toBeDisabled()
  await expect(rows(p).first()).toBeVisible()
})

test('movement table and controls stay accessible at phone, tablet and desktop widths', async ({
  page: p,
}) => {
  await enter(p)
  const area = zone(p)
  await expect(rows(p).first()).toBeVisible()
  await p.locator('.theme-btn').click()
  await area.locator('.newTop').click()
  for (const width of [1920, 1366, 1170, 900, 770, 550, 430, 390, 375, 320]) {
    await p.setViewportSize({ width, height: 822 })
    expect(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
    expect(
      await area
        .locator('.topbar,.overview,.status,.totals,.extra-picks,.subbar,.move-scroll,.rank-moves')
        .evaluateAll((ns) => ns.filter((n) => n.scrollWidth > n.clientWidth + 2).map((n) => n.className)),
    ).toEqual([])
    await expect(rows(p).first().locator('.r-move')).toBeVisible()
  }
  await area.locator('summary').click()
  await expect(area.locator('details')).toContainText('筛选不会改变名次')
  await area.locator('.period button:not(.on)').click()
  await expect(rows(p).first()).toBeVisible()
})
