import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import type { FilingResults, Log, Metric, Results, Tape } from '../src/sorting'
import type { Home, Horizon } from '../src/types'
import { entryLabels, type EntryStudy } from '../src/opening'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const failures: string[] = []
test.beforeEach(({ page }) => {
  failures.length = 0
  page.on('pageerror', (e) => failures.push(e.message))
})
test.afterEach(() => expect(failures).toEqual([]))
async function show(page: Page) {
  await page.goto('/')
  await page.locator('.market-card').last().click()
  await page.locator('.period button').last().click()
  await page.locator('.nav-link').filter({ hasText: '历史验证' }).click()
  await button(page, '排序对照').click()
  await expect(page.getByRole('group', { name: '排序研究内容' })).toBeVisible()
}

const first = '2025-01-02',
  end = '2026-12-24'
function conditions(h: Horizon) {
  const offsets = Array.from({ length: Number(h) }, (_, i) => ({
    start: i ? '2025-01-03' : first,
    end,
    cycles: 12,
    cashOnly: 1,
    hold: 0.03,
  }))
  function metric(delta: number): Metric {
    return {
      annual: 0.09,
      stress: 0.06 + delta,
      hard: 0.04 + delta,
      difference: delta,
      drawdown: -0.3,
      worst: -0.45,
      fill: 0.97,
      locked: 0,
      indexWins: 3,
      hardWins: 2,
      referenceWins: 1,
      positive: 4,
      series: offsets.map(() => 0.06 + delta),
      floor: offsets.map(() => 0.04 + delta / 2),
    }
  }
  function make(delta: number) {
    return {
      offsets,
      hold: 0.03,
      interval: 0.02,
      slots: 10,
      methods: { blend: metric(0), defensive: metric(delta), equal: metric(-0.02) },
    }
  }
  return { ten: make(0.02), five: make(-0.01), window: make(0.01) }
}
function report(): Results {
  const leg = {
    annual: 0.1,
    stressAnnual: 0.08,
    hardAnnual: 0.07,
    worst: -0.3,
    locked: 0.01,
    wins: 2,
    turnover: 50,
  }
  const scope: Tape = {
    asOf: end,
    symbols: 810,
    tests: { '5': conditions('5'), '63': conditions('63') },
    turnover: {
      start: first,
      end,
      hold: 0.04,
      count: 5,
      paired: 0.02,
      direct: leg,
      keep: { ...leg, turnover: 25 },
    },
  }
  return {
    created: end,
    stale: true,
    version: 1,
    asOf: end,
    index: '模拟价格指数',
    cost: 15,
    extra: 20,
    scopes: { full: scope, wide: { ...scope, symbols: 5190 } },
    note: '',
    checks: { '5': { equal: ['未达标准'] }, '63': { defensive: ['当前股票池回撤加深'] } },
  }
}

function filing(): FilingResults {
  const row = { net: 0.1, stress: 0.06, difference: 0, wins: 0, indexWins: 3, worst: -0.3 }
  const detail = {
    seen: 60,
    included: 44,
    coverage: 0.77,
    includedCoverage: 0.81,
    hold: 0.01,
    least: 1,
    most: 2,
    first,
    last: end,
    end,
    count: 63,
    minimum: 4,
    sufficient: false,
    methods: { blend: row, growth: { ...row, difference: 0.027, wins: 41 } },
  }
  const stats = {
    start: first,
    end,
    blend: 0.06,
    growth: 0.08,
    difference: 0.02,
    wins: 50,
    indexWins: 34,
    hold: 0.05,
    drawdown: -0.22,
    referenceDrawdown: -0.29,
  }
  return {
    asOf: end,
    stale: false,
    source: '模拟披露',
    through: end,
    note: '',
    required: 0.7,
    cost: 15,
    extra: 20,
    weights: { '5': { growth: 5, quality: 8 }, '63': { growth: 18, quality: 20 } },
    scopes: {
      full: {
        symbols: 543,
        asOf: end,
        records: 950,
        periods: { '5': { ...detail, sufficient: true, count: 5 }, '63': detail },
        eras: { early: { ten: stats, five: { ...stats, wins: 11 }, window: stats } },
      },
    },
  }
}

