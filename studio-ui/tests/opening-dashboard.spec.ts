import { test, expect } from '@playwright/test'
import { boardEdition, type Review } from '../src/opening'
import type { Plan, Home } from '../src/types'

function publication(items: Plan[], id: number, checked: boolean): Review {
  const first = items[0]
  const group = {
    version: id,
    created: first.asOf + 'T08:20:00Z',
    method: 'blend',
    items: items.map((item, i) => {
      const conflict = checked && i === 1
      return {
        symbol: item.symbol,
        name: item.name,
        price: item.price,
        low: item.levels.low,
        high: item.levels.high,
        funded: i !== 0,
        result: !checked ? ('unread' as const) : conflict ? ('conflict' as const) : ('inside' as const),
        inside: checked && !conflict ? true : null,
        gap: checked && !conflict ? 0 : null,
        open: checked && !conflict ? item.price : null,
        evidence: checked
          ? {
              quote: item.price,
              daily: item.price + (conflict ? 0.02 : 0),
              quoteIssue: null,
              dailyIssue: null,
            }
          : undefined,
      }
    }),
  }
  return {
    id,
    day: first.asOf,
    through: first.asOf,
    entry: first.entry,
    opening: first.opening,
    expires: first.expires,
    dates: [first.asOf],
    online: true,
    lists: { first: { ...group, items: group.items.slice(1) }, latest: group },
    source: checked ? 'checked' : 'none',
    readAt: checked ? first.opening : null,
    retryAt: null,
  }
}

test('a board cannot borrow rows from an earlier edition or a different window', () => {
  const items = ['AAA', 'BBB'].map((symbol) => ({
    symbol,
    name: symbol,
    price: 12,
    levels: { low: 11, high: 13 },
    asOf: '2026-12-24',
    entry: '2026-12-25',
    expires: '2027-01-06',
    opening: '2026-12-25T09:30:00+08:00',
  })) as Plan[]
  const review = publication(items, 35, true)
  expect(boardEdition(review, items)).toBe('latest')
  expect(boardEdition(review, items.slice(1))).toBeUndefined()
  expect(boardEdition(review, items.slice().reverse())).toBeUndefined()
  for (const change of [
    { price: 13 },
    { asOf: '2026-12-23' },
    { entry: '2026-12-26' },
    { expires: '2027-01-08' },
    { opening: '2026-12-25T09:31:00+08:00' },
    { levels: { ...items[0].levels, high: 13.01 } },
  ]) {
    expect(boardEdition(review, [{ ...items[0], ...change }, items[1]])).toBeUndefined()
  }
  expect(boardEdition({ ...review, source: 'pending' }, items)).toBeUndefined()
  expect(boardEdition({ ...review, lists: { first: review.lists.latest! } }, items)).toBe('first')
})

test('retired dashboard keeps local checks in view without starting online requests', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  let home: Home
  let checked = false
  let requests = 0
  await page.route('**/api/home', async (r) => {
    home = (await (await r.fetch()).json()) as Home
    const cn = home.markets.cn
    cn.preopen!.status = 'closed'
    for (const b of Object.values(cn.plans)) {
      b.remaining = b.budget
      for (const item of b.items)
        Object.assign(item.sizing, { shares: 0, cost: 0, loss: 0, exposure: 0, limitLabel: '已过期' })
    }
    await r.fulfill({ json: home })
  })
  await page.route('**/api/opening_review?*', (r) => {
    const h = new URL(r.request().url()).searchParams.get('h') === '5' ? '5' : '63'
    const market = home.markets.cn
    const data = publication(market.plans[h].items, market.id, checked)
    if (h === '5') data.lists.latest!.items[0].price += 0.01
    return r.fulfill({ json: data })
  })
  await page.route('**/api/opening_quote', (r) => {
    requests++
    checked = true
    const market = home.markets.cn
    return r.fulfill({ json: publication(market.plans['63'].items, market.id, true) })
  })
  await page.route('**/api/opening_verify', (r) => {
    requests++
    return r.abort()
  })
  await page.goto('/')
  const board = page.locator('.plan-board')
  const notice = board.locator('.test-note')
  await expect(notice).toContainText('待核开盘价')
  await expect(board.locator('.checked-open').first()).toContainText('仅观察')
  expect(requests).toBe(0)
  await notice.click()
  const modal = page.getByRole('dialog', { name: '首日开盘核对' })
  await expect(modal.getByRole('button', { name: '盘前更新版' })).toHaveAttribute('aria-pressed', 'true')
  await modal.getByRole('button', { name: '联网查开盘价' }).click()
  await expect(notice).toContainText('报价冲突 1 只')
  await modal.getByRole('button', { name: '关闭开盘核对' }).click()
  await expect(board.locator('.checked-open').nth(1)).toContainText('报价冲突')
  await expect(board.locator('.checked-open').nth(1)).not.toContainText('区间内')
  await expect(board.locator('.open-summary')).toContainText('不代表成交')
  for (const width of [320, 390, 732, 1366, 1920]) {
    await page.setViewportSize({ width, height: 872 })
    await expect(board.locator('.checked-open').first()).toBeVisible()
    await expect(board.getByText('仅供复盘，不代表成交')).toBeVisible()
    await expect(board.locator('.open-summary')).toContainText('待核 1 只')
    expect(
      await page.evaluate(
        () =>
          document.documentElement.scrollWidth <= innerWidth + 1 &&
          Array.from(document.querySelectorAll('.checked-open,.plan-row')).every(
            (el) => el.scrollWidth <= el.clientWidth + 1,
          ),
      ),
    ).toBe(true)
  }
  await board.locator('.period button').first().click()
  await expect(notice).toContainText('与盘前留档不一致')
  await expect(board.locator('.checked-open')).toHaveCount(0)
  expect(requests).toBe(1)
  expect(errors).toEqual([])
})
