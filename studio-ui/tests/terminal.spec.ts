import { test, expect } from '@playwright/test'
import { aggregate, sma, indicator, overlays } from '../src/technical'
import type { Bar } from '../src/types'

test('bars use Monday weeks and separate year boundaries only for monthly data', () => {
  const daily: Bar[] = [
    ['2025-12-26', 10, 11, 9, 10.8, 120, 5],
    ['2025-12-29', 11, 12, 10, 11.5, 150, 5.5],
    ['2026-01-02', 11.5, 11.7, 9.7, 10.2, 130, null],
    ['2026-01-05', 10.1, 12, 9, 10.8, 170, 6],
  ]
  expect(aggregate(daily, '周K')).toEqual([daily[0], ['2026-01-02', 11, 12, 9.7, 10.2, 280, null], daily[3]])
  expect(aggregate(daily, '月K')).toEqual([
    ['2025-12-29', 10, 12, 9, 11.5, 270, 5.5],
    ['2026-01-05', 11.5, 12, 9, 10.8, 300, 6],
  ])
  expect(daily[0][0]).toBe('2025-12-26')
})
test('numerical indicator values, missing warmup and flat-price conventions', () => {
  const rows: Bar[] = Array.from({ length: 25 }, (_, i) => ['d', 1 + i, 1 + i, 1 + i, 1 + i, 100, null])
  expect(sma([1, 2, 4, 10], 3)).toEqual([null, null, 7 / 3, 16 / 3])
  const boll = overlays(rows, 'BOLL')
  expect(boll[0].points[18]).toBeNull()
  expect(boll[0].points[19]).toEqual(10.5)
  expect(boll[2].points[19]).toBeCloseTo(10.5 - 2 * Math.sqrt(33.25), 7)
  const macd = indicator(rows, 'MACD')
  expect(macd.curves[0].points[1]).toBeCloseTo(2 / 13 - 2 / 27, 10)
  expect(macd.histogram![1]).toBeCloseTo(1.6 * (2 / 13 - 2 / 27), 10)
  expect(indicator(rows, 'KDJ').curves[0].points[8]).toBeCloseTo(200 / 3, 9)
  expect(indicator(rows, 'RSI').curves[2].points[24]).toBe(100)
  expect(indicator(rows, 'VOL').curves[0].points[4]).toBe(100)
  const flat = rows.map(() => rows[0])
  expect(indicator(flat, 'MACD').histogram!.every((n) => !n)).toBe(true)
  expect(indicator(flat, 'KDJ').curves[2].points[8]).toBe(50)
  expect(indicator(flat, 'RSI').curves[0].points[23]).toBe(50)
})

test('linked quote list, shortcuts, crosshair, period selection and three exchanges', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByTitle('打开行情中心').first().click()
  const chart = page.locator('.k-chart')
  await expect(chart.locator('canvas').first()).toBeVisible()
  const chosen = page.getByRole('option', { selected: true })
  const first = await chosen.innerText()
  const day = page.locator('.k-bar > b')
  const last = await day.innerText()
  await chart.hover({ position: { x: 110, y: 90 } })
  await expect(day).not.toHaveText(last)
  await page.getByRole('button', { name: '周K' }).click()
  await page.getByRole('button', { name: 'MACD' }).click()
  await expect(page.locator('.k-sub')).toContainText('DIF')
  await page.keyboard.press('ArrowDown')
  await expect(chosen).not.toHaveText(first)
  await expect(page.locator('.k-sub')).toContainText('DEA')
  await expect(page.getByRole('button', { name: '周K' })).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('F10')
  await expect(page.locator('.drawer')).toContainText('净资产收益率')
  await page.keyboard.press('Escape')
  for (const name of ['美股', '港股', 'A 股']) {
    await page.getByRole('button', { name: '行情切换至' + name }).click()
    await expect(chart.locator('canvas').first()).toBeVisible()
    await page.getByRole('button', { name: '选择行业或排行' }).click()
    const indicator = page.getByRole('combobox', { name: '行情指标' })
    if (!(await indicator.isVisible())) await page.getByRole('button', { name: '选择行业或排行' }).click()
    await indicator.selectOption('cap')
    await page.getByRole('button', { name: '按总市值排序' }).click()
    await page.getByRole('button', { name: '月K' }).click()
    await page.getByRole('button', { name: 'RSI', exact: true }).click()
    await expect(page.locator('.k-sub')).toContainText('RSI12')
    await page.getByRole('button', { name: '更多历史' }).click()
    await expect(
      page.getByRole('button', { name: '近三年' }).or(page.getByText('已显示本机通过核对的全部历史').first()),
    ).toBeVisible()
    await page.getByRole('button', { name: 'BOLL' }).click()
    await expect(page.locator('.k-legend')).toContainText('MID20')
  }
  for (const width of [1440, 1200, 1024, 875, 390]) {
    await page.setViewportSize({ width, height: 800 })
    expect(await page.locator('.content').evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
  }
  expect(errors).toEqual([])
})
test('daily option stays local and reflects the persisted choice', async ({ page }) => {
  await page.route('**/api/check_open', (route) => route.fulfill({ json: { running: false } }))
  await page.goto('/#/sources/cn')
  const toggle = page.getByRole('switch', { name: '三地每日更新' })
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  const scope = page.getByRole('combobox', { name: '逐股新闻' })
  await scope.selectOption('active')
  await expect(page.getByText(/近 20 小时的查询/)).toBeVisible()
  await page.reload()
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  await expect(scope).toHaveValue('active')
  await scope.selectOption('focus')
  await expect(page.getByText(/优先检查计划候选/)).toBeVisible()
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await expect(page.getByText('补查全名录新闻')).toBeVisible()
})

