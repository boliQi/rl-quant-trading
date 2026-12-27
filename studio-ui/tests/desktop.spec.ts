import { readFile } from 'node:fs/promises'
import { test, expect, type Page } from '@playwright/test'

const nav = (p: Page, label: string) => p.locator('.nav-link').filter({ hasText: label }).click()
const failures: string[] = []
test.beforeEach(async ({ page }) => {
  failures.length = 0
  page.on('pageerror', (err) => failures.push(err.message))
  page.on('request', (r) => {
    if (!r.url().startsWith('http://127.0.0.1:18769/') && !r.url().startsWith('blob:'))
      failures.push('Remote asset ' + r.url())
  })
  await page.goto('/')
  await expect(page.locator('.market-card')).toHaveCount(3)
})
test.afterEach(() => expect(failures).toEqual([]))

test('horizons, markets, source coverage, chart and validation', async ({ page }) => {
  for (let i = 0; i < 3; i++) {
    await page.locator('.market-card').nth(i).click()
    await expect(page.locator('.plan-board')).toContainText(['CNY', 'HKD', 'USD'][i])
    await page.locator('.period button').last().click()
    await expect(page.locator('.plan-preview')).toContainText('长期观察')
    await page.getByText('查看完整计划').click()
    const dialog = page.locator('.drawer')
    await expect(dialog.locator('.plan-detail')).toContainText('63 日')
    await expect(dialog.locator('.timeline > div')).toHaveCount(5)
    await expect(dialog.locator('.timeline')).toContainText('二次复核')
    await expect(dialog.locator('.plan-detail')).toContainText('开盘北京时间')
    await dialog.getByText('行情走势').click()
    await expect(dialog.locator('canvas')).toBeVisible()
    await dialog.getByText('相对基准').click()
    await expect(dialog).toContainText('同日收盘起算')
    await dialog.getByText('基本面').click()
    await expect(dialog).toContainText('净资产收益率')
    await dialog.getByText('公告与新闻').click()
    await expect(dialog).toContainText('公司公告已查询')
    await page.keyboard.press('Escape')
    await page.locator('.period button').first().click()
    await expect(page.locator('.plan-preview')).toContainText('短期观察')
  }
  await nav(page, '历史验证')
  await expect(page.locator('canvas')).toBeVisible()
  await page.getByText('回撤', { exact: true }).click()
  await page.locator('.collapsible').click()
  await expect(page.locator('.cycle-list')).toBeVisible()
  await nav(page, '数据中心')
  await expect(page.locator('.source-grid')).toContainText('筛选口径')
  await nav(page, '信息追踪')
  await expect(page.locator('.events-grid')).toContainText('回购股份（测试）')
  await page.locator('.events-grid nav.tabs').getByText('新闻').click()
  await expect(page.locator('.events-grid')).toContainText('当前范围没有匹配的资讯')
})
test('search, saved notes, screen filters and CSV', async ({ page }) => {
  await page.keyboard.press('Control+k')
  await page.locator('.search-field input').fill('mnqy00')
  await expect(page.locator('.match')).toHaveCount(3)
  await page.keyboard.press('Enter')
  const drawer = page.locator('.drawer')
  await expect(drawer).toContainText('600000.SH')
  await drawer.getByText('我的笔记').click()
  await drawer.locator('textarea').fill('只写入测试工作区')
  await drawer.getByText('保存笔记').click()
  await expect(drawer.locator('.star')).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Escape')
  await nav(page, '我的自选')
  await expect(page.locator('.note-line')).toContainText('只写入测试工作区')
  await nav(page, '股票筛选')
  await page.getByText('更多筛选').click()
  await page.getByLabel('仅自选').check()
  await expect(page.locator('.catalog tbody tr')).toHaveCount(1)
  const download = page.waitForEvent('download')
  await page.getByText('导出 CSV').click()
  expect((await download).suggestedFilename()).toMatch(/\.csv$/)
  await page.getByText('重置', { exact: true }).click()
  await expect(page.locator('.catalog tbody tr')).toHaveCount(24)
  await page.getByLabel('筛选名称或代码').fill('mnqy13')
  await expect(page.locator('.catalog tbody tr')).toHaveCount(1)
  await nav(page, '我的自选')
  const remove = page.getByRole('button', { name: '移出自选 600000.SH', exact: true })
  page.once('dialog', (d) => d.accept())
  await remove.click()
  await expect(remove).toHaveCount(0)
  await page.getByRole('button', { name: '切换深色' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})
test('budget, immutable saved plans, notes, review and removal', async ({ page }) => {
  await nav(page, '偏好设置')
  await page.getByLabel('A 股模拟预算').fill('200000')
  await page.getByText('保存预算与约束').click()
  await expect(page.locator('.toasts')).toContainText('预算已保存')
  await nav(page, '研究概览')
  await expect(page.locator('.board-strip')).toContainText('130,000')
  await page.getByText('保存计划', { exact: true }).click()
  await page.getByText('已保存', { exact: true }).click()
  await page.locator('.entry-head').click()
  await expect(page.locator('.review-steps > li')).toHaveCount(4)
  await expect(page.locator('.changes')).toContainText('最新变化')
  await page.getByLabel('复盘笔记').fill('一次模拟')
  await page.getByText('保存笔记').click()
  await expect(page.locator('.toasts')).toContainText('已保存复盘笔记')
  await page.reload()
  await page.locator('.entry-head').click()
  await expect(page.getByLabel('复盘笔记')).toHaveValue('一次模拟')
  await page.getByText('标记已复盘').click()
  await page.getByText('已复盘', { exact: true }).click()
  await page.locator('.entry-head').click()
  await page.locator('.view-original').click()
  await expect(page.locator('.original')).toContainText('股数上限')
  await page.getByLabel('移除记录').click()
  await page.getByText('确认移除计划和笔记').click()
  await expect(page.locator('.empty-plans')).toBeVisible()
})
test('no horizontal clipping at desktop and compact sizes', async ({ page }) => {
  for (const [width, height] of [
    [1920, 1080],
    [1280, 720],
    [1024, 768],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height })
    await expect(page.locator('.plan-preview')).toBeVisible()
    const overflow = await page.locator('#workspace').evaluate((el) => el.scrollWidth - el.clientWidth)
    expect(overflow).toBeLessThanOrEqual(1)
    if (width === 1280) {
      const box = await page.locator('.test-note').boundingBox()
      expect(box!.y + box!.height).toBeLessThanOrEqual(height)
    }
  }
})

test('compare both sleeves, stress, filter and export only the displayed market', async ({ page }) => {
  await nav(page, '三地计划')
  await expect(page.locator('.sheet')).toHaveCount(3)
  await expect(page.locator('.sheet .group')).toHaveCount(6)
  await page.getByLabel('同时下跌幅度').selectOption('15')
  await page.getByText('风险明细', { exact: true }).click()
  await expect(page.locator('.stress tbody tr')).toHaveCount(3)
  await page.locator('.allocation-card button').nth(1).click()
  await page.locator('.book-filters button').filter({ hasText: '63 日' }).click()
  await expect(page.locator('.sheet')).toHaveCount(1)
  await expect(page.locator('.group')).toHaveCount(1)
  await expect(page.locator('.sheet')).toContainText('HKD')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出清单' }).click()
  const file = await download
  const body = await readFile(await file.path(), 'utf8')
  const entries = body.split('\r\n').slice(1)
  expect(entries.length).toBeGreaterThan(0)
  expect(body).toContain('"首次复核日","二次复核日"')
  expect(body).toContain('"历史验证提示"')
  expect(entries.every((e) => e.includes('"HKD"') && e.includes('"63"'))).toBeTruthy()
  expect(entries.length).toBe(await page.locator('.sheet tbody tr').count())
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('.sheet')).toHaveCSS('font-family', /^Arial/)
  await expect(page.getByLabel('同时下跌幅度')).toHaveCSS('appearance', 'none')
  await expect(page.locator('.book-filters')).toBeHidden()
  await expect(page.locator('.sheet')).toBeVisible()
  await page.emulateMedia({ media: 'screen' })
  await expect(page.locator('.sheet')).toHaveCSS('font-family', /^Inter/)
  await page.getByLabel('只看有模拟股数的计划').check()
  await expect(page.locator('.sheet .reason')).toHaveCount(0)
})

