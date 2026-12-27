import type { Market, Num } from './types'
import { num, pct } from './format'

export interface ReportRow {
  symbol: string
  name: string
  day: string
  lookup: boolean
  buy?: Num
  sell?: Num
  net?: Num
  reason?: string
  shares?: Num
  delta?: Num
  ratio?: Num
  period?: string
  side?: 'P' | 'S'
  url?: string
}
export interface ReportBook {
  id: number
  market: Market
  day: string
  through: string
  source: string
  fetched: string
  url: string
  dates: string[]
  items: ReportRow[]
}
export type Metric = 'net' | 'buy' | 'sell' | 'shares' | 'delta' | 'ratio'
export interface ReactionStats {
  year?: number
  count: number
  days: number
  first?: string
  last?: string
  median?: number
  excess?: number
  positive?: number
  beat?: number
  low?: number
  high?: number
}
export type Direction = 'plus' | 'minus' | 'mixed'
export interface EventContrast {
  days: number
  gap?: number
  win?: number
}
export interface EventArm {
  summary: ReactionStats
  years: ReactionStats[]
  counts: Record<'pending' | 'before' | 'missing' | 'missingEnd' | 'jump' | 'ok', number>
}
export interface EventStudy {
  market: Market
  benchmark: string
  source: string
  asOf: string
  from: string
  to: string
  records: number
  symbols: number
  matched: number
  retired: number
  unmatched: number
  unclassified: number
  minimum: number
  delay: number
  windows: Record<'5' | '63', Record<Direction, EventArm>>
  paired: Record<'5' | '63', { summary: EventContrast; years: Record<string, EventContrast> }>
}
type Column = {
  key: Metric
  title: string
  unit: string
  signed?: boolean
  factor?: number
  percent?: boolean
}
export const columns: Record<Market, Column[]> = {
  cn: [
    { key: 'net', title: '榜单净额', factor: 1e4, unit: '万元', signed: true },
    { key: 'buy', title: '榜单买入', factor: 1e4, unit: '万元' },
    { key: 'sell', title: '榜单卖出', factor: 1e4, unit: '万元' },
  ],
  hk: [
    { key: 'delta', title: '持股增减', unit: '股', signed: true },
    { key: 'shares', title: '持股数量', unit: '股' },
    { key: 'ratio', title: '持股比例', unit: '%', percent: true },
  ],
  us: [{ key: 'shares', title: '申报股数', unit: '股' }],
}
export const headings = { cn: '龙虎榜', hk: '港股通持股', us: '内部人买卖申报' }
export const footnotes = {
  cn: '按披露区间逐条列出，单日与多日榜可能重叠。净额仅统计上榜席位，买入或卖出一侧缺失时不列净额。上榜原因请以交易所原公告为准。',
  hk: '合并持仓在两条渠道重复发布时只计一次，存在冲突时暂不列出。增减按来源披露的股数，结算时差、公司行动也会影响变化，不能据此推算当天资金净流入。',
  us: '按申报日查看 Form 4 原件中的非衍生普通股买入 P、卖出 S，含私下交易。每行按文件、交易日及方向归并，共同持股可能重复申报。未计修订文件、赠与及期权。',
}
export function display(r: ReportRow, c: Column) {
  const v = r[c.key]
  if (v == null) return '—'
  if (c.percent) return pct(v, 2, false, false)
  return num(v / (c.factor || 1), c.factor ? 2 : Number.isInteger(v) ? 0 : 4, c.signed)
}
export const sign = (m: Market, r: ReportRow) =>
  m === 'cn' ? r.net : m === 'hk' ? r.delta : r.side === 'P' ? 1 : r.side === 'S' ? -1 : null
export function snapshotStats(m: Market, rows: ReportRow[], history: boolean) {
  const count = new Set(rows.map((r) => (history ? r.day : r.symbol))).size
  const values = rows.map((r) => sign(m, r))
  const labels = { cn: ['净买入', '净卖出'], hk: ['持股增加', '持股减少'], us: ['买入申报', '卖出申报'] }[m]
  return [
    { title: history ? '有记录的日期' : '涉及证券', value: count },
    { title: m === 'us' ? '交易分组' : '披露记录', value: rows.length },
    { title: labels[0] + '记录', value: values.filter((v) => v != null && v > 0).length },
    { title: labels[1] + '记录', value: values.filter((v) => v != null && v < 0).length },
  ]
}
