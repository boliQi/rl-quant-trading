import type { Horizon, Market, Num } from './types'

export interface Lead {
  kind?: string
  day: string
  source: string
  title: string
  url: string
}
export interface EvidenceCount {
  status: 'checked' | 'partial' | 'unchecked'
  count: number
  priority: boolean
}
export interface BriefFinancial {
  period: string
  age: number
  limit: number
  recent: boolean
  basis: 'published' | 'notice' | 'observed' | 'unknown'
  published: string | null
  noticeDay: string | null
  noticeUrl?: string
  observed: string | null
  kind: string | null
  source: string
  salesYoY: Num
  profitYoY: Num
}
export interface BriefPosition {
  ranks: [number, number]
  trials: { live: boolean; places: number[] } | null
}
export interface Note {
  checks?: { filing: EvidenceCount; news: EvidenceCount }
  financial?: BriefFinancial | null
  position?: BriefPosition | null
  name: string
  symbol: string
  sector: string
  price: number
  change: Num
  score: number
  rank: number
  entry: string
  opening: string
  midReview: string
  secondReview?: string | null
  expires: string
  condition: string
  exit: string
  levels: { low: number; high: number; invalid: number; review: number }
  spark: number[]
  closes?: [string, number][]
  comparison?: { total: number; method: string; places: Record<string, number> } | null
  reason: string[]
  blockers: string[]
  warnings: string[]
  leads: Lead[]
  events: Lead[]
}
export interface Checkpoint {
  day: string
  at: string
  steps: { h: Horizon; key: 'entry' | 'midReview' | 'secondReview' | 'expires' }[]
}
export interface BriefMarket {
  market: Market
  name: string
  currency: string
  asOf: string
  created: string
  stale: boolean
  provisional?: boolean
  checkpoints?: Checkpoint[]
  index: { name: string; price: number; r1: Num; series?: [string, number][] }
  breadth: { up: number; down: number; flat: number }
  rated: number
  risk: { state: string; reasons: string[] }
  groups: Record<Horizon, { notes: string[]; items: Note[] }>
}
export interface BriefReport {
  created: string
  markets: BriefMarket[]
}
export interface DeliveryState {
  state: 'idle' | 'active' | 'closed' | 'claimed' | 'expired'
  remaining: number
}
export interface DeliveryInfo extends DeliveryState {
  hosts: string[]
  report: BriefReport
}
export const windows: Horizon[] = ['5', '63']
export const tenor = (h: Horizon) => (h === '5' ? '短期 · 5 日' : '中长期 · 63 日')
export const px = (x: number, m: Market) => x.toFixed(m === 'hk' ? 3 : 2)
export const signed = (n: Num) => (n == null ? '—' : (n > 0 ? '+' : '') + n.toFixed(2) + '%')
export const tint = (n: Num) => (n == null || n === 0 ? '' : n > 0 ? 'hot' : 'cool')
export function timestamp(iso: string) {
  const date = new Date(iso)
  const part = (v: number) => String(v).padStart(2, '0')
  return (
    date.getFullYear() +
    '-' +
    part(date.getMonth() + 1) +
    '-' +
    part(date.getDate()) +
    ' ' +
    part(date.getHours()) +
    ':' +
    part(date.getMinutes())
  )
}
export function trace(values: number[]) {
  if (values.length < 2) return ''
  const lo = Math.min(...values),
    range = Math.max(...values) - lo
  return values
    .map((v, i) =>
      [
        ((i / (values.length - 1)) * 84).toFixed(1),
        range ? (29 - (27 * (v - lo)) / range).toFixed(1) : '15',
      ].join(','),
    )
    .join(' ')
}
export function gate(
  p: Pick<Note, 'opening' | 'entry' | 'blockers'>,
  now: number,
  market: Pick<BriefMarket, 'stale' | 'provisional'>,
) {
  if (market.stale || market.provisional) return '待更新'
  const at = Date.parse(p.opening)
  if (!Number.isFinite(at) || !/(Z|[+-]\d\d:\d\d)$/.test(p.opening) || p.opening.slice(0, 10) !== p.entry)
    return '时间待核'
  if (now >= at) return '开盘已过'
  return p.blockers.length ? '仅观察' : '模拟候选'
}