test('frozen portfolio remains separate from personal records', async ({ page }) => {
  await nav(page, '计划复盘')
  await page.getByText('系统首版跟踪').click()
  await page.locator('.period button').first().click()
  await expect(page.locator('.editions')).toContainText('CNY')
  await expect(page.locator('.edition')).toHaveCount(1)
  await page.getByLabel('仅看不重叠批次').check()
  await page.locator('.edition .summary').click()
  await expect(page.locator('.edition .details')).toContainText('模拟损益')
  await expect(page.locator('.editions .pager')).toContainText('共 1 项')
  await page.locator('.period button').last().click()
  await expect(page.locator('.edition .details')).toHaveCount(0)
  await page.locator('[aria-label="市场"] button').last().click()
  await expect(page.locator('.editions')).toContainText('USD')
  const downloading = page.waitForEvent('download')
  await page.getByText('导出首版记录', { exact: true }).click()
  const file = await downloading
  expect(await readFile(await file.path(), 'utf8')).toContain('"us","63"')
  await page.getByText('我保存的计划').click()
  await expect(page.locator('.editions')).toHaveCount(0)
})

test('timing sensitivity switches and portfolio risk limits survive reload', async ({ page }) => {
  await nav(page, '历史验证')
  await page.locator('.period button').first().click()
  await expect(page.locator('.offset-panel .intro')).toContainText('5 组起始日')
  await page.locator('.conditional .expand').click()
  await expect(page.locator('.conditional tbody tr')).toHaveCount(4)
  await page.getByText('仅区间内', { exact: true }).click()
  await page.getByText('2024 选型段', { exact: true }).click()
  await expect(page.locator('.offset-panel button.on')).toHaveCount(2)
  await page.getByText('2025 起检验段', { exact: true }).click()
  await page.locator('.period button').last().click()
  await expect(page.locator('.offset-panel .intro')).toContainText('63 组起始日')
  await nav(page, '偏好设置')
  const risk = page.getByLabel('组合风险额度')
  await risk.fill('1.35')
  await page.getByText('保存预算与约束').click()
  await expect(page.locator('.toasts')).toContainText('预算已保存')
  await page.reload()
  await expect(risk).toHaveValue('1.35')
  await page.getByText('恢复示例参数').click()
  await expect(risk).toHaveValue('2')
})