function ranking(): Log {
  const b = { day: end, entry: '2026-12-28', expires: '2027-03-30', independent: true }
  const keys = Array.from({ length: 10 }, (_, i) => 'SIM' + i)
  return {
    through: end,
    periods: [{ ...b, status: 'waiting' }],
    detail: null,
    summary: null,
    count: 0,
    missing: 0,
    selected: {
      ...b,
      cost: 15,
      extra: 20,
      revision: 't1',
      created: '2026-12-24T20:00:00Z',
      method: 'blend',
      universe: 24,
      top: { blend: keys, rule: [...keys].reverse() },
      pool: Object.fromEntries(
        keys.map((s, i) => [s, { name: '模拟企业' + i, available: i !== 9, price: 5 + i }]),
      ),
    },
  }
}

test('home switches between candidates and evidence without downloading stock drawers', async ({ page }) => {
  let calls = 0,
    fetches = 0
  page.on('request', (req) => {
    if (req.url().includes('/api/preview_closes?')) calls++
    if (req.url().includes('/api/stock?')) fetches++
  })
  await page.route('**/api/home', async (r) => {
    const data: Home = await (await r.fetch()).json()
    for (const m of Object.values(data.markets)) {
      for (const basket of Object.values(m.plans)) {
        for (const p of basket.items)
          p.comparison = {
            method: 'blend',
            total: 25,
            places: { rule: 3, momentum: 23, tree: 5, rolling: 11, blend: 1, equal: 4, defensive: 7 },
          }
      }
    }
    await r.fulfill({ json: data })
  })
  await page.goto('/')
  const card = page.locator('.plan-preview')
  const curve = card.getByRole('slider')
  await expect(curve).toBeVisible()
  const initial = calls
  await card.locator('.legend button').click()
  await expect(curve).toHaveAttribute('aria-label', '区间涨跌幅对比')
  await curve.focus()
  await curve.press('Home')
  await curve.press('ArrowRight')
  await expect(curve).toHaveAttribute('aria-valuenow', '1')
  const rows = page.locator('.plan-board .candidate')
  await rows.first().focus()
  await rows.first().press('ArrowDown')
  await expect(rows.nth(1)).toBeFocused()
  await expect(rows.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(card.locator('h2')).toHaveText(await rows.nth(1).locator('.ticker b').innerText())
  await button(page, '核查').click()
  await expect(card.locator('.candidate-check .item')).toHaveCount(3)
  await button(page, '排名').click()
  await expect(card.locator('.rank-gap')).toContainText('相差 20 位')
  expect(calls).toBe(initial)
  expect(fetches).toBe(0)
  await card.getByRole('button', { name: '排序对照' }).click()
  await expect(page.locator('.sorting-study')).toBeVisible()
})

test('changed chart version is rejected and the same basket can retry', async ({ page }) => {
  await page.route(
    '**/api/preview_closes?*',
    (r) => r.fulfill({ json: { id: -1, market: 'cn', series: {} } }),
    { times: 1 },
  )
  await page.goto('/')
  await button(page, '重试加载走势').click()
  await expect(page.locator('.candidate-chart')).toBeVisible()
})

test('pair matrix and comparison share one price preview and keep the watch list intact', async ({
  page,
}) => {
  let calls = 0
  page.on('request', (r) => {
    if (r.url().includes('/api/preview_closes?')) calls++
  })
  await page.goto('/')
  const trigger = button(page, '候选联动')
  await trigger.click()
  const initial = calls
  const sheet = page.getByRole('dialog', { name: '候选联动' })
  await expect(sheet).toBeVisible()
  const table = sheet.getByRole('table')
  const cells = table.locator('td button')
  await expect(table.locator('button[aria-pressed="true"]')).toHaveCount(2)
  const other = table.locator('button[aria-pressed="false"]').first()
  if (await other.count()) await other.click()
  else await cells.first().click()
  await expect(table.locator('button[aria-pressed="true"]')).toHaveCount(2)
  await sheet.getByRole('button', { name: '20日', exact: true }).click()
  await expect(sheet.getByRole('slider')).toHaveAttribute('aria-valuemax', '20')
  await page.setViewportSize({ width: 320, height: 688 })
  expect(await sheet.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(1)
  await page.keyboard.press('Escape')
  await expect(sheet).toBeHidden()
  await expect(trigger).toBeFocused()
  expect(calls).toBe(initial)
})

test('missing local experiments have usable empty states and do not start an update', async ({ page }) => {
  await show(page)
  await expect(page.locator('.sorting-study')).toContainText('还没有排序对照记录')
  await button(page, '财报增量').click()
  await expect(page.locator('.filing-study')).toContainText('尚无财报增量对照')
  await button(page, '发布后跟踪').click()
  await expect(page.getByText('还没有开盘前锁定的排名')).toBeVisible()
})

test('paired comparison keeps horizon, baseline, offset, costs and export consistent', async ({ page }) => {
  await page.route('**/api/sorting?*', (r) => r.fulfill({ json: { report: report() } }))
  await show(page)
  await expect(page.locator('.sorting-study .caution')).toContainText('对照沿用')
  await expect(page.locator('.review-info')).toContainText('当前股票池回撤加深')
  await expect(page.locator('.bars button')).toHaveCount(63)
  await button(page, '下一组起点').click()
  await expect(page.locator('.focus-step')).toContainText('第 2 组')
  await page.locator('.bars button').nth(1).press('ArrowRight')
  await expect(page.locator('.focus-step')).toContainText('第 3 组')
  await page.getByLabel('期末滞留也按零计').check()
  await expect(page.locator('.detail-numbers')).toContainText('+1.00 个百分点')
  await page.getByLabel('持仓与开盘条件').selectOption('five')
  await expect(page.locator('.detail-numbers')).toContainText('-0.50 个百分点')
  await expect(page.locator('.focus-step')).toContainText('第 1 组')
  await button(page, '当前股票池').click()
  await expect(page.locator('.study-meta')).toContainText('5,190')
  await expect(button(page, '2023 年以来')).toBeDisabled()
  const file = page.waitForEvent('download')
  await button(page, '导出起点明细').click()
  const csv = await readFile(await (await file).path(), 'utf8')
  expect(csv.trim().split(/\r?\n/)).toHaveLength(190)
  expect(csv).toContain('前 5 名')
  await page.locator('.period button').first().click()
  await expect(page.locator('.bars button')).toHaveCount(5)
  await expect(page.locator('.turnover')).toContainText('25.0 倍')
})

test('earnings and frozen lists separate short observations from annualized results at narrow widths', async ({
  page,
}) => {
  await page.route('**/api/sorting_reports?*', (r) => r.fulfill({ json: { report: filing() } }))
  await page.route('**/api/sorting_log?*', (r) => r.fulfill({ json: { report: ranking() } }))
  await show(page)
  await button(page, '财报增量').click()
  const table = page.getByRole('table', { name: '财报增量比较' })
  await expect(table).toContainText('加压累计')
  await expect(table).toContainText('41 / 63')
  await page.getByLabel('增长复核持仓条件').selectOption('five')
  await expect(page.locator('.era-study')).toContainText('11 / 63')
  await page.setViewportSize({ width: 320, height: 720 })
  const width = () => page.locator('#workspace').evaluate((el) => el.scrollWidth - el.clientWidth)
  expect(await width()).toBeLessThanOrEqual(1)
  await button(page, '发布后跟踪').click()
  await expect(page.locator('.traces')).toContainText('未到期结果留空')
  await page.locator('.log-table').getByRole('button', { name: '量价规则' }).click()
  const firstRow = page.locator('.frozen-item').first()
  await expect(firstRow).toContainText('SIM9')
  await expect(firstRow).toBeDisabled()
  const download = page.waitForEvent('download')
  await button(page, '导出首份名单').click()
  const csv = await readFile(await (await download).path(), 'utf8')
  expect(csv.trim().split(/\r?\n/)).toHaveLength(21)
  expect(await width()).toBeLessThanOrEqual(1)
})

test('planned names, reviewed ranks and missing slots all stay in the matched comparison', async ({
  page,
}) => {
  await page.route('**/api/sorting_log?*', async (r) => {
    const v = ranking()
    if (new URL(r.request().url()).searchParams.get('stages') === '1') {
      const base = v.selected.top.blend
      Object.assign(v.selected, {
        reviewed: 13,
        slots: 5,
        top: {
          primary: base.slice(0, 5),
          filtered: base.slice(1, 6),
          composite: base.slice(2, 7),
          planned: base.slice(6, 8),
        },
      })
    }
    await r.fulfill({ json: { report: v } })
  })
  await show(page)
  await button(page, '发布后跟踪').click()
  await button(page, '计划分步').click()
  await expect(page.locator('.traces')).toContainText('同一批 13 只')
  await expect(page.locator('.frozen-list')).toContainText('3 个名额保留现金')
  await expect(page.locator('.stage-change')).toContainText('未再入选的 4 只')
  await expect(page.locator('.new-label')).toHaveCount(1)
  await expect(page.locator('.frozen-item')).toHaveCount(2)
  await page.setViewportSize({ width: 320, height: 720 })
  const download = page.waitForEvent('download')
  await button(page, '导出首份名单').click()
  const csv = await readFile(await (await download).path(), 'utf8')
  expect(csv.trim().split(/\r?\n/)).toHaveLength(21)
  expect(csv.match(/保留现金/g)).toHaveLength(3)
  await page.locator('.log-table').getByRole('button', { name: '候选内量价' }).click()
  await expect(page.locator('.frozen-item').first()).toContainText('SIM1')
  expect(
    await page.locator('#workspace').evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1)
  await button(page, '量价前十').click()
  await expect(page.locator('.frozen-item')).toHaveCount(10)
})

test('opening scenarios respect the frozen share cap, costs, blocked orders, and first open', async ({
  page,
}) => {
  let posted = 0
  page.on('request', (r) => {
    if (r.method() === 'POST') posted++
  })
  await page.route('**/api/home', async (route) => {
    const data: Home = await (await route.fetch()).json()
    const d = data.markets.cn
    d.stale = false
    d.coverage.provisional = false
    d.clock.verified = true
    for (const [i, p] of d.plans['63'].items.entries()) {
      p.opening = i === 1 ? '2001-02-01T09:30:00+08:00' : '2099-01-01T09:30:00+08:00'
      p.price = 10
      p.costBps = 30
      Object.assign(p.levels, { low: 9.9, high: 10.1, invalid: 9, review: 12 })
      Object.assign(p.sizing, { shares: 100, reason: '', cost: 1013.03, riskBudget: 155 })
      p.blockers = []
      p.status = i === 2 ? 'observe' : 'paper'
    }
    await route.fulfill({ json: data })
  })
  await page.goto('/#/dashboard/cn')
  await page.locator('.period button').last().click()
  const trigger = page.locator('.plan-preview').getByRole('button', { name: '开盘试算' })
  await trigger.click()
  const modal = page.getByRole('dialog', { name: '开盘试算' })
  const val = modal.getByRole('textbox', { name: '假设开盘价' })
  await expect(val).toHaveValue('10.00')
  await expect(modal.locator('.figures strong').last()).toHaveText('1,003.00')
  await expect(modal.locator('.outcome').nth(1)).toContainText('-103.00')
  await modal.getByRole('checkbox').check()
  await button(page, '上沿').click()
  await expect(modal.locator('.figures strong').last()).toHaveText('1,015.05')
  await expect(modal).toContainText('比原预留多 2.02')
  await modal.getByRole('slider').press('ArrowRight')
  await expect(val).toHaveValue('10.11')
  await expect(modal).toContainText('放弃本次模拟')
  await expect(modal.locator('.figures strong').first()).toHaveText('0')
  await expect(modal.locator('.outcome')).toHaveCount(0)
  for (const v of ['', 'NaN', '-1', '0', '10.001', '1e1']) {
    await val.fill(v)
    await expect(val).toHaveAttribute('aria-invalid', 'true')
    await expect(modal.locator('.figures strong').last()).toHaveText('0.00')
  }
  await button(page, '下沿').click()
  await expect(modal.locator('.figures strong').first()).toHaveText('100')
  await page.keyboard.press('Escape')
  await expect(modal).toHaveCount(0)
  for (const [i, reason] of [
    [1, '已过首次开盘窗口'],
    [2, '计划仅供观察'],
  ] as const) {
    await page.locator('.plan-row.candidate').nth(i).click()
    await trigger.click()
    await expect(modal).toContainText(reason)
    await expect(modal.locator('.figures strong').first()).toHaveText('0')
    await button(page, '关闭试算').click()
  }
  expect(posted).toBe(0)
})

test('opening history separates timing, rank concentration and same-count controls', async ({ page }) => {
  const sample = report()
  const build = (n: number): EntryStudy => ({
    annualized: true,
    start: first,
    end,
    hold: 0.03,
    n,
    cycles: 12,
    arms: Object.fromEntries(
      Object.keys(entryLabels).map((name, i) => [
        name,
        {
          regular: 0.05,
          stress: 0.05 - i * 0.012,
          hard: 0.01,
          worst: i === 5 ? -0.8 : -0.3,
          count: 400,
          offered: 500,
          fill: 0.8,
          locked: 1,
          edge: -i * 0.012,
          better: 1,
          beats: 2,
        },
      ]),
    ) as EntryStudy['arms'],
    confirmation: 0.001,
    confirmWins: 3,
    matched: -0.003,
    matchedWins: 2,
    ordered: 1,
  })
  sample.scopes.full!.entryReview = { '5': build(5), '63': build(63) }
  await page.route('**/api/sorting?*', (r) => r.fulfill({ json: { report: sample } }))
  await page.goto('/')
  await page.locator('.period button').last().click()
  await button(page, '开盘核对').click()
  await button(page, '历史入场对照').click()
  const area = page.locator('.entry-study')
  await expect(area.getByText('入场时间', { exact: true })).toBeVisible()
  await expect(area.locator('.insights')).toContainText('-0.30 个百分点')
  await expect(area.locator('.insights')).toContainText('2 / 63 组改善')
  await expect(area.getByRole('button', { name: '当前股票池' })).toBeDisabled()
  await area.getByText('只设上限').click()
  await expect(area.locator('.facts')).toContainText('低于下沿也纳入')
  await button(page, '名次分组').click()
  await expect(area.locator('.facts')).toContainText('-80.00%')
  await expect(area.locator('.insights')).toContainText('1 / 63 组')
  await page.locator('.period button').first().click()
  await expect(area.locator('.insights')).toContainText('1 / 5 组')
  for (const width of [320, 390, 900, 1200]) {
    await page.setViewportSize({ width, height: 810 })
    expect(await area.evaluate((d) => d.clientWidth + 1 >= d.scrollWidth)).toBeTruthy()
  }
  const download = page.waitForEvent('download')
  await button(page, '导出本组对照').click()
  const path = await (await download).path()
  const content = await readFile(path!, 'utf8')
  expect(content).toContain('确认位置后移 4 位')
  expect(content.trim().split('\n')).toHaveLength(14)
})

test('scenario link goes to the matching horizon with paired exits and narrow layout', async ({ page }) => {
  await page.route('**/api/sorting?*', async (route) => {
    const data = report()
    function study(n: number) {
      return {
        n,
        minCycles: 7,
        before: 0.03,
        after: 0.015,
        baseDrawdown: -0.4,
        drawdown: -0.3,
        baseHard: 0.02,
        hard: 0.012,
        edge: -0.013,
        better: 2,
        beats: 3,
        hold: 0.025,
        events: {
          entries: 750,
          broken: 300,
          blocked: 20,
          sold: 298,
          below: 240,
          paired: 275,
          recovered: 160,
          avoided: 102,
          saved: 4,
          missed: 7,
        },
      }
    }
    data.scopes.full!.exitReview = { '5': study(5), '63': study(63) }
    data.scopes.wide!.exitReview = { '5': study(5), '63': study(63) }
    await route.fulfill({ json: { report: data } })
  })
  await page.goto('/')
  await page.locator('.period button').first().click()
  await button(page, '开盘试算').click()
  await page.setViewportSize({ width: 320, height: 760 })
  await button(page, '查看跌破失效线后的历史表现').click()
  const panel = page.getByRole('region', { name: '提前退出检验' })
  await expect(panel).toContainText('2 / 5 组')
  await expect(panel).toContainText('160 笔后续回升')
  await expect(panel).toContainText('-1.30 个百分点')
  await panel.getByRole('button', { name: /当前股票池/ }).click()
  await expect(panel).toContainText('幸存者偏差')
  expect(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBeTruthy()
  await page.locator('.period button').last().click()
  await expect(panel).toContainText('2 / 63 组')
  await expect(panel).toContainText('再减 2 倍 ATR')
})

test('daily comparison is optional, counts missing cells separately and exports filtered rows', async ({
  page,
}) => {
  let id = 0,
    requests = 0
  await page.route('**/api/home', async (route) => {
    const response = await route.fetch()
    const data: Home = await response.json()
    id = data.markets.cn.id
    await route.fulfill({ response, json: data })
  })
  await page.route('**/api/daily_audit?*', async (route) => {
    requests++
    const base = {
      symbol: '600000.SH',
      name: '模拟企业00',
      rated: true,
      source: '示例来源',
      field: 'open',
      daily: 15,
      quote: 15.2,
      delta: 15 / 15.2 - 1,
    }
    const items = [
      base,
      {
        ...base,
        name: '模拟企业01',
        symbol: '600001.SH',
        rated: false,
        field: 'high',
        quote: null,
        delta: null,
      },
    ]
    const fields = Object.fromEntries(
      ['open', 'high', 'low', 'price', 'shares'].map((k) => [
        k,
        { different: Number(k === 'open'), missing: Number(k === 'high') },
      ]),
    )
    await route.fulfill({
      json: {
        market: 'cn',
        id: requests === 1 ? id - 1 : id,
        day: '2026-12-23',
        count: 24,
        incremental: 2,
        matched: 22,
        changed: 1,
        incomplete: 1,
        rated: 1,
        fields,
        items,
      },
    })
  })
  await page.setViewportSize({ width: 320, height: 790 })
  await page.goto('/#/sources/cn')
  const start = button(page, '核对开高低收')
  await expect(start).toBeVisible()
  expect(requests).toBe(0)
  await start.click()
  const panel = page.getByRole('region', { name: '日线逐项核对' })
  await expect(panel).toContainText('版本已变化')
  await button(page, '重新核对').click()
  await expect(panel.locator('.audit-row')).toHaveCount(2)
  await button(page, '最高 1').click()
  await expect(panel.locator('.audit-row')).toContainText('缺值')
  await panel.getByRole('checkbox').check()
  await expect(panel).toContainText('当前筛选没有记录')
  const save = button(page, '导出筛选结果')
  await expect(save).toBeDisabled()
  await button(page, '全部 1').click()
  await expect(panel.locator('.audit-row')).toContainText('600000.SH')
  expect(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBeTruthy()
  const download = page.waitForEvent('download')
  await save.click()
  const file = await download
  const content = await readFile(await file.path(), 'utf-8')
  expect(content).toContain('600000.SH')
  expect(content).not.toContain('600001.SH')
  await button(page, '收起日线核对').click()
  await expect(panel).toHaveCount(0)
  expect(requests).toBe(2)
})

test('news results open a matching filtered list, preserving checked vs incomplete', async ({ page }) => {
  await page.route('**/api/home', async (route) => {
    const response = await route.fetch()
    const data: Home = await response.json()
    const group = { clear: 1, partial: 1, empty: 1, unchecked: 21 }
    data.markets.cn.coverage.newsGroups = { rated: group, traded: group }
    await route.fulfill({ response, json: data })
  })
  await page.route('**/api/stocks?*', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    for (const [i, row] of data.items.entries()) {
      row.newsChecked = i < 3
      row.newsCount = i < 2 ? 2 : 0
      row.newsIncomplete = i === 1
      row.latestNews = i < 2 ? '2026-12-23' : undefined
    }
    await route.fulfill({ response, json: data })
  })
  await page.setViewportSize({ width: 375, height: 820 })
  for (const [key, name, count] of [
    ['clear', '已匹配且无报错', 1],
    ['partial', '来源不全', 1],
    ['empty', '已查无匹配', 1],
    ['unchecked', '尚未查询', 21],
  ] as const) {
    await page.goto('/#/sources/cn')
    const panel = page.locator('.evidence-groups')
    await expect(panel).toBeVisible()
    if (key === 'partial') await panel.getByRole('button', { name: '成交股' }).click()
    await panel.getByRole('button', { name: new RegExp(name) }).click()
    await expect(page.getByLabel('个股新闻查询')).toHaveValue(key)
    await expect(page.locator('.catalog tbody tr')).toHaveCount(count)
  }
})

test('changing the holding interval opens the same frozen plan and keeps its original expiry', async ({
  page,
}) => {
  const r = report()
  const result = {
    annual: 0.04,
    stress: 0.02,
    hard: 0.01,
    worst: -0.28,
    difference: 0,
    wins: 0,
    indexWins: 35,
    hardWins: 22,
    least: 6,
    most: 7,
  }
  const long = {
    first,
    end,
    count: 126,
    hold: 0.035,
    methods: {
      63: result,
      126: {
        ...result,
        stress: 0.07,
        difference: 0.05,
        wins: 88,
        indexWins: 73,
        least: 3,
        most: 4,
        effects: { total: 0.06, fees: 0.01, marketGaps: -0.01, other: 0.06, grossWins: 64 },
      },
    },
  }
  const short = { first, end, count: 20, hold: 0.035, methods: { 5: result, 10: result, 20: result } }
  r.scopes.wide!.holding = { '5': { ten: short, five: short }, '63': { five: long, ten: long } }
  await page.route('**/api/sorting?*', (route) => route.fulfill({ json: { report: r } }))
  await page.route('**/api/sorting_log?*', (route) => {
    const record = ranking()
    const params = new URL(route.request().url()).searchParams
    const extended = params.get('holding') === '126'
    const group = record.selected.top.blend.slice(0, 5)
    if (params.get('stages') === '1') {
      Object.assign(record.selected, {
        reviewed: 17,
        slots: 5,
        top: { primary: group, filtered: group, composite: group, planned: group },
      })
      if (extended)
        Object.assign(record.selected, {
          holdingDays: 126,
          originalExpiry: '2027-03-30',
          expires: '2027-06-30',
        })
    }
    return route.fulfill({ json: { report: record } })
  })
  await show(page)
  await button(page, '换股间隔').click()
  const table = page.getByRole('table', { name: '换股间隔比较' })
  await expect(table).toContainText('88 / 126')
  const summary = page.locator('.effects summary')
  await expect(summary).toContainText('64 / 126')
  await summary.click()
  await expect(page.locator('.effects dl')).toContainText('1.00 个百分点')
  await page.setViewportSize({ width: 320, height: 720 })
  expect(
    await page.locator('#workspace').evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1)
  await button(page, '查看发布后 126 日观察').click()
  const select = page.getByLabel('固定名单观察长度')
  await expect(select).toHaveValue('126')
  await expect(page.locator('.log-header')).toContainText('原 63 日计划于 2027-03-30 到期')
  await expect(page.locator('.log-header')).toContainText('2027-06-30')
  await select.selectOption('')
  await expect(page.locator('.log-header')).toContainText('63 日到期')
  await expect(page.locator('.log-header')).not.toContainText('2027-06-30')
})
