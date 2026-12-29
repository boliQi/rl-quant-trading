import { test, expect } from '@playwright/test'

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
      if (await phone.locator('.summary').count()) {
        await phone.locator('.summary').first().click()
        await expect(phone.locator('.brief-detail')).toContainText('研究依据')
        const chart = phone.locator('.phone-chart')
        await expect(chart).toBeVisible()
        await chart.getByRole('button', { name: '20日', exact: true }).tap()
        await expect(chart.getByRole('slider')).toHaveAttribute('aria-valuemax', '19')
        await chart.locator('.legend button').tap()
        await expect(chart.getByRole('slider')).toHaveAttribute('aria-label', '区间涨跌幅对比')
        await chart.getByRole('slider').tap({ position: { x: 12, y: 28 } })
        await expect(chart.locator('.chart-tip')).toBeVisible()
        await chart.getByRole('button', { name: '120日' }).tap()
        await expect(chart.getByRole('slider')).toHaveAttribute('aria-valuemax', '119')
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