test('trace a material to peers, open a company and compare the corresponding sector', async ({ page }) => {
  await nav(page, '行业观察')
  await expect(page.locator('.sector-line')).toHaveCount(6)
  await page.getByText('产业指标', { exact: false }).first().click()
  await expect(page.locator('.indicator')).toHaveCount(1)
  await page.locator('.indicator').getByRole('button', { name: '示例铜价' }).click()
  await expect(page.locator('.history .points')).toContainText('2026-10')
  await expect(page.locator('.history .points')).toContainText('110.00')
  await page.locator('.history').getByRole('button', { name: /电池/ }).click()
  await expect(page.locator('.sector-line[aria-pressed=true]')).toContainText('电池')
  await expect(page.locator('.observations')).toContainText('模拟来源')
  await expect(page.locator('.peer-table tbody tr')).toHaveCount(4)
  await page.locator('.peer-name').first().click()
  await expect(page.locator('.drawer .observations')).toContainText('示例铜价')
  await page.locator('.drawer').getByText('对照同行').click()
  await expect(page.locator('.drawer')).toHaveCount(0)
  await expect(page.locator('.sector-line[aria-pressed=true]')).toContainText('电池')
  await page.getByText('筛选同行').click()
  await expect(page.locator('.catalog tbody tr')).toHaveCount(4)
})

test('manual inventory reserves budget, persists and safely edits on this PC only', async ({ page }) => {
  await nav(page, '三地计划')
  await page.getByRole('button', { name: '已有仓位', exact: true }).click()
  await page.getByLabel('查找已持有股票').fill('600000')
  await page.locator('.inventory .options button').first().click()
  await page.getByLabel('持有股数').fill('1200')
  await page.getByLabel('每股成本').fill('12.56')
  await page.getByLabel('仓位风险预留').fill('5.5')
  await page.getByText('登记仓位', { exact: true }).click()
  await expect(page.locator('.inventory tbody')).toContainText('1,200')
  await expect(page.locator('.allocation-card').first()).toContainText('已有 · 1 只')
  await page.reload()
  await page.getByRole('button', { name: /已有仓位 · 1/ }).click()
  await expect(page.locator('.inventory tbody')).toContainText('600000.SH')
  await page.getByRole('button', { name: '编辑仓位' }).click()
  await page.getByLabel('持有股数').fill('200')
  await page.getByText('更新仓位', { exact: true }).click()
  await expect(page.locator('.inventory tbody')).not.toContainText('1,200')
  await page.getByRole('button', { name: '移除仓位' }).click()
  await page.getByText('确认移除仓位').click()
  await expect(page.locator('.inventory tbody')).toHaveCount(0)
})

