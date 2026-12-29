import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import type { SessionData } from '../src/sessionMoves'
import type { Home } from '../src/types'

const open = async (page: Page) => {
  await page.goto('/')
  await page.locator('.market-card').last().click()
  await expect(page.locator('.board-links .move-trigger')).toBeVisible()
}
const errors: string[] = []
test.beforeEach(({ page }) => {
  errors.length = 0
  page.on('pageerror', (e) => errors.push(e.message))
})
test.afterEach(() => expect(errors).toEqual([]))

test('local moves are lazy, synchronize the chosen name and open the matching study', async ({ page }) => {
  let calls = 0,
    expected = 0
  page.on('request', (r) => {
    if (r.url().includes('/api/session_moves?')) calls++
  })
  await open(page)
  const picks = page.locator('.plan-board .candidate')
  expected = await picks.count()
  const selected = picks.nth(1)
  await selected.click()
  expect(calls).toEqual(0)
  const chart = page.locator('.plan-preview .preview-graph')
  await expect(chart.getByRole('slider')).toHaveAttribute('aria-valuemax', '60')
  const sixty = await chart.locator('.legend span b').innerText()
  const name = await selected.locator('.ticker b').innerText()
  const response = page.waitForResponse((r) => r.url().includes('/api/session_moves?'))
  await page.locator('.board-links .move-trigger').click()
  const data: SessionData = await (await response).json()
  expect(data.items.length).toBe(expected)
  const dialog = page.locator('.move-dialog')
  await expect(dialog.locator('.history h3')).toHaveText(name)
  await expect(dialog.locator('.stock')).toHaveCount(expected)
  await expect(dialog.locator('.stock').nth(1).locator('.total')).toHaveText(sixty)
  const graph = dialog.getByRole('slider')
  await graph.focus()
  await graph.press('Home')
  await graph.press('ArrowRight')
  await expect(graph).toHaveAttribute('aria-valuenow', '2')
  await graph.press('End')
  await expect(graph).toHaveAttribute('aria-valuenow', '60')
  await dialog.getByRole('button', { name: '上一交易日' }).click()
  await expect(graph).toHaveAttribute('aria-valuenow', '59')
  await dialog.getByRole('button', { name: '20 日', exact: true }).click()
  await expect(graph).toHaveAttribute('aria-valuenow', '20')
  await dialog.getByRole('button', { name: '逐日', exact: true }).click()
  await dialog.getByRole('checkbox').uncheck()
  await expect(dialog.locator('.legend .index')).toHaveCount(0)
  await dialog.getByRole('button', { name: '查看逐日明细' }).click()
  await expect(dialog.locator('tbody tr')).toHaveCount(20)
  const download = page.waitForEvent('download')
  await dialog.getByRole('button', { name: '导出逐日' }).click()
  const result = await readFile(await (await download).path(), 'utf8')
  expect(result.split('\r\n')).toHaveLength(expected * 20 + 1)
  expect(result).toContain('累计隔夜')
  expect(result).toContain(data.items[1].symbol)
  await dialog.locator('.stock').first().click()
  await expect(dialog.locator('.history h3')).toHaveText(data.items[0].name)
  for (const width of [320, 390, 540, 810, 962, 1024, 1280, 1920]) {
    await page.setViewportSize({ width, height: 850 })
    await expect.poll(() => dialog.evaluate((r) => r.scrollWidth - r.clientWidth)).toBeLessThan(2)
    await expect
      .poll(() => page.locator('.board-links').evaluate((r) => r.scrollWidth - r.clientWidth))
      .toBeLessThan(2)
  }
  expect(calls).toEqual(1)
  await dialog.getByRole('button', { name: '查看时段检验' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByRole('button', { name: '时段检验', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
})

test('partial coverage is not filled, missing benchmark does not change the selected stock', async ({
  page,
}) => {
  await page.route('**/api/session_moves?*', async (r) => {
    const d: SessionData = await (await r.fetch()).json()
    const ok = { gap: 0.01, session: -0.005, total: 1.01 * 0.995 - 1, adjusted: false, verified: false }
    d.items.forEach((v) => {
      v.values = v.values.map(() => ok)
    })
    d.index.values = d.index.values.map(() => ok)
    d.index.values[d.index.values.length - 1] = { reason: 'missing' }
    d.items[0].values.splice(-7, 7, ...Array(7).fill({ reason: 'conflict' }))
    d.items[1].values.splice(-6, 6, ...Array(6).fill({ reason: 'missing' }))
    await r.fulfill({ json: d })
  })
  await open(page)
  await page.locator('.board-links .move-trigger').click()
  const dialog = page.locator('.move-dialog')
  await dialog.locator('.stock').first().click()
  const total = dialog.getByRole('button', { name: '累计', exact: true })
  await expect(total).toBeDisabled()
  await expect(dialog.locator('.after')).toContainText('行情有分歧 7 日')
  await expect(dialog.locator('.stock').first()).toContainText('—')
  await dialog.locator('.stock').nth(1).click()
  await expect(total).toBeEnabled()
  await expect(dialog.locator('.stock').nth(1)).toContainText('+' + ((1.01 ** 54 - 1) * 100).toFixed(2) + '%')
  await expect(dialog.locator('.after')).toContainText('54 / 60')
  await dialog.locator('.stock').nth(2).click()
  await expect(dialog.locator('.after')).toContainText('指数累计留空')
  await expect(dialog.locator('.legend .index strong')).toHaveText('—')
  await expect(dialog.locator('.legend .total strong')).toHaveText(
    '+' + ((Math.pow(1.01 * 0.995, 60) - 1) * 100).toFixed(2) + '%',
  )
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
})

test('one ticker respects stale responses and closes independently of the drawer', async ({ page }) => {
  let calls = 0
  await page.route('**/api/session_moves?*', async (r) => {
    const d: SessionData = await (await r.fetch()).json()
    expect(d.items).toHaveLength(1)
    if (!calls++) d.id++
    await r.fulfill({ json: d })
  })
  await open(page)
  await page.locator('.plan-board .candidate').first().press('Enter')
  const drawer = page.locator('.drawer')
  await drawer.getByRole('button', { name: '行情走势', exact: true }).click()
  const opener = drawer.locator('.move-trigger')
  await opener.click()
  const dialog = page.locator('.move-dialog')
  await expect(dialog).toContainText('行情版本或日线不一致')
  await dialog.getByRole('button', { name: '重试拆解' }).click()
  await expect(dialog.locator('.stock')).toHaveCount(1)
  await dialog.getByRole('slider').focus()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(drawer).toBeVisible()
  await expect(opener).toBeFocused()
  expect(calls).toBe(2)
})

test('an open market distinguishes the close date from the current local session', async ({ page }) => {
  await page.route('**/api/home', async (r) => {
    const d: Home = await (await r.fetch()).json()
    Object.assign(d.markets.us, { stale: false, asOf: '2026-12-28' })
    d.markets.us.coverage.provisional = false
    Object.assign(d.markets.us.clock, { state: '交易中', local: '2026-12-29T10:00-05:00' })
    await r.fulfill({ json: d })
  })
  await page.goto('/')
  const card = page.locator('.market-card').last()
  await expect(card).toHaveAttribute('title', /当地 12\/29 10:00.*交易中.*2026-12-28 收盘/)
  for (const width of [320, 390, 700, 701, 850, 880, 961, 1024, 1150, 1240, 1440]) {
    await page.setViewportSize({ width, height: 820 })
    const timing = card.locator(width > 700 ? '.idx-session' : '.mobile-session')
    await expect(timing).toBeVisible()
    await expect(timing).toContainText('12/28 收')
    await expect(timing).toContainText('交易中')
    expect(await card.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThan(2)
  }
})
