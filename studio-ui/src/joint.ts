import type { Market } from './types'

export const methods = {
  rule: '固定规则',
  blend: '树模型融合',
  budget: '融合＋波动控制',
  window: '波动控制＋开盘区间',
  control: '有财报时的规则对照',
  reports: '加入财报质量与增长',
}
export type Method = keyof typeof methods
export type Trace = [string, number, number, number, number, number]
export interface Result {
  phases: number
  annual: number
  low: number
  high: number
  pressure: number
  positive: number
  beat: number
  stressBeat: number
  draw: number
  worst: number
  endWeight: number
  firstNet: number
  firstDraw: number
  firstHard: number
  unreleased?: number
}
export interface OrderTotals {
  attempts: number
  fills: number
  blocked: number
  conflicts: number
  other: number
  full: number
  unfunded: number
  received: number
}
type Totals = Record<'mixedShort' | 'mixedLong' | 'onlyShort' | 'onlyLong', OrderTotals>
interface SettlementArm {
  matched: number
  execution: Totals
  splits: Record<string, Result>
}
interface Orders {
  fills: number
  conflicts: number
  full: number
  blocked: number
  delayed: number
  skips: number
  stale: number
  locked: number
}
export interface Arm {
  start: string
  end: string
  sessions: number
  hold: number
  indexDraw: number
  splits: Record<string, Result>
  short: Orders
  long: Orders
  chart: Trace[]
  years: Trace[]
  execution?: Totals
  settlements?: Record<string, SettlementArm>
  coverage?: { from: string; median: number; low: number; unknown: number }
}
export interface ExecutionSummary {
  annual: number
  pressure: number
  draw: number
  worst: number
  traded: number
  fees: number
  beat: number
  stressBeat: number
  blocked: number
  delayed: number
  unreleased: number
}
export type ExecutionMode = 'full' | 'net'
export interface Unreleased {
  security: string
  last: string | null
  full: { phases: number; weight: number }
  net: { phases: number; weight: number }
}
export interface CashDeal {
  security: string
  company: string
  last: string
  completed: string
  amount: number
  raw: number | null
  available: string | null
  link: string
  extra: string | null
  status: 'matched' | 'pending' | 'unmatched' | 'conflict'
}
export interface SettlementStudy {
  full: ExecutionSummary
  net: ExecutionSummary
  phases: number[][]
  credits: Record<string, Record<ExecutionMode, number>>
  deals: CashDeal[]
  residual: Unreleased[]
}
export interface ExecutionCheck {
  residual?: Unreleased[]
  settlements?: Record<string, SettlementStudy>
  start: string
  end: string
  full: ExecutionSummary
  net: ExecutionSummary
  baseline: number
  delta: number
  stressDelta: number
  shared: number | null
  better: number
  saved: number
  phases: number[][]
}
export interface JointReport {
  expanded?: JointReport
  market: Market
  name: string
  asOf: string
  created: string
  cost: number
  stress: number
  slots: number
  budget: number
  required: number
  financial?: string
  styles: Partial<Record<Method, Arm>>
  orders?: Partial<Record<'budget' | 'blend', Record<string, ExecutionCheck>>>
}

// Split only once at inception. Combining *returns* each year would
// incorrectly reset the allocation at every year-end.
export function nav(point: Trace, short: number) {
  if (short === 0) return point[4]
  if (short === 100) return point[3]
  return (point[1] * short + point[2] * (100 - short)) / 100
}
export function annualReturns(arm: Arm, short: number) {
  const rows = arm.years.map((line, i) => {
    const prev = i ? arm.years[i - 1] : arm.chart[0]
    const portfolio = nav(line, short)
    const gain = portfolio / nav(prev, short) - 1
    const index = line[5] / prev[5] - 1
    return {
      first: prev[0],
      date: line[0],
      gain,
      index,
      brief: line[3] / prev[3] - 1,
      core: line[4] / prev[4] - 1,
      excess: gain - index,
      nav: portfolio,
      drift: short === 100 || !portfolio ? short / 100 : (line[1] * short) / 100 / portfolio,
    }
  })
  return rows.filter((row) => row.first < row.date).reverse()
}
