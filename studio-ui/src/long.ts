import type { Horizon, Market, Num } from './types'

interface MemberCoverage {
  min: number
  median: number
  low: number
  days: number
  from?: string
  to?: string
  unverifiedDays?: number
}

export const universeNames = {
  members: '历史成分',
  usplus: '标普增强档案',
  csi500: '中证 500',
  csi1000: '中证 1000',
  hkprior: '早期名单',
  hkearly: '早期名单＋旧股',
  broad: '现有成交股回看',
  exits: '另加退市股',
  vintage: '美股旧档案',
}
export type Universe = keyof typeof universeNames
export const armNames = {
  rule: '固定规则',
  momentum: '20 日动量',
  blend: '树模型融合',
  rolling: '滚动回归',
  guard: '规则＋仓位控制',
  budget: '融合＋波动控制',
  index: '指数同期进出',
  hold: '指数持续持有',
}
export type Arm = keyof typeof armNames
export interface PeriodMetric {
  net: number
  annual: Num
  drawdown: number
  peak: string | null
  trough: string | null
  recovery: string | null
  underwater: number
  positive: number
  worst: number
  worstDay: string
  nav: number[]
}
export interface PeriodStats {
  start: string
  end: string
  dates: string[]
  days: number
  stats: Partial<Record<Arm, PeriodMetric>>
}
export const pairedSamples: Record<Market, [Universe, Universe]> = {
  cn: ['broad', 'exits'],
  hk: ['hkprior', 'hkearly'],
  us: ['members', 'usplus'],
}
export interface PairedSamples {
  names: [Universe, Universe]
  dates: string[]
  stats: [PeriodMetric, PeriodMetric, PeriodMetric]
}
export interface Distribution {
  n: number
  mean: number
  median: number
  win: number
  low: number
  high: number
}
interface LongMetrics {
  rolling?: {
    sessions: number
    count: number
    win: number
    beat: number
    median: number
    low: number
    high: number
    start: string
    end: string
    baseline: number
  }[]
  net: number
  annual: Num
  drawdown: number
  win: number
  worst: number
  best: number
  beat: Num
  stress: Num
  stressAnnual: Num
  cashAnnual?: Num
  hardAnnual?: Num
  entries?: number
  missed?: number
  delayed?: number
  stale?: number
  unresolved?: number
  lockedWeight?: number
  offsets: {
    net: Distribution
    annual: Distribution | null
    hardAnnual: Distribution | null
    excess: Distribution | null
    beat: number
    beatHold?: number
    drawdown: number
    stressPositive: Num
  }
}
export interface PairedTest {
  seen: number
  samples: number
  records: number
  source: string
  age: number
  required: number
  quality: number
  growth: number
  minimum: number
  coverage: Num
  includedCoverage: Num
  first?: string
  last?: string
  start?: string
  end?: string
  baseline?: Distribution
  adjusted?: Distribution
  change?: Distribution
  stressChange?: Distribution
  phases: {
    offset: number
    start: string
    end: string
    cycles: number
    active: number
    rule: number
    reports: number
    change: number
    ruleStress: number
    reportsStress: number
    ruleDrawdown: number
    reportsDrawdown: number
  }[]
}
export interface LongTest {
  entry?: EntryStudy | null
  finance?: PairedTest
  risk?: { target: number; lookback: number; minimum: number; typical: Num; missing: number }
  start: string
  end: string
  days: number
  stats: Record<Arm, LongMetrics>
  cycles: number
  cashOnly: number
  years: ({ year: number; days: number; from: string; through: string } & Record<
    Arm,
    { net: number; drawdown: number }
  >)[]
  trades: ({
    signal: string
    entry: string
    end: string
    eligible: number
    guardWeight?: number
    budgetWeight?: number
  } & Record<Arm, number>)[]
  curve: ({ day: string } & Record<Arm, number>)[]
  horizon: number
  positions: number
  cost: number
  extraCost: number
  samples: number
  total: number
  phases: number
  fit: { split: string; lastLabel: string; rows: number }[]
  min: number
  max: number
  median: number
  coverage?: MemberCoverage
}
export interface Cohort {
  meta: {
    name: string
    mode: Universe
    active: number
    desired: number
    symbols: number
    former: number
    wiki: number
    ambiguous: number
    missingFormer?: number
    independent?: {
      'sp500-data'?: number
      FINSABER?: number
      WIKI?: number
      observations: number
      expected: number
      added: number
      bars: number
    }
    legacy?: { until: string; years: number; missing: number; extra: number; rows: number; source: string }
    constraints?: { dates: number; st: number } | null
    exits?: {
      directory: number
      added: number
      rejected: number
      overlap: number
      bars: number
      through: string
      source: string
      st: number
    }
  }
  study: Record<Horizon, LongTest>
}
export interface LongReport {
  dailyPaths?: string[]
  closes?: ClosingStudy
  revision: number
  market: Market
  asOf: string
  created: string
  index: {
    name: string
    source: string
    start: string
    end: string
    n: number
    windows: Record<Horizon, Distribution | null>
    policy?: Partial<Record<Horizon, PolicyComparison>> | null
    years: {
      year: number
      start: string
      end: string
      n: number
      net: Num
      drawdown: number
      windows: Record<Horizon, Distribution | null>
    }[]
  }
  cohorts: Partial<Record<Universe, Cohort>>
}

