import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import type { Method } from '../src/outcomeStudy'

const ordered: Method[] = ['blend', 'rolling', 'joint', 'mixed', 'matched', 'together', 'reverse']

const btn = (p: Page, name: string) => p.getByRole('button', { name, exact: true })
async function start(p: Page) {
  await p.goto('/')
  await p.locator('.market-card').last().click()
  await p.locator('.plan-board .period button').last().click()
  await p.locator('.lens-tabs').getByRole('button', { name: '风险' }).click()
  await p.locator('.board-links .sort-shortcut').click()
  await expect(p.locator('.outcomes')).toBeVisible()
}
const sample = (mean: number) => ({ mean, n: 240, interval: [mean - 0.03, mean + 0.03] })
function fixture() {
  const probability = {
    mean: 0.43,
    brier: 0.23456,
    logLoss: 0.67,
    bias: 0.01,
    error: 0.03,
    improvement: { brier: sample(0.001), logLoss: sample(0.002) },
    bins: Array.from({ length: 10 }, (_, i) => ({
      n: i === 4 ? 21000 : 0,
      expected: i === 4 ? 0.43 : null,
      actual: i === 4 ? 0.42 : null,
      share: i === 4 ? 1 : 0,
    })),
  }
  const pool = {
    estimates: {
      base: { ...probability, mean: 0.4 },
      linear: probability,
      tree: probability,
      joint: probability,
    },
    eligible: 265,
    days: 240,
    rate: 0.42,
    bounds: [0.4, 0.45],
    total: 21800,
    seen: 21000,
  }
  const exposure = { mean: 0.34 }
  const first = {
    rate: 0.45,
    positive: 0.63,
    positiveMean: 0.082,
    otherMean: -0.064,
    mean: 0.018,
    tail: -0.14,
  }
  function leaders(rate: number) {
    return {
      overlap: 1.2,
      days: 251,
      seen: 1290,
      total: 1325,
      bounds: [0.44, 0.51],
      exposure: { risk: exposure, liquidity: exposure, volatility: exposure },
      common: {
        days: 240,
        control: first,
        tested: { ...first, rate, mean: 0.019, tail: -0.16 },
        hit: sample(rate - 0.45),
        net: sample(0.001),
      },
    }
  }
  const changes = { med: 0.0134, wins: 41, losses: 22, n: 63 }
  const comparison = { blend: changes, rolling: changes, joint: changes, index: changes, fund: null }
  const check = {
    checks: { stress: true, zero: false, risk: false },
    changes: { regular: comparison, stress: comparison, zero: comparison },
  }
  const record = {
    regular: 0.115,
    stress: 0.109,
    zero: 0.096,
    drawdown: -0.23,
    entered: 81,
    held: 2,
    credited: 1,
  }
  function accounts(net: number) {
    const methods = Object.fromEntries(
      ordered.map((k) => [k, { ...record, stress: k === 'joint' ? net : record.stress }]),
    )
    return { methods, targets: { joint: check, matched: check } }
  }
  const base = { five: accounts(0.12), ten: accounts(0.091), ceiling: accounts(0.093) }
  const lag5 = { ...base, ceiling: accounts(0.076) }
  const trades = Object.fromEntries(ordered.map((k) => [k, [0.115, 0.109, 0.096, -0.23, 2, 81, 1]]))
  const all = { five: trades, ten: trades, ceiling: trades }
  function entry(h: number, wide: boolean) {
    const from = wide ? '2025-01-03' : '2016-01-04'
    const checks = { rate: true, bounds: wide ? null : false, base: false }
    return {
      first: from,
      start: from,
      end: '2026-12-24',
      last: '2026-09-15',
      pool,
      leaders: {
        blend: leaders(0.45),
        joint: leaders(0.53),
        matched: leaders(0.48),
        mixed: leaders(0.5),
        rolling: leaders(0.49),
        reverse: leaders(0.44),
        together: leaders(0.39),
      },
      arms: wide ? { base } : { base, lag5 },
      checks: { joint: checks, matched: checks },
      offsets: Array.from({ length: h }, (_, i) => ({
        start: new Date(Date.UTC(2016, 0, 4 + i)).toISOString().slice(0, 10),
        entry: '2016-04-05',
        end: '2026-12-24',
        cycles: 38,
        signals: 36,
        index: 0.103,
        fund: null,
        arms: { base: all, lag5: all },
      })),
    }
  }
  const scope = (wide = false) => ({
    asOf: '2026-12-24',
    retained: false,
    tests: { '5': entry(5, wide), '63': entry(63, wide) },
  })
  const flags = { joint: false, matched: false }
  return {
    market: 'us',
    asOf: '2026-12-24',
    extra: 20,
    cost: 15,
    index: '指数',
    fund: 'TEST',
    note: '',
    passed: { '5': flags, '63': flags },
    stale: false,
    scopes: { full: scope(), recent: scope(), wide: scope(true) },
  }
}
const route = '**/api/sorting_outcomes?*'
const errors: string[] = []
test.beforeEach(({ page }) => {
  errors.length = 0
  page.on('pageerror', (x) => errors.push(x.message))
})
test.afterEach(() => expect(errors).toEqual([]))

test('a risk link reads offline outcomes without running a study', async ({ page }) => {
  const calls: string[] = []
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.postData()?.includes('sorting_outcomes')) calls.push(r.url())
  })
  await start(page)
  await expect(page.locator('.outcomes .empty')).toContainText('尚未检验')
  await expect(btn(page, '在本机重算')).toBeEnabled()
  expect(calls).toEqual([])
})

