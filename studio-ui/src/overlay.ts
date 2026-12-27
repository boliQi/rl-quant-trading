import type { Market, Num } from './types'

export type Strip = { symbol: string; name: string; source?: string | null; points: [string, number][] }
export interface OverlayReport {
  id: number
  market: Market
  asOf: string
  benchmark: Strip
  stocks: Strip[]
}
export type Mode = '涨跌幅' | '相对大盘' | '回撤'
export const periods = ['5日', '20日', '63日', '半年', '1年', '3年', '年初', '全部', '自定'] as const
export type Period = (typeof periods)[number]
export const lengths: Partial<Record<Period, number>> = {
  '5日': 5,
  '20日': 20,
  '63日': 63,
  半年: 126,
  '1年': 250,
  '3年': 750,
}

function tape(strip: Strip) {
  const values = new Map<string, number>()
  for (const [day, close] of strip.points) {
    if (values.has(day)) throw new Error('同一天有多条行情')
    if (Number.isFinite(close) && close > 0) values.set(day, close)
  }
  return values
}

export function frame(report: OverlayReport) {
  const strips = [report.stocks[0], report.benchmark, ...report.stocks.slice(1)]
  const prices = strips.map(tape)
  const dates = [...new Set(prices.flatMap((row) => [...row.keys()]))].sort()
  const common = dates.map((day) => prices.every((p) => p.has(day)))
  return { strips, prices, dates, common }
}

// The first close is the base, so five price changes require six sessions.
// An absence in the middle stays a gap. Neither end is silently filled.
export function align(base: ReturnType<typeof frame>, period: Period, from = '', to = '') {
  const { dates, prices, strips, common } = base
  let left = 0,
    right = dates.length - 1
  const count = lengths[period]
  if (count) left = Math.max(0, right - count)
  else if (period === '年初' && right >= 0) {
    const year = dates[right].slice(0, 4)
    while (left < right && dates[left + 1].slice(0, 4) < year) left++
  } else if (period === '自定') {
    while (left <= right && dates[left] < from) left++
    while (left <= right && to && dates[right] > to) right--
  }
  let start = left,
    end = right
  while (start <= right && !common[start]) start++
  while (end >= start && !common[end]) end--
  if (end <= start) return null
  const days = dates.slice(start, end + 1)
  const matched = common.slice(start, end + 1).filter(Boolean).length
  const series = strips.map((strip, i) => {
    const raw = prices[i],
      initial = raw.get(days[0])!
    let peak = initial,
      worst = 0,
      missing = 0
    const changes: Num[] = [],
      losses: Num[] = []
    for (const day of days) {
      const p = raw.get(day)
      if (p == null) {
        missing++
        changes.push(null)
        losses.push(null)
        continue
      }
      peak = Math.max(peak, p)
      const loss = p / peak - 1
      changes.push(p / initial - 1)
      losses.push(loss)
      worst = Math.min(worst, loss)
    }
    return { strip, changes, losses, worst, missing }
  })
  const lines = series.map((item) => {
    const spreads = item.changes.map((v, i) => {
      const b = series[1].changes[i]
      return v == null || b == null ? null : v - b
    })
    return { ...item, spreads }
  })
  const partial =
    (!!count && right - left < count) ||
    (period === '年初' && dates[left].slice(0, 4) === dates[right].slice(0, 4))
  return {
    days,
    lines,
    matched,
    partial,
    first: dates[left],
    last: dates[right],
    clipped: start !== left || end !== right,
  }
}

export function values(line: NonNullable<ReturnType<typeof align>>['lines'][number], mode: Mode) {
  return mode === '相对大盘' ? line.spreads : mode === '回撤' ? line.losses : line.changes
}