test('research brief uses public fields and never embeds private notes, amounts or preferences', async ({
  page,
}) => {
  await nav(page, '偏好设置')
  await page.getByLabel('A 股模拟预算').fill('1234567')
  await page.getByText('保存预算与约束').click()
  await expect(page.locator('.toasts')).toContainText('预算已保存')
  await page.keyboard.press('Control+k')
  await page.locator('.search-field input').fill('600000.SH')
  await expect(page.locator('.match')).toHaveCount(1)
  await page.keyboard.press('Enter')
  const drawer = page.locator('.drawer')
  await drawer.getByText('我的笔记', { exact: true }).click()
  await drawer.getByLabel('自选笔记').fill('秘密标记XYZ-214')
  await drawer.getByText('保存笔记').click()
  await expect(drawer.locator('.star')).toHaveAttribute('aria-pressed', 'true')
  await drawer.getByText('研究简报', { exact: true }).click()
  const preview = drawer.getByLabel('研究简报预览')
  const content = await preview.inputValue()
  expect(content).toContain('600000.SH')
  expect(content).toContain('[P5]')
  expect(content).toContain('[P63]')
  expect(content).toContain('[F1]')
  expect(content).not.toMatch(/秘密标记|仓位市值|股数|1234567|1,234,567|预算金额|模拟占用/)
  await drawer.getByText('反向论证').click()
  await expect(preview).toHaveValue(/尝试证伪/)
  const saving = page.waitForEvent('download')
  await drawer.getByText('保存文本').click()
  const txt = await readFile(await (await saving).path(), 'utf8')
  expect(txt).toContain('尝试证伪')
  expect(txt).not.toContain('秘密标记')
  page.once('dialog', (d) => d.accept())
  await drawer.locator('.star').click()
  await expect(drawer.locator('.star')).toHaveAttribute('aria-pressed', 'false')
})

test('linked listings switch issuer views without mixing currencies', async ({ page }) => {
  await page.keyboard.press('Control+k')
  await page.locator('.search-field input').fill('600000.SH')
  await expect(page.locator('.match')).toHaveCount(1)
  await page.keyboard.press('Enter')
  const related = page.locator('.sibling')
  const listings = related.getByRole('button').filter({ hasNotText: '核对多地信息' })
  await expect(listings).toHaveCount(2)
  await expect(related.getByRole('button', { name: '核对多地信息' })).toBeVisible()
  await listings.filter({ hasText: '00700.HK' }).click()
  await expect(page.locator('.drawer .stock-head')).toContainText('HKD')
  await listings.filter({ hasText: 'SIM0' }).click()
  await expect(page.locator('.drawer .stock-head')).toContainText('USD')
  await page.locator('.drawer').getByText('基本面').click()
  await expect(page.locator('.sibling')).toContainText('存托比例')
})

test('combines recent disclosure topics, scheduled dates and the active stock universe', async ({ page }) => {
  await nav(page, '股票筛选')
  await page.getByText('更多筛选').click()
  const rows = page.locator('.catalog tbody tr')
  await page.getByLabel('近期公告类型').selectOption('回购与分红')
  await expect(rows).toHaveCount(1)
  await page.getByLabel('近期公司日程').selectOption('7')
  await expect(rows).toContainText('600000.SH')
  await expect(rows).toContainText('12/29')
  await page.getByLabel('公司日程类别').selectOption('reportDate')
  await expect(rows).toContainText('12/31')
  await page.getByLabel('公司日程类别').selectOption('exDate')
  await expect(rows).toContainText('除权除息 · 12/29')
  await page.getByLabel('公司日程类别').selectOption('unlockDate')
  await expect(rows).toContainText('预计解禁 · 12/30')
  await page.getByText('重置', { exact: true }).click()
  await expect(page.getByLabel('近期公告类型')).toHaveValue('')
  await expect(page.getByLabel('近期公司日程')).toHaveValue('')
  await expect(rows).toHaveCount(24)
})

test('compare securities on the same market dates and keep lists separate', async ({ page }) => {
  await nav(page, '股票筛选')
  await page.getByLabel('对比 600000.SH', { exact: true }).check()
  await page.getByLabel('对比 600001.SH', { exact: true }).check()
  await page.getByRole('button', { name: /对比 2\/4/ }).click()
  await expect(page.locator('.tiles .tile')).toHaveCount(2)
  await expect(page.locator('.plot-keys')).toContainText('沪深 300')
  const query = page.getByLabel('添加股票到我的对比')
  for (const symbol of ['600002', '600003']) {
    await query.fill(symbol)
    await page.locator('.chooser-results button').first().click()
  }
  await expect(page.locator('.tiles .tile')).toHaveCount(4)
  await query.fill('600004')
  await query.press('Enter')
  await expect(page.locator('.toasts')).toContainText('已选满')
  await query.press('Escape')
  await page.getByRole('button', { name: '252 日', exact: true }).click()
  await expect(page.locator('.comparisons')).toContainText('252 日涨跌')
  await page.getByText('基本面', { exact: true }).click()
  await expect(page.locator('.comparisons')).toContainText('营业收入同比')
  const save = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出对比' }).click()
  const file = await save
  const text = await readFile(await file.path(), 'utf-8')
  expect(text).toContain('600000.SH')
  expect(text).toContain('CNY')
  expect(text).not.toContain('600004.SH')
  await page.reload()
  await expect(page.locator('.tiles .tile')).toHaveCount(4)
  await page.locator('.segment button').filter({ hasText: '美股' }).first().click()
  await expect(page.locator('.plot-keys')).toContainText('标普 500')
  await expect(page.locator('.tiles')).not.toContainText('600000.SH')
  await page.locator('.segment button').filter({ hasText: 'A 股' }).first().click()
  await page.getByLabel('移出对比 600000.SH').click()
  await expect(page.locator('.tiles .tile')).toHaveCount(3)
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.locator('canvas')).toBeVisible()
  expect(await page.locator('.content').evaluate((v) => v.scrollWidth <= v.clientWidth + 1)).toBeTruthy()
})

