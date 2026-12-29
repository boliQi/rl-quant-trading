import { test, expect, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import type { PriceArchive } from '../src/priceArchive'
import type { Bar } from '../src/types'

async function openPrice(page: Page) {
  await page.goto('/')
  await page.getByTitle('打开行情中心').first().click()
  await page.getByRole('button', { name: '日线档案', exact: true }).click()
  return page.getByRole('dialog', { name: '日线档案' })
}

test('archive uses the published ticker, supports daily-only, and leaves the terminal chart alone', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const pending = page.waitForResponse(/\/api\/price_archive\?/)
  const dialog = await openPrice(page)
  const response = await pending
  expect(response.ok()).toBeTruthy()
  const data = (await response.json()) as PriceArchive
  expect(data.id).toEqual(Number(new URL(response.url()).searchParams.get('version')))
  expect(data.daily.bars.at(-1)?.[0]).toEqual(data.asOf)
  await expect(dialog.locator('.file').last()).toBeEnabled()
  await dialog.locator('.file').last().click()
  await expect(dialog.locator('canvas').first()).toBeVisible()
  const pref = await page.evaluate(() => sessionStorage.getItem('chart-period'))
  await dialog.getByRole('button', { name: '月K' }).click()
  await dialog.getByRole('button', { name: '裸K' }).click()
  await expect(dialog.getByText('更多历史')).toHaveCount(0)
  await expect(dialog.getByText('画线')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(await page.evaluate(() => sessionStorage.getItem('chart-period'))).toEqual(pref)
  await expect(page.locator('.instrument .k-panel canvas').first()).toBeVisible()
  expect(errors).toEqual([])
})
function sample(file: PriceArchive) {
  const row = (day: string, c: number): Bar => [day, c, c, c, c, 500, null]
  // A gap on either side invalidates the next comparison.
  file.archive = {
    source: '档案来源',
    reason: null,
    bars: [
      row('2026-01-07', 4),
      row('2026-01-08', 5),
      row('2026-01-09', 5),
      row('2026-01-12', 5.5),
      row('2026-01-13', 5.5),
      row('2026-02-04', 6),
    ],
  }
  file.daily = {
    source: '日常来源',
    reason: null,
    bars: [
      row('2026-01-07', 8),
      row('2026-01-09', 10),
      row('2026-01-12', 11),
      row('2026-01-13', 11.01),
      row('2026-01-29', 11),
      row('2026-02-04', 11),
      row(file.asOf, 12),
    ],
  }
  file.listed = null
  return file
}
test('gaps, independently rebased closes, matched returns, CSV, date jump and small screens', async ({
  page,
}) => {
  await page.route('**/api/price_archive?*', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: sample(await res.json()) })
  })
  const dialog = await openPrice(page)
  const pick = (name: string) => dialog.getByRole('button', { name, exact: true })
  await expect(dialog.locator('.file').first()).toHaveAttribute('aria-pressed', 'true')
  await pick('逐日核对').click()
  const body = dialog.locator('tbody tr')
  await expect(body).toHaveCount(8)
  await expect(body.filter({ hasText: '2026-01-12' })).toContainText('差在 1 基点内')
  await expect(body.filter({ hasText: '基期不同' })).toHaveCount(2)
  await expect(body.filter({ hasText: '2026-01-09' }).locator('td').last()).toHaveText('—')
  await expect(body.filter({ hasText: '2026-01-13' }).locator('td').last()).toHaveText('+9.091')
  await dialog.getByLabel('月份').selectOption('01')
  await dialog.locator('.filters button').filter({ hasText: '仅档案' }).click()
  await expect(body).toHaveCount(1)
  const getFile = page.waitForEvent('download')
  await pick('导出筛选结果').click()
  const csv = await readFile(await (await getFile).path(), 'utf-8')
  expect(csv.trim().split(/\r?\n/)).toHaveLength(2)
  expect(csv).toContain('日常减档案')
  expect(csv).toContain('仅档案')
  expect(csv).toContain('档案来源')
  expect(csv).not.toContain('2026-01-12')
  for (const width of [1150, 390, 320]) {
    await page.setViewportSize({ width, height: 812 })
    await expect.poll(() => dialog.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThan(2)
  }
  await pick('查看2026-01-08长期档案').click()
  await expect(dialog.locator('.k-bar')).toContainText('2026-01-08')
  await pick('返回核对').click()
  await expect(body).toHaveCount(1)
  await dialog.getByLabel('月份').selectOption('02')
  await expect(pick('导出筛选结果')).toBeDisabled()
  await pick('清空筛选').click()
  await expect(body).toHaveCount(8)
  await pick('关闭日线档案').click()
  await expect(dialog).toHaveCount(0)
})
test('rejects mixed versions, symbols and unordered data, then recovers on retry', async ({ page }) => {
  let step = 0
  await page.route('**/api/price_archive?*', async (route) => {
    const res = await route.fetch()
    const data = sample(await res.json())
    if (step === 0) data.id++
    if (step === 1) data.symbol = 'WRONG'
    if (step === 2) data.archive.bars.reverse()
    if (step === 3) data.archive.bars[0][0] = '2025-02-29'
    if (step === 4) data.daily.bars.pop()
    step++
    await route.fulfill({ json: data })
  })
  const dialog = await openPrice(page)
  for (let i = 0; i < 5; i++) {
    await expect(dialog).toContainText('请重新打开档案')
    await expect(dialog.locator('canvas')).toHaveCount(0)
    await dialog.getByRole('button', { name: '重试' }).click()
  }
  await expect(dialog.locator('canvas').first()).toBeVisible()
})
