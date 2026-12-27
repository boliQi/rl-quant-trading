import { axis, colors, themeChart } from './charts'
import { csv } from './data'
import { labels, pct } from './format'
import type { Market, Bar } from './types'

export interface RecordInfo {
  symbol: string
  name: string
  start: number | null
  end: number
  count: number
}
export interface ReplayRecord extends RecordInfo {
  id: string
  book: string
  group: string
}
export interface Catalog {
  market: Market
  id: number
  asOf: string
  groups: { key: string; name: string; note: string; items: RecordInfo[] }[]
}

export const states = {
  ok: '可比较',
  pending: '指数尚无完整区间',
  index: '观察日没有对应指数',
  gap: '指数日期间隔过长',
  calendar: '有成交日未收录在指数日历中',
  exit: '指定终点缺少成交',
  ended: '终点超出个股档案',
  jump: '价格跳变尚待核对',
}
export interface Outcome {
  h: number
  status: keyof typeof states
  end: string | null
  missing: number | null
  change: number | null
  benchmark: number | null
  relative: number | null
  low: number | null
  path: [string, number | null, number][]
}
export interface Playback {
  market: Market
  id: number
  asOf: string
  book: string
  symbol: string
  name: string
  source: string
  basis: string
  note: string
  benchmark: string
  day: string
  requested: string
  first: string
  last: string
  step: Record<string, string>
  total: number
  available: number
  chart: Bar[]
  change: Record<string, number | null>
  outcomes: Outcome[]
}
export function identifier(n: number | null) {
  if (!n) return '首日待查'
  const s = String(n)
  return s.slice(0, 4) + '-' + s.slice(4, 6) + '-' + s.slice(6)
}

export function records(catalog?: Catalog): ReplayRecord[] {
  return (
    catalog?.groups.flatMap((g) =>
      g.items.map((v) => ({ ...v, id: g.key + '|' + v.symbol, book: g.key, group: g.name })),
    ) || []
  )
}
export function select(items: ReplayRecord[], group: string, term: string, old: boolean, order: string) {
  const key = term.trim().toUpperCase()
  const view = items.filter(
    (v) =>
      (!group || v.book === group) &&
      (!old || (v.start != null && v.start < 20000101)) &&
      (!key || v.symbol.includes(key) || v.name.toUpperCase().includes(key)),
  )
  const priority = (v: ReplayRecord) => (v.symbol === key ? 0 : v.symbol.startsWith(key) ? 1 : 2)
  const rank = (v: ReplayRecord) =>
    order === 'start' ? v.start || Infinity : order === 'count' ? -v.count : order === 'end' ? -v.end : 0
  return view.sort((a, b) => {
    if (key) {
      const diff = priority(a) - priority(b)
      if (diff) return diff
      if (
        a.symbol === key &&
        b.symbol === key &&
        a.book !== b.book &&
        (a.book === 'live' || b.book === 'live')
      )
        return a.book === 'live' ? -1 : 1
    }
    return rank(a) - rank(b) || a.symbol.localeCompare(b.symbol) || a.book.localeCompare(b.book)
  })
}

export function curve(result: Outcome, benchmark: string) {
  const c = colors(),
    a = axis()
  const line = (name: string, idx: number, color: string) => ({
    name,
    type: 'line',
    data: result.path.map((d) => d[idx]),
    showSymbol: result.h === 5,
    symbolSize: 6,
    lineStyle: { color, width: 1.8 },
    itemStyle: { color },
    connectNulls: false,
    tooltip: { valueFormatter: (v: number | null) => pct(v) },
  })
  return {
    ...themeChart(),
    grid: { left: 63, right: 31, top: 31, bottom: 28 },
    legend: { textStyle: { color: c.ink, fontSize: 11 }, itemHeight: 8, itemWidth: 16, top: 1, left: 8 },
    xAxis: {
      ...a,
      type: 'category',
      data: result.path.map((d) => d[0]),
      boundaryGap: false,
      splitLine: { show: false },
      axisLabel: { ...a.axisLabel, formatter: (s: string) => s.slice(5), hideOverlap: true },
    },
    yAxis: {
      ...a,
      type: 'value',
      scale: true,
      splitNumber: 4,
      axisLabel: { ...a.axisLabel, formatter: (v: number) => pct(v, 1, false, false) },
    },
    series: [line('回放证券', 1, c.brand), line(benchmark, 2, c.blue)],
  }
}

export function downloadReplay(info: Playback, group: string) {
  const suffix = ['历史回放', labels[info.market], group, info.symbol, info.day].join('-')
  const origin = [group, info.symbol, info.name, info.source, info.basis, info.day, info.benchmark, info.note]
  const keys = ['独立档案', '证券标识', '档案名称', '行情来源', '价格口径', '观察日', '对照指数', '口径说明']
  if (!info.outcomes.length) {
    csv(
      suffix + '-截至观察日',
      [...keys, '成交日', '开', '高', '低', '收', '量', '指数收盘'],
      info.chart.map((row) => [...origin, ...row]),
    )
  } else {
    csv(
      suffix + '-后续表现',
      [
        ...keys,
        '对照天数',
        '指定终点',
        '状态',
        '缺少记录数',
        '天数',
        '日期',
        '相对观察日涨跌率',
        '同期指数涨跌率',
        '与指数涨跌差',
      ],
      info.outcomes.flatMap((r) => {
        const prefix = [...origin, r.h, r.end, states[r.status], r.missing]
        if (!r.path.length) return [[...prefix, null, null, null, null, null]]
        return r.path.map(([d, a, b], i) => [
          ...prefix,
          i,
          d,
          a,
          b,
          a == null ? null : Number((a - b).toFixed(10)),
        ])
      }),
    )
  }
}