test('comparison with a missing initial price never substitutes a later starting date', async ({ page }) => {
  await page.route('**/api/stock?*', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    if (data.row.symbol === '600000.SH') data.chart = data.chart.slice(-15)
    await route.fulfill({ response, json: data })
  })
  await nav(page, '股票筛选')
  await page.getByLabel('对比 600000.SH', { exact: true }).check()
  await page.getByLabel('对比 600001.SH', { exact: true }).check()
  await nav(page, '个股对比')
  await expect(page.locator('.chart-panel')).toContainText('未绘制 模拟企业00')
  await expect(page.locator('.plot-keys')).not.toContainText('600000.SH')
  await page.locator('.windows').getByText('5 日', { exact: true }).click()
  await expect(page.locator('.plot-keys')).toContainText('600000.SH')
  await page.unrouteAll({ behavior: 'wait' })
  await page.locator('.tile').first().getByRole('button', { name: '模拟企业00' }).click()
  await page.getByRole('button', { name: '移出个股对比' }).click()
  await page.keyboard.press('Escape')
  await expect(page.locator('.tiles .tile')).toHaveCount(1)
})

test('first update can publish markets independently and recover without a restart', async ({ page }) => {
  const ready = new Set(['cn'])
  const response = await page.request.get('/api/home', { headers: { 'X-Zhiheng': '1' } })
  const snapshot = await response.json()
  await page.route('**/api/home', async (route) => {
    const data = structuredClone(snapshot)
    for (const key of ['cn', 'hk', 'us']) {
      if (ready.has(key)) continue
      const { name, market, clock, currency, timezone } = data.markets[key]
      data.markets[key] = { id: 0, name, market, clock, currency, timezone }
    }
    await route.fulfill({ json: data })
  })
  await page.reload()
  await expect(page.locator('.market-card')).toHaveCount(3)
  await expect(page.locator('.market-card').nth(1)).toContainText('等待首次更新')
  await expect(page.locator('.plan-board')).toContainText('CNY')
  await page.locator('.market-card').nth(1).click()
  await expect(page.locator('.empty-market')).toContainText('港股尚未生成研究快照')
  await nav(page, '股票筛选')
  await expect(page.locator('.catalog')).toHaveCount(0)
  await expect(page.locator('.empty-market')).toBeVisible()
  await nav(page, '三地计划')
  await expect(page.locator('.sheet')).toHaveCount(1)
  await expect(page.locator('.sheet .group')).toHaveCount(2)
  await expect(page.locator('.sheet')).toContainText('CNY')
  ready.clear()
  await page.reload()
  await expect(page.getByText('还没有市场计划')).toBeVisible()
  await expect(page.locator('.sheet')).toHaveCount(0)
  for (const key of ['cn', 'hk', 'us']) ready.add(key)
  await expect(page.locator('.sheet')).toHaveCount(3, { timeout: 15000 })
})

test('ticker-linked news stays separate from researched headlines and supports screening', async ({
  page,
}) => {
  await nav(page, '信息追踪')
  await page.locator('.events-grid nav.tabs').getByText('关联快讯').click()
  await expect(page.locator('.events-grid .wire-note')).toContainText('快讯不参与评分')
  await expect(page.locator('.event-line')).toHaveCount(1)
  await expect(page.locator('.event-line')).toContainText('行业供应链关联（测试）')
  await page.locator('.event-line button').first().click()
  await page.locator('.drawer').getByRole('button', { name: '关联快讯', exact: true }).click()
  await expect(page.locator('.drawer .event-line')).toHaveCount(1)
  await expect(page.locator('.drawer')).toContainText('不计入公司风险')
  await page.keyboard.press('Escape')
  await nav(page, '股票筛选')
  await page.getByText('更多筛选').click()
  await page.getByLabel('有关联快讯').check()
  await expect(page.locator('.catalog tbody tr')).toHaveCount(1)
  await expect(page.locator('.catalog tbody')).toContainText('关联快讯 · 1 条')
  await page.getByText('重置', { exact: true }).click()
  await expect(page.locator('.catalog tbody tr')).toHaveCount(24)
})

