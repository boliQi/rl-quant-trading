import type { Horizon, Market, Num } from './types'
import { num } from './format'

export const windows = { full: '历史全期', '2016': '2016 年起', recent: '2023 年起', wide: '当前池' } as const
export const cuts = ['full', '2016', 'recent', 'wide'] as const
export const controls = ['rolling', 'duplicate', 'blend'] as const
export const methods = ['split', ...controls] as const
export const descriptions = {
  split: '拆分时段',
  rolling: '原滚动',
  duplicate: '重复总涨跌',
  blend: '量价融合',
  index: '价格指数',
  fund: '复权基金',
}
export const cases = { five: '前五等额', ten: '前十等额', ceiling: '前五限上沿' }
export const times = {
  gap: '开盘前跳空',
  session: '首日日内',
  remaining: '首收至到期',
  holding: '完整持有期',
}
export const accounts = { base: '原账本', lag5: '并购延后 5 日' }
export type Scope = keyof typeof windows
export type Method = (typeof methods)[number]
export type Control = (typeof controls)[number]
export type Case = keyof typeof cases
export type Ledger = keyof typeof accounts
export type Metric = 'ic' | 'spread'
export type Peer = Exclude<keyof typeof descriptions, 'split'>
export type Leg = keyof typeof times
export type Summary = { n: number; mean: Num; interval: [number, number] | null }
type Segment = Record<Metric, Summary>
type Observation = Segment & Record<`${Metric}Vs${Capitalize<Control>}`, Summary>
type Pool = {
  sessions: number
  seen: number
  eligible: number
  methods: Record<Control, Record<Leg, Segment>> & { split: Record<Leg, Observation> }
}
type Change = { med: number; wins: number; losses: number; n: number }
export type CaseStats = {
  methods: Record<
    Method,
    {
      regular: number
      stress: number
      zero: number
      drawdown: number
      entered: number
      held: number
      credited: number
    }
  >
  changes: Record<
    'regular' | 'stress' | 'zero',
    Record<Exclude<Peer, 'fund'>, Change> & { fund?: Change | null }
  >
  checks: { stress: boolean; zero: boolean; risk: boolean }
}
export type Offset = {
  start: string
  entry: string
  end: string
  cycles: number
  signals: number
  index: number
  fund: Num
  arms: Record<Ledger, Record<Case, Record<Method, [number, number, number, number, number, number, number]>>>
}
export type Group = {
  start: string
  end: string
  pool: Pool
  offsets: Offset[]
  checks: { gain: boolean; bounds: boolean | null; base: boolean; lag5?: boolean }
  arms: Record<Ledger, Record<Case, CaseStats>>
}
export type SessionReport = {
  market: Market
  version: number
  asOf: string
  created: string
  index: string
  fund: string
  cost: number
  extra: number
  stale: boolean
  note: string
  passed: Record<Horizon, boolean>
  scopes: Partial<Record<Scope, { asOf: string; retained: boolean; tests: Record<Horizon, Group> }>>
}

export function diff(v: Observation, metric: Metric, c: Control) {
  const tag = { rolling: 'Rolling', duplicate: 'Duplicate', blend: 'Blend' } as const
  return v[`${metric}Vs${tag[c]}`]
}
export function reading(v: Num | undefined, metric: Metric) {
  return v == null ? '—' : metric === 'ic' ? num(v, 4, true) : num(v * 1e4, 1, true)
}
export function bounds(v: Summary | undefined, metric: Metric) {
  return v?.interval ? v.interval.map((x) => reading(x, metric)).join(' 至 ') : '有效日期不足'
}
export function pp(x: Num | undefined) {
  return x == null ? '—' : num(x * 100, 2, true) + ' pp'
}
