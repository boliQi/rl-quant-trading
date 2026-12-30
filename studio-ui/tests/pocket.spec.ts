import { test, expect } from '@playwright/test'
import { gate, type BriefReport } from '../src/pocket'

test('time and quote checks take precedence over an unblocked simulation', () => {
  const candidate = { entry: '2026-12-30', opening: '2026-12-30T09:30:00+08:00', blockers: [] }
  const market = { stale: false, provisional: false }
  const at = Date.parse(candidate.opening)
  expect(gate(candidate, at - 1, market)).toBe('模拟候选')
  expect(gate(candidate, at, market)).toBe('开盘已过')
  expect(gate({ ...candidate, blockers: ['未满足'] }, at - 1, market)).toBe('仅观察')
  expect(gate(candidate, at - 1, { stale: true })).toBe('待更新')
  expect(gate(candidate, at - 1, { ...market, provisional: true })).toBe('待更新')
  for (const opening of ['', '2026-12-30T09:30:00', '2026-12-31T09:30:00+08:00']) {
    expect(gate({ ...candidate, opening }, at - 1, market)).toBe('时间待核')
  }
})

test('unavailable ranks and report dates stay blank on a partial brief', async ({ page }) => {
  await page.route('**/api/pocket', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    const report: BriefReport = json.report
    for (const market of report.markets) {
      for (const group of Object.values(market.groups)) {
        for (const note of group.items) {
          delete note.position
          delete note.financial
          delete note.checks
        }
      }
    }
    await route.fulfill({ response, json })
  })
  await page.goto('/#/book/cn')
  await page.getByRole('button', { name: '随身简报', exact: true }).click()
  const preview = page.locator('.folio')
  await preview.getByRole('button', { name: '对照', exact: true }).click()
  const row = preview.locator('.brief-compare button').first()
  await expect(row.locator(':scope > b')).toHaveText(['—', '—'])
  await expect(row).toContainText('缺资料')
  await row.click()
  await expect(preview.locator('.checks')).toContainText('缺少可核对的财务资料')
  await expect(preview.locator('.checks')).toContainText('当前无可匹配的双周期排名')
  await expect(preview.locator('.run-list')).toHaveCount(0)
})

test('pocket preview, six sheets and one-time read-only delivery on loopback', async ({ page, browser }) => {
  const failures: string[] = []
  page.on('pageerror', (e) => failures.push(e.message))
  await page.goto('/#/book/cn')
  await page.getByRole('button', { name: '随身简报', exact: true }).click()
  await expect(page.locator('.folio')).toBeVisible()
  await expect(page.locator('.brief-sheet')).toHaveCount(6)
  const pdf = await page.pdf({ printBackground: true, preferCSSPageSize: true })
  expect(pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)).toHaveLength(6)
  await page.emulateMedia({ media: 'screen' })
  const send = page.getByRole('button', { name: '生成一次性二维码' })
  const read = page.waitForResponse((r) => r.url().endsWith('/api/pocket_open'))
  await send.click()
  const receipt = await (await read).json()
  const mark = page.getByRole('img', { name: '一次性领取二维码' })
  await expect(mark).toBeVisible()
  expect(receipt.url).toMatch(/^http:\/\/127\.0\.0\.1:\d+\/#[-_\w]{32}$/)
  const phone = await browser.newPage({
    isMobile: true,
    hasTouch: true,
    viewport: { width: 390, height: 844 },
  })
  phone.on('pageerror', (e) => failures.push(e.message))
  const paths: string[] = []
  phone.on('request', (r) => paths.push(new URL(r.url()).pathname))
  await phone.goto(receipt.url)
  await expect(phone.locator('.receiver')).toBeVisible()
  expect(new URL(phone.url()).hash).toBe('')
  await expect(phone.locator('.folio')).toHaveCount(0)
  await phone.getByRole('button', { name: '打开简报 →' }).click()
  await expect(phone.locator('.folio')).toBeVisible()
  await expect(page.getByText(/已领取，入口已关闭/)).toBeVisible()
  await expect(mark).not.toBeVisible()
  expect(paths.filter((v) => !v.startsWith('/assets/'))).toEqual(['/', '/receive'])
  let plots = 0
  for (const label of ['港股', '美股', 'A 股']) {
    await phone.getByRole('button', { name: label, exact: true }).click()
    for (const h of ['短期 · 5 日', '中长期 · 63 日']) {
      await phone.getByRole('button', { name: h, exact: true }).click()
      await expect(phone.getByRole('button', { name: h, exact: true })).toHaveAttribute(
        'aria-pressed',
        'true',
      )
      const cards = phone.locator('.summary')
      const count = await cards.count()
      if (count) {
        await expect(phone.locator('.check-strip')).toContainText('有披露或公告日')
        await phone.getByRole('button', { name: '对照', exact: true }).tap()
        const rows = phone.locator('.brief-compare button')
        await expect(rows).toHaveCount(count)
        await expect(phone.locator('.cmp-head .chosen')).toHaveText(h.startsWith('短期') ? '5 日' : '63 日')
        const index = Math.min(1, count - 1)
        const symbol = await rows.nth(index).locator('small').first().innerText()
        await rows.nth(index).tap()
        await expect(cards.nth(index)).toHaveAttribute('aria-expanded', 'true')
        await expect(cards.nth(index)).toContainText(symbol)
        await expect(phone.locator('.brief-detail')).toContainText('研究依据')
        await expect(phone.locator('.checks .sources')).toContainText('公司公告')
        await expect(phone.locator('.checks .sources')).toContainText('个股新闻')
        await expect(phone.locator('.checks')).toContainText(/双周期综合排名|当前无可匹配的双周期排名/)
        await phone.getByRole('button', { name: '返回对照', exact: true }).tap()
        await expect(rows.nth(index)).toBeFocused()
        await phone.getByRole('button', { name: '卡片', exact: true }).tap()
        await cards.first().tap()
        const chart = phone.locator('.phone-chart')
        await expect(chart).toBeVisible()
        await chart.getByRole('button', { name: '20日', exact: true }).tap()
        await expect(chart.getByRole('slider')).toHaveAttribute('aria-valuemax', '20')
        await chart.locator('.legend button').tap()
        await expect(chart.getByRole('slider')).toHaveAttribute('aria-label', '区间涨跌幅对比')
        await chart.getByRole('slider').tap({ position: { x: 12, y: 28 } })
        await expect(chart.locator('.chart-tip')).toBeVisible()
        await chart.getByRole('button', { name: '120日' }).tap()
        await expect(chart.getByRole('slider')).toHaveAttribute('aria-valuemax', '120')
        plots++
      }
      for (const width of [320, 375, 430]) {
        await phone.setViewportSize({ width, height: 825 })
        expect(await phone.evaluate(() => document.body.scrollWidth - innerWidth)).toBeLessThan(2)
      }
    }
  }
  expect(paths.filter((v) => !v.startsWith('/assets/'))).toEqual(['/', '/receive'])
  expect(plots).toBeGreaterThan(0)
  await phone.close()
  await send.click()
  await expect(mark).toBeVisible()
  await page.getByRole('button', { name: '关闭入口' }).click()
  await expect(mark).not.toBeVisible()
  await expect(send).toBeEnabled()
  expect(failures).toEqual([])
})