test('opening checklist uses exchange time, includes related events and preserves the first edition', async ({
  page,
}) => {
  await nav(page, '偏好设置')
  await page.getByLabel('A 股模拟预算').fill('321000')
  await page.getByText('保存预算与约束').click()
  await expect(page.locator('.toasts')).toContainText('预算已保存')
  await nav(page, '三地计划')
  const panel = page.locator('.opening-check')
  await expect(panel.locator('.slot')).toHaveCount(3)
  await panel.getByRole('button', { name: '美股盘前检查' }).click()
  await expect(panel.locator('.summary')).toContainText('当地 2026-12-28 09:30')
  await expect(panel.locator('.summary')).toContainText('北京 2026-12-28 22:30')
  await panel.getByRole('button', { name: 'A 股盘前检查' }).click()
  await expect(panel.locator('.deltas')).toContainText('预算变化')
  await expect(panel.locator('.summary')).toContainText('北京 2026-12-28 09:30')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.locator('.content').evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBeTruthy()
  await expect(panel.locator('.opening-body')).toBeVisible()
  await panel.getByText('查看信息追踪').click()
  await expect(page.locator('.events-grid')).toBeVisible()
})

test('first-publication candidate checks include zero-share stocks without paper trades', async ({
  page,
}) => {
  await nav(page, '计划复盘')
  await page.getByText('候选检验', { exact: true }).click()
  await page.locator('.period button').first().click()
  const check = page.locator('.candidate-check')
  await expect(check).toContainText('5 个交易日')
  await expect(check).toContainText('不计入资金损益')
  await expect(check).toContainText('下一批在')
  await expect(page.locator('.signals tbody tr').first()).toContainText('等待开盘')
  await page.getByText('如何比较两组结果').click()
  await expect(check).toContainText('20 个基点')
  await page.getByLabel('仅看不重叠批次').check()
  await page.getByLabel('筛选候选记录').selectOption('missing')
  await expect(page.locator('.signals')).toContainText('当前筛选条件下没有记录')
  await expect(page.getByText('导出候选明细')).toBeDisabled()
  await page.getByLabel('筛选候选记录').selectOption('all')
  const download = page.waitForEvent('download')
  await page.getByText('导出候选明细').click()
  const file = await download
  const value = await readFile(await file.path(), 'utf-8')
  expect(value).toContain('原模拟股数')
  expect(value).toContain('加压回报')
  expect(value).toContain('等待开盘')
  expect(value.trim().split('\r\n').length).toBe((await page.locator('.signals tbody tr').count()) + 1)
  await page.locator('[aria-label="市场"] button').nth(1).click()
  await expect(check).toContainText('恒生指数')
  await page.locator('.period button').last().click()
  await expect(check).toContainText('63 个交易日')
  await page.getByText('系统首版跟踪').click()
  await expect(page.locator('.editions')).toContainText('HKD')
})

test('mature signal comparisons show matched exposure, missing data suppresses averages', async ({
  page,
}) => {
  let gap = false
  await page.route('**/api/forward?*', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    const v = data.rows[0].items[0]
    v.shares = 0
    v.observation = {
      state: 'complete',
      label: '到期复盘',
      return: 0.043,
      index: gap ? null : 0.032,
      stressed: 0.0409,
      inside: false,
      last: '2026-12-24',
      opening: 20,
    }
    data.rows[0].items = [v]
    data.rows[0].due = true
    data.signals = {
      ...data.signals,
      total: 1,
      watch: 1,
      entered: 0,
      missed: 1,
      matured: 1,
      comparable: gap ? 0 : 1,
      gaps: gap ? 1 : 0,
      sampleSize: 1,
      inRange: 0,
      all: 0.043,
      allStressed: 0.0409,
      index: 0.032,
      band: 0,
      bandIndex: 0,
      bandStressed: 0,
    }
    await route.fulfill({ response, json: data })
  })
  await nav(page, '计划复盘')
  await page.getByText('候选检验', { exact: true }).click()
  await expect(page.locator('.comparisons tbody tr')).toHaveCount(2)
  await expect(page.locator('.comparisons tbody tr').first()).toContainText('+1.10%')
  await expect(page.locator('.comparisons tbody tr').last()).toContainText('0.00%')
  await page.getByLabel('筛选候选记录').selectOption('watch')
  await expect(page.locator('.signals tbody')).toContainText('零股观察')
  await expect(page.locator('.signals tbody')).toContainText('区间外')
  gap = true
  await page.locator('[aria-label="市场"] button').last().click()
  await expect(page.locator('.candidate-check .caution')).toContainText('平均回报已暂停')
  await expect(page.locator('.comparisons')).toHaveCount(0)
  await page.getByLabel('筛选候选记录').selectOption('missing')
  await expect(page.locator('.signals tbody')).toContainText('指数待补')
})

