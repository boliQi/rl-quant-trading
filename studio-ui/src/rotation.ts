import type { Num, Stock } from './types'

export interface ReturnMatrix {
  dates: string[]
  benchmark: number[]
  span: number
  minimum: number
  changes: Record<string, Num[]>
}
export interface PeriodCell {
  count: number
  median: Num
  relative: Num
  breadth: Num
  up: number
}
export interface SectorChange {
  sector: string
  stocks: Stock[]
  periods: PeriodCell[]
}
export type Measure = 'median' | 'relative' | 'breadth'
export const measures: Record<Measure, string> = {
  median: '涨跌幅',
  relative: '相对指数',
  breadth: '上涨占比',
}

export function sectors(data: ReturnMatrix, stocks: Stock[], rated: boolean): SectorChange[] {
  const grouped = new Map<string, Stock[]>()
  for (const row of stocks) {
    if (
      !row.sector ||
      row.sector === '未分类' ||
      (rated && row.short == null) ||
      !Object.hasOwn(data.changes, row.symbol)
    )
      continue
    if (!grouped.has(row.sector)) grouped.set(row.sector, [])
    grouped.get(row.sector)!.push(row)
  }
  return Array.from(grouped, ([sector, items]) => ({
    sector,
    stocks: items,
    periods: data.benchmark.map((base, index) => {
      const valid = items
        .map((z) => data.changes[z.symbol][index])
        .filter((x): x is number => x != null && Number.isFinite(x))
        .sort((a, b) => a - b)
      const count = valid.length
      const mid = Math.floor(count / 2)
      const median = !count ? null : count % 2 ? valid[mid] : (valid[mid] + valid[mid - 1]) / 2
      const up = valid.filter((n) => n > 0).length
      return {
        count,
        median,
        relative: median === null ? null : median - base,
        breadth: count ? up / count : null,
        up,
      }
    }),
  }))
}
