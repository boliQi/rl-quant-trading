import type { Market, Num } from './types'
import { csv } from './data'
import { labels } from './format'

export const outcomes = {
  ok: '有成交',
  pending: '未到期',
  base: '起点缺价',
  jump: '价格跳变待核',
  missing: '当日缺价',
} as const
export interface Milestone {
  n: number
  day?: string
  state: keyof typeof outcomes
  close?: Num
  change?: Num
  benchmark?: Num
  excess?: Num
}
export interface NoticePath {
  market: Market
  symbol: string
  id: number
  number: string
  displayed: string
  observed: string
  local: string
  zone: string
  asOf: string
  phase: string
  benchmark: string
  source: string
  overlapCount: number
  other: { number: string; title: string; displayed: string }[]
  base: string
  archivedLate: boolean
  path: (Milestone & { day: string })[]
  periods: Milestone[]
}
function percent(v?: Num) {
  return v == null ? null : Math.round(v * 1e7) / 1e5
}
export function exportPath(r: NoticePath) {
  csv(
    ['公告后走势', r.symbol, r.number].join('-') + '.csv',
    [
      '市场',
      '代码',
      '公告编号',
      '来源展示时间',
      '市场当地时间',
      '本机采集时间',
      '行情截至',
      '同区间其他公告',
      '比较起点',
      '第几个交易日',
      '交易日',
      '状态',
      '收盘价',
      '累计涨跌%',
      '基准',
      '基准涨跌%',
      '超额百分点',
      '日线来源',
    ],
    r.path.map((x) => [
      labels[r.market],
      r.symbol,
      r.number,
      r.displayed,
      r.local,
      r.observed,
      r.asOf,
      r.overlapCount,
      r.base,
      x.n,
      x.day,
      outcomes[x.state],
      x.close,
      percent(x.change),
      r.benchmark,
      percent(x.benchmark),
      percent(x.excess),
      r.source,
    ]),
  )
}