test('a larger hit rate cannot hide losses or force portfolio promotion', async ({ page }) => {
  test.setTimeout(65000)
  await page.route(route, (r) => r.fulfill({ json: { report: fixture() } }))
  await start(page)
  const panel = page.locator('.outcomes')
  await expect(panel.locator('.outcome-metrics strong')).toHaveText(['53.00%', '+1.90%', '-16.00%'])
  await expect(panel.locator('.conclusion')).toContainText('最差 5%')
  await expect(panel.locator('.combo-rate')).toContainText('+12.00%')
  await expect(panel.locator('.decision')).toContainText('未满足')
  await expect(panel.locator('.range-toggle').getByRole('button', { name: '2016 年起' })).toBeDisabled()
  await btn(page, '同组内挑选').click()
  await expect(panel.locator('.outcome-metrics strong').first()).toHaveText('48.00%')
  await btn(page, '核对组合表现').click()
  const joint = panel.locator('.account-list').getByRole('button', { name: /^双条件/ })
  await joint.click()
  await expect(panel.locator('.pair-toggle').getByRole('button', { name: '双条件' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await expect(panel.locator('.match-list')).toContainText('缺同日价格')
  await panel.getByLabel('模拟持股方案').selectOption('ceiling')
  await expect(joint).toContainText('+9.30%')
  await panel.getByLabel('事件结算情形').selectOption('lag5')
  await expect(joint).toContainText('+7.60%')
  await panel.getByRole('button', { name: /逐一核对/ }).click()
  await expect(panel.locator('.offset-row')).toHaveCount(64)
  await btn(page, '常规年化').click()
  await expect(panel.locator('.offset-row').nth(1)).toContainText('+11.50%')
  await expect(panel.locator('.match-list')).not.toContainText('缺同日价格')
  let dl = page.waitForEvent('download')
  await btn(page, '导出起点').click()
  const file = await readFile(await (await dl).path(), 'utf8')
  expect(file.split('\r\n')).toHaveLength(63 * 7 + 1)
  expect(file).toContain('并购延后 5 日')
  expect(file).toContain('前五限上沿')
  expect(file).not.toMatch(/预算|备注|模拟股数|持仓/)
  await panel.locator('.range-toggle').getByRole('button', { name: '当前池' }).click()
  await expect(panel.getByLabel('事件结算情形')).toHaveCount(0)
  await expect(panel).toContainText('存续偏差')
  await expect(joint).toContainText('+9.30%')
  await btn(page, '概率校验').click()
  await expect(panel.locator('.calibration-chart .bucket')).toHaveCount(11)
  await expect(panel.locator('.calibration-metrics')).toContainText('43.00%')
  await btn(page, '训练均值').click()
  await expect(panel.locator('.calibration-metrics')).toContainText('40.00%')
  dl = page.waitForEvent('download')
  await btn(page, '导出分档').click()
  const bins = await readFile(await (await dl).path(), 'utf8')
  expect(bins.split('\r\n')).toHaveLength(41)
  expect(bins).toContain('均方误差')
  expect(bins).toContain('训练均值')
})

test('stale reports are clearly marked, retained periods and mismatched replies cannot export', async ({
  page,
}) => {
  let load = 0
  await page.route(route, (r) => {
    const v = fixture()
    v.scopes.recent.retained = true
    v.stale = load === 1
    if (!load++) v.market = 'hk'
    return r.fulfill({ json: { report: v } })
  })
  await start(page)
  await expect(page.locator('.outcomes')).toContainText('市场已切换')
  await page.locator('.outcomes').getByRole('button', { name: '重试' }).click()
  await expect(page.locator('.outcomes .info-row')).toContainText('显示旧测试')
  await btn(page, '组合收益与回撤').click()
  await expect(btn(page, '导出起点')).toBeDisabled()
  await btn(page, '概率校验').click()
  await expect(btn(page, '导出分档')).toBeDisabled()
  await btn(page, '量价排序').click()
  await btn(page, '命中与收益').click()
  const panel = page.locator('.outcomes')
  await panel.locator('.range-toggle').getByRole('button', { name: '2023 年起' }).click()
  await expect(panel.locator('.info-row')).toContainText('显示保留记录')
  await btn(page, '组合收益与回撤').click()
  await expect(btn(page, '导出起点')).toBeDisabled()
  await panel.locator('.range-toggle').getByRole('button', { name: '历史全期' }).click()
  await expect(btn(page, '导出起点')).toBeEnabled()
})

test('menu, equity paths, checks and calibration remain readable on narrow screens', async ({ page }) => {
  test.setTimeout(65000)
  await page.route(route, (r) => r.fulfill({ json: { report: fixture() } }))
  await start(page)
  for (const section of ['前五达标与盈亏', '组合收益与回撤', '概率校验']) {
    await btn(page, section).click()
    for (const width of [320, 360, 390, 540, 768, 960, 1080, 1280, 1560]) {
      await page.setViewportSize({ width, height: 850 })
      await expect
        .poll(
          () =>
            page.evaluate(() =>
              Math.max(
                ...[
                  ...document.querySelectorAll(
                    '.outcomes, .trial-toggle, .outcomes .analysis-card, .outcomes .outcome-tabs, .account-cells > *, .comparison > div > *, .bucket > *, .outcome-metrics > div, .outcomes .range-toggle',
                  ),
                ].map((e) => e.scrollWidth - e.clientWidth),
              ),
            ),
          { message: section + ' at ' + width },
        )
        .toBeLessThanOrEqual(2)
    }
  }
})
