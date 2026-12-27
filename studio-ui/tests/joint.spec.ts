import { readFile } from 'node:fs/promises'
import { test, expect } from '@playwright/test'

test('compare single and mixed portfolios, change the split and export all alternatives', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (err) => errors.push(err.message))
  const changes: string[] = []
  page.on('request', (r) => {
    if (r.method() === 'POST') changes.push(r.url())
  })
  await page.goto('/#/validation/us')
  await page.getByRole('button', { name: '双周期组合', exact: true }).click()
  const slider = page.getByLabel('初始短期占比')
  const controls = page.locator('.mix-summary')
  await expect(slider).toHaveValue('35')
  await expect(controls).toContainText('/ 315 组')
  await expect(page.getByRole('img', { name: '双周期首组净值' }).locator('canvas').first()).toBeVisible()
  await expect(page.getByRole('table', { name: '组合方法对照' }).locator('tbody tr')).toHaveCount(4)
  await page.getByRole('button', { name: '纯短期', exact: true }).first().click()
  await expect(slider).toHaveValue('100')
  await expect(controls).toContainText('/ 5 组')
  await slider.press('Home')
  await expect(controls).toContainText('/ 63 组')
  await slider.press('ArrowRight')
  await expect(slider).toHaveValue('5')
  await expect(controls).toContainText('/ 315 组')
  await page.getByRole('button', { name: '线性', exact: true }).click()
  await page.getByLabel('组合检验方法').selectOption('reports')
  await expect(page.getByRole('heading', { name: '首组年度收益 · 加入财报质量与增长' })).toBeVisible()
  const rows = page.getByRole('table', { name: '组合年度明细' }).locator('tbody tr')
  expect(await rows.count()).toBeGreaterThan(1)
  const saved = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出全部配比' }).click()
  const file = await saved
  const data = await readFile(await file.path(), 'utf8')
  expect(data).toContain('压力年化中位')
  expect(data.trim().split('\n')).toHaveLength(85)
  await page.setViewportSize({ width: 375, height: 812 })
  await expect(page.locator('.joint-controls')).toBeVisible()
  expect(
    await page
      .locator('.joint-controls,.joint-card')
      .evaluateAll((nodes) => nodes.every((n) => n.scrollWidth <= n.clientWidth + 1)),
  ).toBeTruthy()
  await page.getByRole('button', { name: '近期验证', exact: true }).click()
  await expect(slider).toHaveCount(0)
  expect(changes.filter((x) => x.includes('settings'))).toEqual([])
  expect(errors).toEqual([])
})
test('unbuilt history is explained, with no fall back to another region', async ({ page }) => {
  await page.goto('/#/validation/hk')
  await page.getByRole('button', { name: '双周期组合', exact: true }).click()
  await expect(page.getByText('这个市场还没有双周期报告')).toBeVisible()
  await expect(page.locator('.mix-summary')).toHaveCount(0)
})

test('opening trades and net turnover use independent schedules and export every starting point', async ({
  page,
}) => {
  await page.goto('/#/validation/us')
  await page.getByRole('button', { name: '换手检验', exact: true }).click()
  await expect(page.getByRole('table', { name: '调仓方式对照' })).toContainText('差额调整')
  await page.getByLabel('换手检验方法').selectOption('blend')
  await page.locator('.boards button').last().click()
  await page.getByText('交易假设与逐起点结果').click()
  await expect(page.getByRole('table', { name: '调仓起点明细' }).locator('tbody tr')).toHaveCount(63)
  const wait = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出起点明细' }).click()
  const text = await readFile(await (await wait).path(), 'utf8')
  expect(text.trim().split('\n')).toHaveLength(69)
  for (const width of [1120, 780, 390, 320]) {
    await page.setViewportSize({ width, height: 820 })
    expect(await page.locator('.content').evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(3)
  }
})

test('enhanced US data uses its own dates, valid methods and identifiable exports', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (err) => errors.push(err.message))
  await page.goto('/#/validation/us')
  await page.getByRole('button', { name: '跨年代检验', exact: true }).click()
  await page.getByRole('button', { name: '标普增强档案', exact: true }).click()
  await expect(page.getByText(/缺开高低收或成交量/)).toBeVisible()
  await page.getByRole('button', { name: '自选区间', exact: true }).click()
  const exportDaily = page.getByRole('button', { name: '导出逐日净值' })
  await expect(exportDaily).toBeEnabled()
  const end = await page.getByLabel('区间结束').inputValue()
  const day = new Date(end + 'T00:00:00Z')
  day.setUTCDate(day.getUTCDate() - 40)
  await page.getByLabel('区间开始').fill(day.toISOString().slice(0, 10))
  await expect(exportDaily).toBeDisabled()
  await page.getByRole('button', { name: '计算区间' }).click()
  await expect(page.getByText('不足一年不年化', { exact: true }).first()).toBeVisible()
  const saved = page.waitForEvent('download')
  await exportDaily.click()
  expect((await saved).suggestedFilename()).toContain('标普增强档案')
  await page.getByRole('button', { name: '双周期组合', exact: true }).click()
  const method = page.getByLabel('组合检验方法')
  await method.selectOption('reports')
  const select = page.getByLabel('组合样本档案')
  await select.selectOption({ label: '标普增强档案' })
  await expect(method.locator('option[value="reports"]')).toHaveCount(0)
  await expect(page.getByRole('table', { name: '组合方法对照' }).locator('tbody tr')).toHaveCount(3)
  await select.selectOption({ label: '历史成分' })
  await expect(method).toHaveValue('reports')
  await page.getByRole('button', { name: '换手检验', exact: true }).click()
  await page.getByLabel('换手样本档案').selectOption({ label: '标普增强档案' })
  const savedOrders = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出起点明细' }).click()
  const file = await savedOrders
  expect(file.suggestedFilename()).toContain('增强档案')
  expect(await readFile(await file.path(), 'utf8')).toContain('增强档案')
  expect(errors).toEqual([])
})

