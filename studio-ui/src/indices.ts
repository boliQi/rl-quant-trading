import type { Market, Bar, Num } from './types'

export const spans = [5, 20, 63, 126, 252] as const
export type Span = (typeof spans)[number]
export type IndexField = 'r1' | 'r5' | 'r20' | 'r63' | 'r126' | 'r252' | 'ytd'
export type IndexRecord = Record<IndexField, Num> & {
  code: string
  name: string
  primary: boolean
  source: string
  date: string
  start: string
  count: number
  point: number
  open: number
  high: number
  low: number
  prev: number
  series: [string, number][]
}
export interface IndexData {
  market: Market
  id: number
  asOf: string
  items: IndexRecord[]
  missing: string[]
  chart?: Bar[]
}

export function rebase(
  indices: IndexRecord[],
  benchmark: IndexRecord | undefined,
  period: Span,
  asOf: string,
) {
  const gaps: string[] = []
  if (!benchmark || benchmark.date !== asOf || benchmark.series.length <= period)
    return { dates: [] as string[], series: [], gaps }
  const dates = benchmark.series.slice(-period - 1).map(([day]) => day)
  const series = indices.flatMap((item) => {
    const prices = new Map(item.series)
    const start = prices.get(dates[0]),
      last = prices.get(dates.at(-1)!)
    if (!start || !last) {
      gaps.push(item.name)
      return []
    }
    let max = start,
      dd = 0,
      count = 0
    const values = dates.map((day) => {
      const close = prices.get(day)
      if (!close) return null
      count++
      max = Math.max(max, close)
      dd = Math.min(dd, close / max - 1)
      return close / start - 1
    })
    return [
      {
        item,
        net: last / start - 1,
        drawdown: count === dates.length ? dd : null,
        values,
        missing: dates.length - count,
      },
    ]
  })
  return { dates, series, gaps }
}
