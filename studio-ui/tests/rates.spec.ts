import { readFile } from 'node:fs/promises'
import { test, expect } from '@playwright/test'

test('macroeconomic comparison keeps clocks, horizons, thresholds and export rows aligned', async ({
  page,
}) => {
  const errors: string[] = []
  const writes: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (v) => {
    if (v.method() === 'POST') writes.push(v.url())
  })
  await page.goto('/#/events/cn')
  await page.getByRole('button', { name: '宏观对照' }).click()
  const card = page.getByRole('region', { name: '宏观环境对照' })
  const report = card.getByRole('table', { name: '外部环境与指数表现' })
  const index = card.getByLabel('对照股票指数')
  const metric = card.getByLabel('对照外部指标')
  await expect(report.locator('tbody tr')).toHaveCount(4)
  await expect(metric).toHaveValue('china')
  await expect(index).toHaveValue('000300.SH')
  await expect(card).toContainText('2019-08-20')
  await expect(card.getByRole('img', { name: '外部指标与指数历史' }).locator('canvas').first()).toBeVisible()
  await card.getByRole('button', { name: '5 日', exact: true }).click()
  await expect(card).toContainText('5 日涨跌中位')
  await index.selectOption('000001.SH')
  await expect(card.getByRole('heading', { name: '上证综指 · 分组表现' })).toBeVisible()
  await metric.selectOption('slope')
  await expect(report).toContainText('倒挂')
  await expect(card).toContainText('100 bp')
  await metric.selectOption('peg')
  await expect(card).toContainText('0.1%')
  await report.getByRole('button', { name: '全部环境' }).click()
  await expect(card.getByText('最近完整窗口 · 全部环境')).toBeVisible()
  await card.getByLabel('对照起始年份').selectOption('2025')
  await expect(card.getByRole('table', { name: '宏观对照近期窗口' })).toBeVisible()
  const dl = page.waitForEvent('download')
  await card.getByRole('button', { name: '导出全部窗口' }).click()
  const file = await dl
  expect(file.suggestedFilename()).toContain('上证综指')
  const csv = await readFile(await file.path(), 'utf8')
  expect(csv).toContain('变动百分数')
  expect(csv).toContain('欧洲央行')
  const entries = csv.trim().split('\n').slice(1)
  expect(entries.length).toBeGreaterThan(100)
  expect(csv).not.toContain('undefined')
  expect(csv).not.toContain('NaN')
  for (const r of entries) {
    const cells = r.trim().slice(1, -1).split('","')
    expect(cells[1]).toBe('000001.SH')
    expect(cells[7] >= '2025-01-01').toBeTruthy()
    expect((Date.parse(cells[7]) - Date.parse(cells[8])) / 86400000).toBeGreaterThanOrEqual(3)
    expect(cells[7] < cells[15] && cells[15] < cells[17]).toBeTruthy()
    expect(Number(cells[19])).toBe(5)
    expect(Number(cells[20])).toBeCloseTo(Number(cells[18]) / Number(cells[16]) - 1, 6)
  }
  for (const w of [1420, 1080, 870, 750, 430, 375, 320]) {
    await page.setViewportSize({ width: w, height: 880 })
    const diff = await page
      .locator('.rates,.rates .choices,.rates .summary-grid,.rates .readout,.rates .notes')
      .evaluateAll((els) => Math.max(...els.map((s) => s.scrollWidth - s.clientWidth)))
    expect(diff).toBeLessThan(2)
  }
  await card.getByLabel('返回信息追踪').click()
  await expect(page.getByRole('heading', { name: '市场环境' })).toBeVisible()
  expect(writes.filter((s) => /settings|watch|save|refresh|maintain/.test(s))).toEqual([])
  expect(errors).toEqual([])
})

test('the library leads to the correct market, a changed archive blocks stale exports', async ({ page }) => {
  await page.route('**/api/rate_study?**', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    if (new URL(route.request().url()).searchParams.has('detail')) json.fetched = '2020-01-01T00:00:00Z'
    await route.fulfill({ response, json })
  })
  await page.goto('/#/sources/us')
  const area = page.getByRole('region', { name: '历史库管理' })
  await area.getByLabel('配置利率与汇率').click()
  await expect(area).toContainText('三地共用')
  await area.getByLabel('查看利率与汇率').click()
  const card = page.getByRole('region', { name: '宏观环境对照' })
  await expect(card.getByLabel('对照股票指数')).toHaveValue('^GSPC')
  await expect(card.getByLabel('对照外部指标')).toHaveValue('fed')
  await expect(card).toContainText('1985-12-19')
  const files: string[] = []
  page.on('download', (d) => files.push(d.suggestedFilename()))
  await card.getByRole('button', { name: '导出全部窗口' }).click()
  await expect(card).toContainText('资料版本已变化')
  expect(files).toHaveLength(0)
})