test('sample sensitivity uses shared closes and disables stale downloads', async ({ page }) => {
  await page.goto('/#/validation/us')
  await page.getByRole('button', { name: '跨年代检验', exact: true }).click()
  await page.getByRole('button', { name: '树模型融合', exact: true }).first().click()
  const section = page.getByRole('region', { name: '样本差异' })
  await section.getByRole('button', { name: /同区间比较/ }).click()
  await expect(section.getByRole('table', { name: '样本相同日期表现' }).locator('tbody tr')).toHaveCount(3)
  await expect(section.getByRole('img', { name: '样本同日净值' }).locator('canvas').first()).toBeVisible()
  await section.getByRole('button', { name: '同区间回撤' }).click()
  await expect(section.getByRole('img', { name: '样本同日回撤' })).toBeVisible()
  const from = section.getByLabel('样本开始')
  const last = await from.getAttribute('max')
  expect(last).toBeTruthy()
  const day = new Date(last + 'T00:00:00Z')
  day.setUTCDate(day.getUTCDate() - 40)
  await from.fill(day.toISOString().slice(0, 10))
  const csv = section.getByRole('button', { name: '导出同日净值' })
  await expect(csv).toHaveCount(0)
  await section.getByRole('button', { name: '应用日期' }).click()
  await expect(section.getByText('不足一年', { exact: true })).toHaveCount(3)
  const file = page.waitForEvent('download')
  await csv.click()
  const data = await readFile(await (await file).path(), 'utf8')
  expect(data).toContain('标普增强档案 · 净值')
  expect(data.trim().split('\n').length).toBeLessThanOrEqual(42)
  await page.setViewportSize({ width: 375, height: 812 })
  expect(await section.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(2)
  await page.getByRole('button', { name: '现有成交股回看' }).click()
  await expect(section).toHaveCount(0)
})

test('a delayed merger credit remains isolated to the augmented sample and exports its sources', async ({
  page,
}) => {
  await page.route('**/api/joint?m=us', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    const base = data.report.expanded.orders.budget['5']
    base.residual = [
      {
        security: 'OLD',
        last: '2024-04-12',
        full: { phases: 2, weight: 0.02 },
        net: { phases: 1, weight: 0.01 },
      },
    ]
    const scenario = {
      full: { ...base.full, unreleased: 0 },
      net: { ...base.net, unreleased: 0.01 },
      phases: base.phases,
      residual: base.residual,
      deals: [
        {
          security: 'TEST',
          company: '示例发行人',
          last: '2024-04-12',
          raw: 20,
          amount: 20.5,
          completed: '2024-04-15',
          available: '2024-04-22',
          link: 'https://www.sec.gov/Archives/example',
          status: 'matched',
        },
      ],
      credits: { TEST: { net: 1, full: 2 } },
    }
    base.settlements = {
      '5': scenario,
      '20': { ...scenario, deals: [{ ...scenario.deals[0], available: '2024-05-13' }] },
    }
    await route.fulfill({ response, json: data })
  })
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.goto('/#/validation/us')
  await button('换手检验').click()
  await page.getByLabel('换手样本档案').selectOption({ label: '标普增强档案' })
  const panel = page.getByRole('region', { name: '期末未售核查' })
  await expect(panel).toContainText('现金收购结算对照')
  await panel.locator('summary').first().click()
  await expect(panel).toContainText('2024-04-22')
  await panel.getByLabel('收购到账间隔').selectOption('20')
  await expect(panel).toContainText('2024-05-13')
  await panel.getByRole('button', { name: '全部重建' }).click()
  await expect(panel.getByRole('table', { name: '普通股现金收购依据' })).toContainText('2 / 5')
  const downloading = page.waitForEvent('download')
  await panel.getByRole('button', { name: '导出依据' }).click()
  const exported = await readFile(await (await downloading).path(), 'utf8')
  expect(exported).toContain('https://www.sec.gov/Archives/example')
  expect(exported).toContain('2024-05-13')
  await panel.locator('summary').last().click()
  for (const width of [1480, 1110, 690, 390, 320]) {
    await page.setViewportSize({ width, height: 850 })
    expect(await panel.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(2)
  }
  await page.getByLabel('换手样本档案').selectOption({ label: '历史成分' })
  await expect(page.getByText('现金收购结算对照', { exact: false })).toHaveCount(0)
})

test('settlement estimates reconcile mixed and standalone orders for the chosen weight', async ({ page }) => {
  const changes: string[] = []
  page.on('request', (req) => {
    if (req.method() === 'POST') changes.push(req.url())
  })
  await page.route('**/api/joint?m=us', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    const arm = json.report.expanded.styles.budget
    const base = {
      attempts: 100,
      fills: 65,
      blocked: 1,
      conflicts: 6,
      other: 5,
      full: 25,
      unfunded: 3,
      received: 0,
    }
    const pure = { ...base, conflicts: 0, other: 0, fills: 71 }
    arm.execution = {
      mixedShort: base,
      mixedLong: { ...base, fills: 70, full: 20 },
      onlyShort: pure,
      onlyLong: { ...pure, fills: 75, full: 21 },
    }
    Object.values(arm.splits).forEach((v: any) => {
      v.unreleased = 0.24
    })
    arm.settlements = {
      '5': {
        matched: 2,
        execution: { ...arm.execution, mixedShort: { ...base, fills: 85, full: 5, received: 315 } },
        splits: Object.fromEntries(
          Object.entries(arm.splits).map(([key, o]) => [key, { ...(o as object), unreleased: 0.15 }]),
        ),
      },
    }
    await route.fulfill({ response, json })
  })
  const button = (name: string) => page.getByRole('button', { name, exact: true }).first()
  await page.goto('/#/validation/us')
  await button('双周期组合').click()
  await page.getByLabel('组合样本档案').selectOption({ label: '标普增强档案' })
  const card = page.getByRole('region', { name: '组合成交与结算' })
  await expect(card).toContainText('65.00%')
  await expect(card).toContainText('5.00%')
  await expect(card).toContainText('24.00%')
  await card.getByLabel('组合收购处理').selectOption('5')
  await expect(card).toContainText('85.00%')
  await expect(card).toContainText('1.0 笔')
  await expect(card).toContainText('15.00%')
  const saved = page.waitForEvent('download')
  await card.getByRole('button', { name: '导出成交核算' }).click()
  const exported = await readFile(await (await saved).path(), 'utf8')
  expect(exported.trim().split('\n')).toHaveLength(5)
  expect(exported).toContain('另一周期持有')
  expect(exported).toContain('315')
  await button('纯长期').click()
  await expect(card).toContainText('纯长期 · 63 组')
  await expect(card).toContainText('75.00%')
  await expect(card).not.toContainText('短期成交率')
  await button('纯短期').click()
  await expect(card).toContainText('71.00%')
  await expect(card).not.toContainText('长期成交率')
  await button('各一半').click()
  for (const width of [1420, 900, 685, 390, 320]) {
    await page.setViewportSize({ width, height: 870 })
    expect(await card.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThan(2)
  }
  await page.getByLabel('组合样本档案').selectOption({ label: '历史成分' })
  await expect(page.getByLabel('组合收购处理')).toHaveCount(0)
  expect(changes.filter((x) => x.includes('settings'))).toEqual([])
})