test('minute review is requested on demand, handles stale results and resets on stock switch', async ({
  page,
}) => {
  const calls: string[] = []
  page.on('request', (req) => {
    if (req.url().endsWith('/api/intraday')) calls.push(req.postData()!)
  })
  await page.goto('/#/terminal/cn')
  const daily = page.locator('.k-chart canvas').first()
  const minute = page.locator('.intraday-plot canvas').first()
  await expect(daily).toBeVisible()
  expect(calls.length).toBe(0)
  await page.keyboard.press('F5')
  await expect(minute).toBeVisible()
  await expect(page.locator('.minute-tools')).toContainText('1 分钟采样')
  await expect(page.locator('.minute-tools')).toContainText('本机缓存')
  const caption = page.locator('.minute-data > b').first()
  const closing = await caption.innerText()
  await minute.hover({ position: { x: 100, y: 80 }, force: true })
  await expect(caption).not.toHaveText(closing)
  await page.getByRole('button', { name: '五日', exact: true }).click()
  await expect(page.locator('.minute-tools')).toContainText('5 分钟采样')
  await expect(page.locator('.minute-data')).toContainText('首日前收')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出分时' }).click()
  expect((await download).suggestedFilename()).toContain('5分钟')
  await page.keyboard.press('F5')
  await expect(daily).toBeVisible()
  await page.getByRole('button', { name: '分时', exact: true }).click()
  await expect(minute).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect(daily).toBeVisible()
  await expect(minute).not.toBeVisible()
  expect(calls.length).toBe(3)
  await page.route('**/api/intraday', (r) =>
    r.fulfill({ json: { symbol: 'obsolete', market: 'cn', id: -1 } }),
  )
  await page.keyboard.press('F5')
  await expect(page.locator('.minute-wait')).toContainText('行情版本已变化')
  await page.getByRole('button', { name: '返回 K 线' }).click()
  await expect(daily).toBeVisible()
})

test('event clocks use exchange time, and saved anchors track adjustment changes', async () => {
  const { tapeTime, eventGroups, parseSketches, anchorAt, resolvePoint } = await import('../src/tape')
  const n = {
    precision: 'time',
    published: '2026-07-10T03:45:00+00:00',
    day: '2026-07-10',
  } as import('../src/types').News
  expect(tapeTime('us', n)).toEqual({ day: '2026-07-09', clock: '23:45' })
  expect(tapeTime('cn', n)).toEqual({ day: '2026-07-10', clock: '11:45' })
  expect(tapeTime('us', { ...n, precision: 'date' })).toEqual({ day: '2026-07-10', clock: '' })
  const bounds = { from: 0, to: 1, width: 250, height: 100, high: 120, low: 100 }
  const bars: Bar[] = [
    ['2026-07-09', 100, 110, 100, 105, 400, null],
    ['2026-07-10', 101, 114, 98, 110, 200, null],
  ]
  const map = new Map(bars.map((r, i) => [r[0], i]))
  const point = anchorAt(180, 50, bounds, bars)!
  expect(point).toEqual({ day: '2026-07-10', ratio: 1 })
  expect(resolvePoint(point, bounds, bars, map)?.y).toBe(50)
  bars[1][4] = 115
  expect(resolvePoint(point, bounds, bars, map)?.y).toBe(25)
  expect(parseSketches('{')).toEqual([])
  expect(parseSketches(JSON.stringify([{ start: point, end: {} }, { start: point }, null]))).toEqual([
    { start: point },
  ])
  const note = { day: '2026-07-10', clock: '', title: '报告', source: '模拟', kind: '财报' as const }
  expect(
    eventGroups([{ ...note, day: '2026-07-11' }, note, { ...note, day: '2026-07-09' }], map, bounds),
  ).toHaveLength(2)
  expect(
    eventGroups([note, { ...note, day: '2026-07-09' }], map, { ...bounds, width: 26 })[0].days,
  ).toHaveLength(2)
})

