import { axis, colors, themeChart } from './charts'
import { csv } from './data'
import { labels, pct } from './format'
import type { Market, MarketData } from './types'

export const scopes = {
  all: '持仓和计划',
  held: '仅登记持仓',
  new: '仅新增计划',
  '5': '仅短期计划',
  '63': '仅长期计划',
}
export type Scope = keyof typeof scopes
export const examples = { end: '期末最弱', draw: '回撤最深', latest: '最近完整', gap: '含缺价时最弱' }
export type Example = keyof typeof examples
export const kinds = { '5': '短期', '63': '长期', held: '持仓' }

interface Pick {
  symbol: string
  name: string
  amount: number
  kind: keyof typeof kinds
  shares: number
  source?: string
  first?: string
  affected?: number
  endsMissing?: number
}
interface Stats {
  median: number
  lowest: number
  negative: number
}
export interface Episode {
  start: string
  end: string
  peak: string | null
  trough: string | null
  pnl: number
  drawdown: number | null
  change: number
  lossFromPeak: number | null
  reference: number
  parts: { symbol: string; exit: string; move: number; pnl: number; fall: number | null; absent: number }[]
  path: [string, number | null, number][]
}
export type WindowRow = [number, number, number, number, number | null, number]
export interface Pressure {
  id: number
  market: Market
  asOf: string
  revision: number
  h: number
  years: number
  scope: Scope
  budget: number
  notional: number
  benchmark: string
  picks: Pick[]
  reason: string
  count: number
  endpoints?:
    (Stats & { count: number; added: number; start: string; end: string; last: string; gap: boolean }) | null
  windows: WindowRow[]
  gaps?: WindowRow[]
  start?: string
  end?: string
  first?: string
  last?: string
  total?: number
  early?: number
  missing?: number
  calendar?: number
  jumps?: number
  examples?: Partial<Record<Example, Episode>>
  distinct?: number
  drawdown?: number
  separate?: Stats & { last: string }
  summary?: Stats
}

export function matchesBook(report: Pressure, data: MarketData) {
  if (
    report.market !== data.market ||
    report.id !== data.id ||
    report.asOf !== data.asOf ||
    report.budget !== data.portfolio.budget
  )
    return false
  if (report.reason && !report.picks.length)
    return report.count === 0 && !report.windows.length && !report.endpoints
  const s = report.scope
  const actual = new Map<string, number>()
  if (s === 'all' || s === 'held') {
    if (data.holdings.missing) return false
    for (const p of data.holdings.items) actual.set('held|' + p.symbol, (p.price || 0) * p.shares)
  }
  for (const h of ['5', '63'] as const)
    if (s === 'all' || s === 'new' || s === h) {
      for (const p of data.plans[h].items) {
        if (p.sizing.shares > 0) actual.set(h + '|' + p.symbol, p.levels.high * p.sizing.shares)
      }
    }
  const names = new Set(report.picks.map((p) => p.kind + '|' + p.symbol))
  return (
    names.size === actual.size &&
    report.picks.length === actual.size &&
    report.picks.every((p) => Math.abs((actual.get(p.kind + '|' + p.symbol) ?? NaN) - p.amount) < 0.00001)
  )
}

export function paths(episode: Episode) {
  const a = axis(),
    c = colors()
  function line(label: string, column: 1 | 2, color: string) {
    return {
      name: label,
      type: 'line',
      data: episode.path.map((row) => row[column]),
      showSymbol: episode.path.length < 10,
      symbolSize: 6,
      connectNulls: false,
      itemStyle: { color },
      lineStyle: { width: column === 1 ? 2 : 1.4, type: column === 1 ? 'solid' : 'dashed', color },
      tooltip: { valueFormatter: (v: number | null) => pct(v) },
    }
  }
  return {
    ...themeChart(),
    grid: { left: 58, right: 26, top: 34, bottom: 28 },
    legend: { left: 6, top: 2, itemHeight: 7, itemWidth: 16, textStyle: { color: c.ink, fontSize: 11 } },
    xAxis: {
      ...a,
      type: 'category',
      boundaryGap: false,
      splitLine: { show: false },
      data: episode.path.map((row) => row[0]),
      axisLabel: { ...a.axisLabel, formatter: (s: string) => s.slice(5) },
    },
    yAxis: {
      ...a,
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { ...a.axisLabel, formatter: (v: number) => pct(v, 2, false, false) },
    },
    series: [line('组合', 1, c.brand), line('同仓位指数', 2, c.blue)],
  }
}

const iso = (id: number) => String(id).replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3')
export function exportPressure(r: Pressure, currency: string) {
  const range = r.years ? '近 ' + r.years + ' 年' : '全部'
  const name = ['历史压力', labels[r.market], r.asOf, scopes[r.scope], r.h + '日', range].join('-')
  const items = [...r.windows, ...(r.gaps || [])].sort((a, b) => a[0] - b[0])
  csv(
    name,
    [
      '市场',
      '本币',
      '收盘日',
      '范围',
      '周期',
      '档案范围',
      '市场预算',
      '情景市值',
      '基准',
      '起点',
      '终点',
      '价格覆盖',
      '组合变化率',
      '同仓位指数变化率',
      '最大回撤率',
      '期末变动金额',
      '假设',
    ],
    items.map(([start, end, move, index, draw, pnl]) => [
      labels[r.market],
      currency,
      r.asOf,
      scopes[r.scope],
      r.h,
      range,
      r.budget,
      r.notional,
      r.benchmark,
      iso(start),
      iso(end),
      draw == null ? '仅有起止价，中途缺价' : '逐日完整',
      move,
      index,
      draw,
      pnl,
      '以当前金额重放，短期第5日转现金，持仓和长期持有至窗口终点，不计费用，滚动窗口重叠',
    ]),
  )
}
export function exportParts(r: Pressure, kind: Example, currency: string) {
  const ep = r.examples?.[kind]
  if (!ep) return
  const name = ['压力拆解', labels[r.market], scopes[r.scope], examples[kind], ep.start, ep.end].join('-')
  csv(
    name,
    [
      '市场',
      '本币',
      '收盘日',
      '情景',
      '起点',
      '终点',
      '区间高点',
      '随后低点',
      '仓位',
      '标识',
      '名称',
      '行情来源',
      '当前金额',
      '占预算',
      '实际测算至',
      '证券变化率',
      '期末影响金额',
      '回撤段影响金额',
      '持有期间缺价日数',
    ],
    ep.parts.map((p, i) => {
      const pick = r.picks[i]
      return [
        labels[r.market],
        currency,
        r.asOf,
        examples[kind],
        ep.start,
        ep.end,
        ep.peak,
        ep.trough,
        kinds[pick.kind],
        p.symbol,
        pick.name,
        pick.source,
        pick.amount,
        pick.amount / r.budget,
        p.exit,
        p.move,
        p.pnl,
        p.fall,
        p.absent,
      ]
    }),
  )
}
