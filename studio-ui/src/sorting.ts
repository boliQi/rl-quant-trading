import { names, num } from './format'
import type { Horizon } from './types'

export const titles: Record<string, string> = {
  ...names,
  tree: '独立树模型',
  equal: '四法等权',
  defensive: '低波动',
  pullback: '短期回落',
  primary: '量价前五',
  filtered: '候选内量价',
  composite: '候选内综合',
  planned: '工作台名单',
}
export const descriptions: Record<string, string> = {
  primary: '直接取当时选用的量价方法前五名。此步尚未核查财务、公告与组合约束。',
  filtered: '在综合初选、已查公告且无入围拦截的候选中，按量价排名选取。行业和发行人均不重复。',
  composite: '同一批候选按综合分选取，仍限制每个行业、发行人最多一只。对照上一步看排序变化。',
  planned: '当次发布的工作台计划，含零股观察名额。跨周期、持仓与资金约束会影响名单。这里仅按各名额等额核对。',
  rule: '以趋势、参与度及下行风险等量价特征加权。',
  momentum: '直接按最近 20 个交易日的涨幅排序。',
  blend: '由 65% 规则百分位和 35% 树模型百分位组成。对照试验固定以它为参照。',
  rolling: '只用信号收盘之前已经到期的结果，按近期样本较高的权重更新回归。',
  tree: '树模型的独立预测排名。它也会参与模型融合和四法等权。',
  equal: '把量价规则、20 日动量、独立树模型、滚动回归的百分位等权平均。',
  defensive: '规则占 40%，低波动占 30%，较小的下行波动与单日跳幅各占 15%。',
  pullback: '仅在 5 日窗口，偏好近 5 日与当日回落、成交额较高且波动较低的标的。',
}

export interface Comparison {
  total: number
  method: string
  places: Record<string, number>
}
export const primary = ['rule', 'momentum', 'tree', 'rolling']
export const challengers = ['equal', 'defensive', 'pullback']
export const scopeNames = { full: '历史成分', recent: '2023 年以来', wide: '当前股票池' }
export const caseNames = { ten: '前 10 名', five: '前 5 名', window: '前 10 名 · 开盘限区间' }
export type Scope = keyof typeof scopeNames
export type Scenario = keyof typeof caseNames
export type FilingScore = {
  net: number
  stress: number
  difference: number
  wins: number
  indexWins: number
  worst: number
}
export type FilingPeriod = {
  seen: number
  included: number
  minimum: number
  sufficient: boolean
  coverage: number | null
  includedCoverage: number | null
  first?: string
  last?: string
  end?: string
  count: number
  hold: number
  least: number
  most: number
  methods: Record<string, FilingScore>
}
type Era = {
  start: string
  end: string
  blend: number
  growth: number
  hold: number
  wins: number
  indexWins: number
  difference: number
  referenceDrawdown: number
  drawdown: number
}
type FilingScope = {
  asOf: string
  symbols: number
  records: number
  periods: Record<Horizon, FilingPeriod>
  eras?: Record<string, Record<Scenario, Era>>
}
export type FilingResults = {
  asOf: string
  stale: boolean
  source: string
  through: string
  note: string
  cost: number
  extra: number
  required: number
  weights: Record<Horizon, { quality: number; growth: number }>
  scopes: Partial<Record<Scope, FilingScope>>
}
export type Metric = {
  annual: number
  stress: number
  hard: number
  difference: number
  drawdown: number
  worst: number
  fill: number
  locked: number
  indexWins: number
  hardWins: number
  referenceWins: number
  positive: number
  series: number[]
  floor: number[]
}
export type Entry = {
  offsets: { start: string; end: string; cycles: number; cashOnly: number; hold: number }[]
  hold: number
  interval: number
  slots: number
  methods: Record<string, Metric>
}
type Leg = {
  annual: number
  stressAnnual: number
  hardAnnual: number
  turnover: number
  worst: number
  locked: number
  wins: number
}
export type IntervalTest = {
  count: number
  first: string
  end: string
  hold: number
  methods: Record<
    string,
    {
      annual: number
      stress: number
      hard: number
      worst: number
      difference: number
      wins: number
      indexWins: number
      hardWins: number
      least: number
      most: number
      effects?: {
        total: number
        fees: number
        marketGaps: number
        other: number
        grossWins: number
      }
    }
  >
}
export type ExitStudy = {
  n: number
  minCycles: number
  before: number
  after: number
  baseDrawdown: number
  drawdown: number
  baseHard: number
  hard: number
  edge: number
  better: number
  beats: number
  hold: number
  events: Record<
    | 'entries'
    | 'broken'
    | 'blocked'
    | 'sold'
    | 'below'
    | 'paired'
    | 'recovered'
    | 'avoided'
    | 'saved'
    | 'missed',
    number
  >
}
export type Tape = {
  entryReview?: Record<Horizon, import('./opening').EntryStudy>
  exitReview?: Record<Horizon, ExitStudy>
  holding?: Record<Horizon, Record<'five' | 'ten', IntervalTest>>
  holdingNote?: string
  asOf: string
  symbols: number
  tests: Record<Horizon, Record<Scenario, Entry>>
  turnover: {
    direct: Leg
    keep: Leg
    hold: number
    paired: number
    start: string
    end: string
    count: number
  }
}
export type Results = {
  created: string
  stale: boolean
  version: number
  asOf: string
  index: string
  cost: number
  extra: number
  note: string
  scopes: Partial<Record<Scope, Tape>>
  checks: Record<Horizon, Record<string, string[]>>
}

export function rankText(place: number, total: number) {
  const top = (100 * place) / total
  return top < 0.1
    ? '前 0.1% 内'
    : top <= 50
      ? '前 ' + num(Math.ceil(top * 10) / 10, 1) + '%'
      : '后 ' + num(Math.ceil((1000 * (total + 1 - place)) / total) / 10, 1) + '%'
}

export function difference(x: number) {
  return num(x * 100, 2, true) + ' 个百分点'
}

type RankingDay = { day: string; entry: string; expires: string; independent: boolean }
type ReturnCheck = { net: number; stress: number; filled: number }
export type Log = {
  through: string
  periods: (RankingDay & { status: 'active' | 'waiting' | 'missing' | 'overlap' | 'complete' })[]
  selected: RankingDay & {
    cost: number
    extra: number
    revision: string
    created: string
    method: string
    universe: number
    slots?: number
    reviewed?: number
    originalExpiry?: string
    holdingDays?: number
    top: Record<string, string[]>
    pool: Record<string, { name: string; price: number; available: boolean }>
  }
  detail: { index: number; methods: Record<string, ReturnCheck> } | null
  count: number
  missing: number
  summary: { index: number; methods: Record<string, ReturnCheck & { wins: number }> } | null
}