export const closingArms = {
  equal: '全体等权',
  momentum: '63 日动量',
  quiet: '63 日低波动',
  reversal: '5 日反转',
}
export type CloseArm = keyof typeof closingArms
export interface CloseStats {
  n: number
  mean: number
  median: number
  win: number
  beat: Num
  high: number
  low: number
  worst: string
  entry: string
  end: string
  stress: number
  missing: number
  locked: number
  attempts: number
}
export interface ClosingStudy {
  source: string
  created: string
  from: string
  through: string
  sessions: number
  symbols: number
  expected: number
  available: number
  cost: number
  extraCost: number
  positions: number
  window: number
  minimum: number
  minCount: number
  typical: number
  study: Record<
    Horizon,
    {
      first: string
      lastSignal: string
      last: string
      n: number
      methods: Record<CloseArm, CloseStats>
      years: { year: number; methods: Record<CloseArm, CloseStats> }[]
    }
  >
}

export const policyNames = {
  hold: '持续持有',
  trend: '均线控制',
  risk: '波动控制',
  both: '两者取低',
}
export type Policy = keyof typeof policyNames
interface ExposureStats {
  annual: number
  stressAnnual?: number
  drawdown: number
  target?: number
  turnover?: number
}
export interface PolicyComparison {
  cost: number
  extra: number
  target: number
  warmup: number
  lookback: number
  scores: Record<Policy, ExposureStats & { worst: number; beat?: number; reduced?: number }>
  phases: {
    offset: number
    signal: string
    first: string
    end: string
    cycles: number
    stats: Record<Policy, ExposureStats & { net: number }>
  }[]
  years: ({ year: number; days: number; from: string; through: string } & Record<
    Policy,
    { net: number; drawdown: number }
  >)[]
}

export type PriceMethod = 'rule' | 'momentum' | 'blend' | 'rolling'
export interface EntryStats {
  base: number
  annual: number
  baseHard: number
  hard: number
  change: number
  fill: number
}
export interface EntryStudy {
  low: number
  high: number
  arms: Partial<
    Record<
      PriceMethod,
      EntryStats & {
        groups: number
        positive: number
        improved: number
        reduced: number
        worst: number
        phases: (EntryStats & {
          offset: number
          start: string
          end: string
          slots: number
          entries: number
          drawdown: number
          baseDrawdown: number
          unresolved: number
        })[]
      }
    >
  >
}
export interface MethodCheck {
  expanded?: MethodCheck
  coverage?: MemberCoverage | null
  asOf: string
  method: PriceMethod
  benchmark: string
  start: string
  end: string
  samples: number
  phases: number
  annual: number
  pressure: Num
  drawdown: number
  beat: number
  hold: number
  range?: { hard: number; fill: number; positive: number; groups: number; worst: number } | null
}
