import { csv } from './data'
import type { Bar, Market } from './types'

type Reason = 'pending' | 'absent' | 'invalid' | 'outside'
interface Tape {
  bars: Bar[]
  reason: Reason | null
  source: string | null
}
export interface PriceArchive {
  id: number
  market: Market
  symbol: string
  asOf: string
  listed: string | null
  daily: Tape
  archive: Tape
}
export const reasons: Record<Reason, string> = {
  pending: '与本期行情未对齐',
  absent: '本地暂无记录',
  invalid: '数据校验未通过',
  outside: '本期范围内无记录',
}
export const sources = ['archive', 'daily'] as const
export type TapeId = (typeof sources)[number]
export const tapeName = { archive: '长期档案', daily: '日常行情' }
export const comparison = {
  archive: '仅档案',
  daily: '仅日常',
  uneven: '基期不同',
  first: '无前值',
  diverged: '差逾 1 基点',
  near: '差在 1 基点内',
}
type Match = keyof typeof comparison
interface Observation {
  day: string
  daily?: Bar
  archive?: Bar
  dailyPrevious?: string
  archivePrevious?: string
  dailyChange: number | null
  archiveChange: number | null
  difference: number | null
  kind: Match
}
function validDay(day: unknown): day is string {
  if (typeof day !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(day) || day < '1900-01-01') return false
  const value = Date.parse(day)
  return Number.isFinite(value) && new Date(value).toISOString().slice(0, 10) === day
}
function validTape(t: Tape, data: PriceArchive) {
  if (!t || !Array.isArray(t.bars)) return false
  if (!t.bars.length)
    return t.source === null && typeof t.reason === 'string' && Object.hasOwn(reasons, t.reason)
  if (t.reason !== null || typeof t.source !== 'string' || !t.source.trim()) return false
  let prev = ''
  for (const r of t.bars) {
    if (
      !Array.isArray(r) ||
      r.length !== 7 ||
      !validDay(r[0]) ||
      r[0] <= prev ||
      r[0] > data.asOf ||
      (data.listed && r[0] < data.listed) ||
      r[6] !== null ||
      !r.slice(1, 6).every((v) => typeof v === 'number' && Number.isFinite(v) && v > 0) ||
      r[2] < Math.max(r[1], r[4]) * 0.99989 ||
      r[3] > Math.min(r[1], r[4]) * 1.00011 ||
      r[3] > r[2]
    )
      return false
    prev = r[0]
  }
  return true
}
export function verifyArchive(data: PriceArchive, m: Market, version: number, symbol: string, asOf: string) {
  if (
    !data ||
    data.id !== version ||
    data.market !== m ||
    data.symbol !== symbol ||
    data.asOf !== asOf ||
    !validDay(data.asOf) ||
    (data.listed !== null && !validDay(data.listed)) ||
    !sources.every((k) => validTape(data[k], data)) ||
    (data.daily.bars.length && data.daily.bars.at(-1)?.[0] !== asOf)
  )
    throw Error('日线内容或行情版本有变化，请重新打开档案')
  return data
}
function point(list: Bar[], i: number) {
  const row = list[i],
    prev = i > 0 ? list[i - 1] : undefined
  const change = row && prev ? row[4] / prev[4] - 1 : null
  return { row, prev: prev?.[0], change: Number.isFinite(change) ? change : null }
}
// O(n) two-way scan. Compare returns only for identical pairs of observations.
export function reconcile(data: PriceArchive) {
  const a = data.archive.bars,
    b = data.daily.bars,
    rows: Observation[] = []
  let i = a.length - 1,
    j = b.length - 1
  while (i >= 0 || j >= 0) {
    const ad = a[i]?.[0] || '',
      bd = b[j]?.[0] || ''
    const day = ad > bd ? ad : bd
    const l = point(a, ad === day ? i-- : -1),
      r = point(b, bd === day ? j-- : -1)
    const diff =
      l.change != null && r.change != null && l.prev === r.prev ? (r.change - l.change) * 10000 : null
    const difference = diff != null && Number.isFinite(diff) ? diff : null
    const kind: Match = !l.row
      ? 'daily'
      : !r.row
        ? 'archive'
        : difference == null
          ? l.prev !== r.prev
            ? 'uneven'
            : 'first'
          : Math.abs(difference) > 1 + 1e-8
            ? 'diverged'
            : 'near'
    rows.push({
      day,
      archive: l.row,
      daily: r.row,
      archivePrevious: l.prev,
      dailyPrevious: r.prev,
      archiveChange: l.change,
      dailyChange: r.change,
      difference,
      kind,
    })
  }
  return rows
}
export function exportArchive(data: PriceArchive, rows: Observation[]) {
  const columns = [
    '市场',
    '代码',
    '行情版本',
    '行情截至',
    '上市日',
    '日期',
    '核对',
    '涨跌幅差(日常减档案,基点)',
  ]
  for (const k of sources)
    for (const c of [
      '来源',
      '记录截至',
      '前值日期',
      '复权开',
      '复权高',
      '复权低',
      '复权收',
      '成交量(股)',
      '涨跌幅(小数)',
    ])
      columns.push(tapeName[k] + c)
  csv(
    '日线档案-' + data.market + '-' + data.symbol + '-' + data.asOf,
    columns,
    rows.map((x) => [
      data.market,
      data.symbol,
      data.id,
      data.asOf,
      data.listed,
      x.day,
      comparison[x.kind],
      x.difference,
      ...sources.flatMap((k) => [
        data[k].source,
        data[k].bars.at(-1)?.[0],
        x[k === 'daily' ? 'dailyPrevious' : 'archivePrevious'],
        ...[1, 2, 3, 4, 5].map((i) => x[k]?.[i]),
        x[k === 'daily' ? 'dailyChange' : 'archiveChange'],
      ]),
    ]),
  )
}
