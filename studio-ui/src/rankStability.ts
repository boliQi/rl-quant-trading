import type { Horizon, Market } from './types'

export type RankAxis = 'blend' | 'overall'
export type RankRow = {
  symbol: string
  name: string
  sector: string
  blend: number[]
  pooled: number
  scores: number[]
  overall: number[]
}
export interface RankPeriod {
  method: string
  priceWeight: number
  universe: number
  training: { rows: number; sessions: number; lastLabel: string; split: string }
  seeds: number[]
  rows: RankRow[]
}
export interface RankTrial {
  market: Market
  asOf: string
  snapshot: number
  created: string
  periods: Record<Horizon, RankPeriod>
}
export const axes = { overall: '综合名次', blend: '融合名次' }

export function rankTrial(period: RankPeriod, axis: RankAxis, threshold: number) {
  const n = Math.min(period.rows.length, threshold)
  const rows = period.rows
    .map((row) => {
      const values = row[axis]
      const best = Math.min(...values)
      const last = Math.max(...values)
      const times = values.filter((v) => v <= n).length
      return { ...row, values, times, best, last, span: last - best }
    })
    .sort((a, b) => a.values[0] - b.values[0])
  const union = rows.filter((x) => x.times > 0)
  const every = union.filter((x) => x.times === period.seeds.length)
  const changed = rows.filter((r) => r.span > 0).length
  const spans = rows.map((r) => r.span).sort((a, b) => a - b)
  const mid = Math.floor(rows.length / 2)
  const median = rows.length % 2 ? spans[mid] : (spans[mid - 1] + spans[mid]) / 2
  return { n, rows, every, union, changed, median }
}