test('official releases filter by agency without hiding or changing company notices', async ({ page }) => {
  await nav(page, '信息追踪')
  const grid = page.locator('.events-grid')
  await page.getByLabel('股票范围').selectOption('plans')
  await page.getByText('仅待复核', { exact: true }).click()
  await grid.locator('nav.tabs').getByText('政策与数据').click()
  await expect(grid.locator('.wire-note')).toContainText('2 个发布来源')
  await expect(grid.locator('.event-line')).toHaveCount(2)
  await page.getByLabel('按发布机构筛选').selectOption('统计机构示例')
  await expect(grid.locator('.event-line')).toHaveCount(1)
  await expect(grid.locator('.event-line')).toContainText('模拟经济数据')
  await expect(grid.locator('.event-line')).not.toContainText('模拟监管通报')
  await expect(grid.locator('.event-line a')).toHaveAttribute('target', '_blank')
  await grid.locator('nav.tabs').getByText('公司公告').click()
  await expect(page.getByLabel('按发布机构筛选')).toHaveCount(0)
  await expect(grid.locator('.event-line')).toContainText('回购股份（测试）')
  await grid.locator('nav.tabs').getByText('政策与数据').click()
  await expect(page.getByLabel('按发布机构筛选')).toHaveValue('')
  await expect(grid.locator('.event-line')).toHaveCount(2)
})

test('news discovery requests one bounded market batch and exposes distinct coverage states', async ({
  page,
}) => {
  await page.route('**/api/stocks?*', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    for (const [i, row] of data.items.entries()) {
      row.newsChecked = i < 2
      row.newsIncomplete = i === 2
      if (i === 0) {
        row.newsCount = 2
        row.latestNews = '2026-12-23'
      }
    }
    await route.fulfill({ response, json: data })
  })
  await nav(page, '股票筛选')
  await page.getByText('更多筛选').click()
  const select = page.getByLabel('个股新闻查询')
  for (const [key, title] of [
    ['matched', '已匹配'],
    ['empty', '已查无匹配'],
    ['partial', '来源不可用'],
  ]) {
    await select.selectOption(key)
    await expect(page.locator('.catalog tbody tr')).toHaveCount(1)
    await expect(page.locator('.catalog tbody')).toContainText(title)
  }
  await select.selectOption('unchecked')
  await expect(page.locator('.catalog tbody tr')).toHaveCount(21)
  await select.selectOption('matched')
  const download = page.waitForEvent('download')
  await page.getByText('导出 CSV').click()
  const file = await download
  const values = await readFile(await file.path(), 'utf8')
  expect(values).toContain('个股新闻条数')
  expect(values).toContain('2026-12-23')
  expect(values.trim().split('\r\n').length).toBe(2)
  await nav(page, '数据中心')
  await expect(page.locator('.news-coverage')).toContainText('48 小时')
  await expect(page.getByRole('button', { name: '已查完本期' })).toBeDisabled()
  await page.route('**/api/home', async (route) => {
    const response = await route.fetch()
    const home = await response.json()
    home.markets.cn.coverage.ratedNewsChecked = 7
    await route.fulfill({ response, json: home })
  })
  await page.reload()
  await expect(page.locator('.news-coverage')).toContainText('7 / 24')
  await page.route('**/api/refresh', async (route) => {
    await route.fulfill({ json: { id: 55, running: false, errors: {}, done: [], progress: 100 } })
  })
  const request = page.waitForRequest('**/api/refresh')
  await page.getByRole('button', { name: '扩充个股新闻' }).click()
  expect((await request).postDataJSON()).toEqual({ market: 'cn', mode: 'news' })
})

