import { csv } from './data'
import { labels, num } from './format'
import type { Market } from './types'

export const states = {
  ok: '按期完成',
  history: '历史不足',
  trend: '趋势不符',
  unquoted: '缺开盘价',
  entry: '开盘受限',
  band: '开盘区间外',
  missing: '缺到期价',
  locked: '到期受限',
}
export interface WindowItem {
  day: string
  open: string
  end: string
  state: keyof typeof states
  gap: number | null
  adverse: number | null
  net?: number
  stress?: number
  benchmark?: number
}
export interface Windows {
  market: Market
  id: number
  symbol: string
  source: string
  benchmark: string
  h: number
  years: number
  band: boolean
  similar: boolean
  first: string
  last: string
  cutoff: string
  cost: number
  extra: number
  trend: { stock: boolean; market: boolean } | null
  status: Partial<Record<keyof typeof states, number>>
  count: number
  items: WindowItem[]
  paths: number
  adverse: number | null
  adverseStart: string | null
  stats: {
    quantiles: number[]
    positive: number
    above: number
    medianSpread: number
    medianStress: number
    worst: string
    minimum: number
  } | null
  sensitivity: { phases: number; minimum: number; min: number | null; max: number | null }
}

function bounds(i: number, step: number) {
  const label = (v: number) => num(v * step, step < 1 ? 1 : 0) + '%'
  return i === -6 ? '低于 ' + label(i + 1) : i === 5 ? label(i) + ' 及以上' : label(i) + ' 至 ' + label(i + 1)
}
export function distribution(result: Windows) {
  if (!result.stats) return []
  const q = result.stats.quantiles
  const scale = (Math.max(Math.abs(q[0]), Math.abs(q[4])) * 100) / 4
  const step = [0.5, 1, 2, 3, 5, 10, 20, 25, 50, 100].find((x) => x >= scale) || 200
  const groups = Array.from({ length: 12 }, (_, i) => ({
    label: bounds(i - 6, step),
    min: i === 0 ? -Infinity : ((i - 6) * step) / 100,
    max: i === 11 ? Infinity : ((i - 5) * step) / 100,
    tick: i % 2 === 0 && i ? num((i - 6) * step, 0) + '%' : '',
    items: [] as WindowItem[],
  }))
  for (const row of result.items)
    if (row.net != null) {
      const value = row.net
      const bucket = groups.find((b) => value >= b.min && value < b.max)
      bucket?.items.push(row)
    }
  const max = Math.max(1, ...groups.map((b) => b.items.length))
  return groups.map((b) => ({ ...b, height: (100 * b.items.length) / max + '%' }))
}
export function exportWindows(r: Windows) {
  const ratio = (n?: number | null) => (n == null ? null : Math.round(n * 1e7) / 1e5)
  csv(
    [labels[r.market], r.symbol, r.h + '日历史对照', r.cutoff].join('-') + '.csv',
    [
      '市场',
      '代码',
      '数据截至',
      '基准',
      '持有交易日',
      '回看年数',
      '限开盘区间',
      '限相同趋势',
      '往返成本BP',
      '额外压力BP',
      '观察日',
      '计划开盘日',
      '计划到期日',
      '状态',
      '开盘跳空%',
      '扣费收益%',
      '基准收益%',
      '加压收益%',
      '期间下探%',
      '日线来源',
    ],
    r.items.map((x) => [
      labels[r.market],
      r.symbol,
      r.cutoff,
      r.benchmark,
      r.h,
      r.years || '全部',
      Number(r.band),
      Number(r.similar),
      r.cost,
      r.extra,
      x.day,
      x.open,
      x.end,
      states[x.state],
      ratio(x.gap),
      ratio(x.net),
      ratio(x.benchmark),
      ratio(x.stress),
      ratio(x.adverse),
      r.source,
    ]),
  )
}