test('empty archive explains the required source and never sends a refresh request', async ({ page }) => {
  await page.route('**/api/rate_study?**', async (route) =>
    route.fulfill({ json: { catalog: [], indexes: [], result: null } }),
  )
  await page.goto('/#/events/hk')
  await page.getByRole('button', { name: '宏观对照' }).click()
  await expect(page.getByText('本机还没有利率与汇率历史')).toBeVisible()
  await expect(page.getByRole('button', { name: '导出全部窗口' })).toBeDisabled()
  await page.getByRole('button', { name: '前往数据中心' }).click()
  await expect(page.getByRole('region', { name: '历史库管理' })).toBeVisible()
})

test('paired validation uses only earlier training years, all sensitivity lags and aligned price windows', async ({
  page,
}) => {
  await page.goto('/#/events/cn')
  await page.getByRole('button', { name: '宏观对照' }).click()
  const box = page.getByRole('region', { name: '宏观环境对照' })
  await box.getByRole('button', { name: '滚动验证' }).click()
  const panel = box.getByRole('region', { name: '宏观指标滚动验证' })
  const exportButton = box.getByRole('button', { name: '导出验证明细' })
  await expect(panel).toContainText('暂无满足训练条件')
  await expect(exportButton).toBeDisabled()
  await box.getByLabel('对照股票指数').selectOption('000001.SH')
  const rows = panel.getByRole('table', { name: '方向模型误差' }).locator('tbody tr')
  await expect(rows).toHaveCount(4)
  await expect(panel).toContainText('延后 30 天')
  await expect(panel.getByRole('table', { name: '按年份的检验结果' })).toContainText('2025')
  await panel.getByRole('button', { name: '按起点' }).click()
  await expect(panel.getByRole('table', { name: '按起点的检验结果' }).locator('tbody tr')).toHaveCount(63)
  const file = page.waitForEvent('download')
  await exportButton.click()
  const payload = await file
  expect(payload.suggestedFilename()).toContain('63日滚动验证')
  const lines = (await readFile(await payload.path(), 'utf8')).trim().split('\n').slice(1)
  expect(lines.length).toBeGreaterThan(1000)
  const total = [0, 0, 0, 0]
  for (const row of lines) {
    const v = row.trim().slice(1, -1).split('","')
    expect(v.length).toBe(30)
    if (!(v[10] < v[11] && v[11].slice(0, 4) < v[8].slice(0, 4) && v[8] < v[17] && v[17] < v[19]))
      throw new Error('unexpected time boundaries')
    if (
      Date.parse(v[8]) - Date.parse(v[13]) < 3 * 86400000 ||
      Date.parse(v[8]) - Date.parse(v[15]) < 30 * 86400000
    )
      throw new Error('invalid release lag')
    const y = Number(+v[20] > +v[18])
    if (y !== Number(v[21])) throw new Error('invalid outcome')
    for (let j = 0; j < 4; j++) {
      const err = (+v[22 + j] - y) ** 2
      if (Math.abs(err - +v[26 + j]) > 1e-9) throw new Error('invalid squared error')
      total[j] += err
    }
  }
  for (let j = 0; j < 4; j++)
    expect(Number(await rows.nth(j).locator('td').nth(1).innerText())).toBeCloseTo(total[j] / lines.length, 5)
  await box.getByRole('button', { name: '5 日', exact: true }).click()
  await expect(panel).toContainText('5 日方向判断')
  await panel.getByRole('button', { name: '按起点' }).click()
  await expect(panel.locator('.bytime tbody tr')).toHaveCount(5)
  await panel.locator('summary').click()
  await expect(panel).toContainText('训练可以使用此前')
  for (const width of [1300, 980, 870, 670, 430, 375, 320]) {
    await page.setViewportSize({ width, height: 896 })
    expect(
      await box
        .locator('.walk,.walk-top,.choices,.notes')
        .evaluateAll((els) => Math.max(...els.map((s) => s.scrollWidth - s.clientWidth))),
    ).toBeLessThan(2)
  }
  await box.getByRole('button', { name: '分组观察' }).click()
  await expect(box.getByRole('table', { name: '外部环境与指数表现' })).toBeVisible()
  await expect(panel).toHaveCount(0)
})