test('cross-market references preserve scope, keep unverified media out of exports, and use the chosen horizon', async ({
  page,
}) => {
  await nav(page, '三地计划')
  // The plan page is loaded on demand. count() alone can run before the view mounts.
  await expect(page.locator('.sheet .group')).toHaveCount(6)
  const count = await page.locator('.sheet tbody tr').count()
  expect(count).toBeGreaterThan(0)
  await page.getByRole('button', { name: '核查依据' }).click()
  await expect(page.locator('.reading-sheet')).toHaveCount(6)
  await expect(page.locator('.reading-row')).toHaveCount(count)
  await expect(page.locator('.reading-sheet .print-only').first()).toBeHidden()
  await page.locator('.book-filters button').filter({ hasText: '港股' }).click()
  await page.locator('.book-filters button').filter({ hasText: '63 日' }).click()
  await expect(page.locator('.reading-sheet')).toHaveCount(1)
  await expect(page.locator('.reading-sheet')).toContainText('港股 · 长期 63 日')
  const rows = page.locator('.reading-row')
  await expect(rows.first().locator('.documents')).toContainText('已查无匹配')
  await page.locator('.reading-toolbar button').filter({ hasText: '资料缺口' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出依据' }).click()
  const content = await readFile(await (await download).path(), 'utf8')
  expect(content).not.toContain('模拟股数')
  expect(content).not.toContain('资金占用')
  expect(content).not.toContain('只写入测试工作区')
  expect(content).toContain('公告原文链接')
  expect(content).toContain('新闻查询情况')
  expect(content).not.toContain('行业供应链关联')
  const data = content.split('\r\n').slice(1)
  expect(data.length).toBe(await rows.count())
  expect(data.every((r) => r.startsWith('"港股"') && r.includes('"63"'))).toBeTruthy()
  await rows.first().locator('.company').click()
  await expect(page.locator('.drawer .plan-detail')).toContainText('63 日')
  await page.keyboard.press('Escape')
  for (const width of [1340, 1100, 760, 410]) {
    await page.setViewportSize({ width, height: 880 })
    const overflow = await page.locator('.reading-list').evaluate((el) => el.scrollWidth - el.clientWidth)
    expect(overflow).toBeLessThanOrEqual(1)
  }
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('.reading-sheet .print-only')).toBeVisible()
  await expect(page.locator('.reading-toolbar')).toBeHidden()
  await expect(page.locator('.reading-sheet')).toBeVisible()
  await page.emulateMedia({ media: 'screen' })
  await page.getByRole('button', { name: '资金计划' }).click()
  await expect(page.locator('.sheet .group')).toHaveCount(1)
  await expect(page.locator('.sheet tbody tr')).toHaveCount(data.length)
})

test('priority references remain distinct from company dates, incomplete sources and market-wide events', async ({
  page,
}) => {
  let code = ''
  await page.route('**/api/home', async (route) => {
    const response = await route.fetch()
    const home = await response.json()
    const market = home.markets.cn
    const p = market.plans['63'].items[0]
    code = p.symbol
    market.references[code].news = {
      status: 'partial',
      count: 1,
      priority: true,
      lead: { day: p.asOf, title: '监管测试线索', source: '模拟媒体', url: 'https://example.com/article' },
    }
    market.references[code].filing = {
      status: 'checked',
      count: 1,
      priority: false,
      lead: { day: p.asOf, title: '普通公告示例', source: '模拟机构', url: 'javascript:alert(1)' },
    }
    p.events = [
      { title: '宏观发布日期', day: p.entry, symbol: '', source: '宏观机构' },
      {
        title: '测试业绩披露',
        symbol: code,
        day: p.expires,
        source: '发行人',
        url: 'https://example.com/earnings',
      },
      { title: '计划期外', symbol: code, day: '2030-01-01', source: '发行人' },
    ]
    await route.fulfill({ response, json: home })
  })
  await page.reload()
  await nav(page, '三地计划')
  await page.getByRole('button', { name: '核查依据' }).click()
  await page.locator('.reading-toolbar button').filter({ hasText: '标题待核' }).click()
  const target = page.locator('.reading-row')
  await expect(target).toHaveCount(1)
  await expect(target).toContainText(code)
  await expect(target.locator('.priority')).toContainText('监管测试线索')
  await expect(target.locator('.priority a')).toHaveAttribute('href', 'https://example.com/article')
  await expect(target.locator('.gap-note')).toContainText('来源不全')
  await expect(target.locator('a[href^="javascript"]')).toHaveCount(0)
  await expect(target).not.toContainText('宏观发布日期')
  await expect(target).not.toContainText('计划期外')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出依据' }).click()
  const content = await readFile(await (await download).path(), 'utf8')
  expect(content).toContain('监管测试线索')
  expect(content).toContain('https://example.com/article')
  expect(content).not.toContain('javascript:')
  await page.locator('.reading-toolbar button').filter({ hasText: '公司日程' }).click()
  await expect(page.locator('.reading-sheet')).toContainText('测试业绩披露')
  await page.locator('.book-filters button').filter({ hasText: '5 日' }).click()
  await expect(page.getByRole('button', { name: '导出依据' })).toBeDisabled()
  await expect(page.locator('.reading-list .empty')).toBeVisible()
})