test('K-line link, historical viewport, persistent per-symbol sketch and undo', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/#/terminal/cn')
  await page.getByRole('textbox', { name: '在行情中查找' }).fill('600000')
  await expect(page.locator('.instrument-head')).toContainText('600000.SH')
  const marker = page.locator('button.flag').first()
  await expect(marker).toBeVisible()
  await expect(page.locator('.tape-layer')).toHaveCSS('backdrop-filter', 'none')
  await marker.click()
  const list = page.getByRole('complementary', { name: '日线事件' })
  await expect(list).toContainText('回购股份（测试）')
  await expect(list.getByText('回购股份（测试）')).toHaveAttribute('href', 'https://example.com/disclosure')
  await list.getByRole('button', { name: '全部日期' }).click()
  await list.getByRole('button', { name: '财报' }).click()
  await expect(list).toContainText('年报')
  await expect(list).toContainText('无对应日线')
  const day = page.locator('.k-bar > b')
  const last = await day.innerText()
  await list.getByRole('button', { name: '定位' }).first().click()
  await expect(day).not.toHaveText(last)
  await page.getByRole('button', { name: '画线', exact: true }).click()
  const draw = page.locator('.draw-hit')
  await draw.click({ position: { x: 123, y: 52 } })
  await page.getByRole('button', { name: '趋势', exact: true }).click()
  await draw.click({ position: { x: 35, y: 98 } })
  await draw.click({ position: { x: 240, y: 78 } })
  await page.getByRole('button', { name: '完成', exact: true }).click()
  await expect(page.locator('.strokes line')).toHaveCount(2)
  await page.getByRole('button', { name: '周K' }).click()
  await expect(page.locator('.strokes')).toHaveCount(0)
  await page.getByRole('button', { name: '日K' }).click()
  await expect(page.locator('.strokes line')).toHaveCount(2)
  await page.getByRole('textbox', { name: '在行情中查找' }).fill('600001')
  await expect(page.locator('.instrument-head')).toContainText('600001.SH')
  await expect(page.locator('.strokes')).toHaveCount(0)
  await page.getByRole('textbox', { name: '在行情中查找' }).fill('600000')
  await expect(page.locator('.strokes line')).toHaveCount(2)
  await page.getByRole('button', { name: '画线', exact: true }).click()
  await page.getByRole('button', { name: '撤销画线' }).click()
  await expect(page.locator('.strokes line')).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(draw).toHaveCount(0)
  expect(errors).toEqual([])
})

test('benchmark sessions align index curves without interpolating holes or shifting endpoints', async () => {
  const { rebase } = await import('../src/indices')
  const sample = (name: string, skip = -1) =>
    ({
      name,
      date: 'd5',
      series: [10, 12, 10, 12, 8, 11].flatMap((v, i) => (i === skip ? [] : [['d' + i, v]])),
    }) as import('../src/indices').IndexRecord
  const a = sample('A'),
    b = sample('B', 2),
    c = sample('C', 0),
    d = sample('D', 5)
  const r = rebase([a, b, c, d], a, 5, 'd5')
  expect(r.gaps).toEqual(['C', 'D'])
  expect(r.series[0].net).toBeCloseTo(0.1)
  expect(r.series[0].drawdown).toBeCloseTo(-1 / 3)
  expect(r.series[1].values[2]).toBeNull()
  expect(r.series[1].missing).toBe(1)
  expect(r.series[1].drawdown).toBeNull()
  expect(rebase([a], a, 5, 'd6').series).toEqual([])
  expect(rebase([a], a, 20, 'd5').series).toEqual([])
})

test('F2 opens index charts, changes markets, compares close returns and exports', async ({ page }) => {
  await page.goto('/#/terminal/cn')
  await expect(page.locator('.quote-workspace')).toBeVisible()
  await page.keyboard.press('F2')
  const board = page.locator('.indices-board')
  await expect(board.locator('.index-value')).toContainText('沪深 300')
  await expect(board.locator('.k-chart canvas').first()).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect(board.locator('.index-value')).toContainText('上证综指')
  await board.getByText('周K', { exact: true }).click()
  await board.getByText('涨跌对照', { exact: true }).click()
  await expect(board.locator('.relative-chart canvas').first()).toBeVisible()
  await expect(board.locator('tbody tr')).toHaveCount(4)
  await board.locator('.index-line').first().click()
  await expect(board.locator('tbody tr')).toHaveCount(3)
  await board.getByRole('button', { name: '252 日' }).click()
  const download = page.waitForEvent('download')
  await board.getByTitle('导出对照').click()
  expect((await download).suggestedFilename()).toContain('252')
  await page.locator('.ticker-strip button').last().click()
  await expect(board.locator('aside')).toContainText('标普 500')
  await expect(board.locator('aside')).not.toContainText('沪深 300')
  await board.getByText('K 线', { exact: true }).click()
  await expect(board.locator('.k-chart canvas').first()).toBeVisible()
  for (const width of [1240, 901, 390, 320]) {
    await page.setViewportSize({ width, height: 820 })
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width)
  }
})
