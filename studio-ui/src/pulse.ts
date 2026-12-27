import type { Stock } from './types'

export const periods = { change: '当日', r5: '5 日', r20: '20 日', r63: '63 日' } as const
export type WindowKey = keyof typeof periods

export function universe(items: Stock[], day: string) {
  return items.filter(
    (x) => x.date === day && (x.amount ?? 0) > 0 && x.change != null && Number.isFinite(x.change),
  )
}

export function returns(x: Stock, period: WindowKey) {
  const v = x[period]
  if (v == null || !Number.isFinite(v)) return null
  return period === 'change' ? v / 100 : v
}

export function middle(items: number[]) {
  const list = items.slice().sort((a, b) => a - b)
  if (!list.length) return null
  const i = Math.floor(list.length / 2)
  return list.length % 2 ? list[i] : (list[i] + list[i - 1]) / 2
}

export function binOf(change: number) {
  if (!change) return 6
  const v = Math.abs(change)
  const rank = v >= 9 ? 6 : v >= 7 ? 5 : v >= 5 ? 4 : v >= 3 ? 3 : v >= 1 ? 2 : 1
  return 6 + Math.sign(change) * rank
}
const captions = [
  '跌≥9',
  '跌7–9',
  '跌5–7',
  '跌3–5',
  '跌1–3',
  '跌<1',
  '平盘',
  '涨<1',
  '涨1–3',
  '涨3–5',
  '涨5–7',
  '涨7–9',
  '涨≥9',
]
function band(i: number) {
  if (i === 6) return '平盘'
  const a = Math.abs(i - 6)
  const lo = [0, 0, 1, 3, 5, 7, 9][a],
    hi = [0, 1, 3, 5, 7, 9][a]
  return (
    (i > 6 ? '涨幅' : '跌幅') +
    (a === 6 ? '至少 9%' : (a === 1 ? '大于 0' : lo + '% 以上') + '、低于 ' + hi + '%')
  )
}
export function distribution(stocks: Stock[]) {
  const bins = captions.map((label, i) => ({ label, id: i, caption: band(i), count: 0 }))
  for (const stock of stocks) if (stock.change != null) bins[binOf(stock.change)].count++
  return bins
}
export function groups(stocks: Stock[], period: WindowKey) {
  const map = new Map<string, Stock[]>()
  for (const stock of stocks) {
    if (!stock.sector || stock.sector === '未分类') continue
    if (!map.has(stock.sector)) map.set(stock.sector, [])
    map.get(stock.sector)!.push(stock)
  }
  return Array.from(map, ([name, list]) => {
    const moves = list.map((x) => returns(x, period)).filter((v): v is number => v != null)
    return {
      name,
      count: list.length,
      n: moves.length,
      median: middle(moves),
      weight: list.reduce((s, v) => s + (v.amount ?? 0), 0),
    }
  }).sort((a, b) => b.weight - a.weight || a.name.localeCompare(b.name))
}
type Sector = ReturnType<typeof groups>[number]
type Rect = { x: number; y: number; w: number; h: number }
/** Split the longer axis by actual turnover. Text adapts to the measured rectangle. */
export function tiles(sorted: Sector[], w: number, h: number) {
  const output: (Rect & Sector)[] = []
  function split(list: Sector[], r: Rect) {
    if (!list.length) return
    if (list.length === 1) {
      output.push({ ...list[0], ...r })
      return
    }
    const total = list.reduce((s, v) => s + v.weight, 0)
    if (total <= 0) return
    let i = 1,
      sum = list[0].weight
    while (i < list.length - 1 && Math.abs(sum + list[i].weight - total / 2) < Math.abs(sum - total / 2)) {
      sum += list[i].weight
      i++
    }
    const vertical = r.w >= r.h
    const amount = ((vertical ? r.w : r.h) * sum) / total
    split(list.slice(0, i), vertical ? { ...r, w: amount } : { ...r, h: amount })
    split(
      list.slice(i),
      vertical ? { ...r, x: r.x + amount, w: r.w - amount } : { ...r, y: r.y + amount, h: r.h - amount },
    )
  }
  if (w > 0 && h > 0) split(sorted, { x: 0, y: 0, w, h })
  return output
}
