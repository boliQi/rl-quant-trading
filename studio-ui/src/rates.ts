import { axis, colors, themeChart } from './charts'
import { num } from './format'
import type { Market } from './types'
import type { Validation } from './rateValidation'

export interface Measure {
  key: string
  name: string
  source: string
  url: string
  note: string
  rule: 'slope' | 'rate' | 'fx'
  threshold: number
  count: number
  first: string
  last: string
  value: number
}
export interface Environment {
  day: string
  fixing: string
  value: number
  prior: string | null
  previous: number | null
  metric: number
  group: number
}
export interface Window extends Environment {
  offset: number
  entry: string
  exit: string
  change: number
}
export interface Summary {
  group: number
  windows: number
  offsets: number
  minCount: number
  maxCount: number
  median?: number
  low?: number
  high?: number
  relative?: number
  positive?: number
  worst?: number
}
export type Point = [number, number | null, number | null, number, number | null]
export interface Study {
  market: Market
  id: number
  asOf: string
  fetched: string | null
  failed: boolean
  index: string
  indexes: { key: string; name: string; count: number }[]
  series: string
  catalog: Measure[]
  h: number
  since: number
  lag: number
  lookback: number
  maxAge: number
  maxGap: number
  minimum: number
  start?: string
  end?: string
  indexFetched?: string
  source?: string
  result: null | {
    current: Environment | null
    first: string | null
    last: string | null
    end: string | null
    uncovered: number
    missing: number
    gaps: number
    pending: number
    total: number
    rows: Summary[]
    examples: Window[]
    chart: Point[]
    validation?: Validation
    details?: [
      number,
      number,
      number,
      number | null,
      number | null,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
      number,
    ][]
  }
}

export function iso(n: number | null) {
  if (!n) return ''
  const s = String(n)
  return s.slice(0, 4) + '-' + s.slice(4, 6) + '-' + s.slice(6)
}
export function level(m: Measure, n: number | null | undefined) {
  if (n == null) return '—'
  return m.rule === 'slope' ? num(n, 1) + ' bp' : m.rule === 'fx' ? num(n, 4) : num(n, 3) + '%'
}
export function delta(m: Measure, n: number) {
  return m.rule === 'fx' ? num(n, 2, true) + '%' : num(n, 1, true) + ' bp'
}
export function bucket(m: Measure, idx: number) {
  return idx === -1
    ? '全部环境'
    : (m.rule === 'slope' ? ['倒挂', '0 至不足 100 bp', '100 bp 及以上'] : ['下行', '变化较小', '上行'])[idx]
}
export function rule(m: Measure) {
  if (m.rule === 'slope') return '利差小于 0 为倒挂，0 至不足 100 bp 为中间组，100 bp 及以上单列。'
  return (
    (m.rule === 'rate' ? '利率变动达到 ' + m.threshold + ' 个基点' : '汇率变动达到 ' + m.threshold + '%') +
    ' 划入上行或下行，其余为变化较小。'
  )
}
export function sameStudy(a: Study, b: Study) {
  return (
    a.market === b.market &&
    a.id === b.id &&
    a.fetched === b.fetched &&
    a.indexFetched === b.indexFetched &&
    a.index === b.index &&
    a.series === b.series &&
    !!a.result?.validation === !!b.result?.validation &&
    a.h === b.h &&
    a.since === b.since
  )
}
export function chart(series: Point[], m: Measure, indexName: string) {
  const c = colors()
  const days = series.map((r) => iso(r[0]))
  const a = axis()
  const scale = (i: number) => ({
    ...a,
    type: 'value',
    gridIndex: i,
    scale: true,
    splitNumber: 3,
    axisLabel: {
      ...a.axisLabel,
      formatter: (value: number) =>
        num(value, i === 1 ? (m.rule === 'slope' ? 0 : m.rule === 'fx' ? 3 : 2) : 0),
    },
  })
  return {
    ...themeChart(),
    legend: { show: false },
    grid: [
      { left: 60, right: 20, top: 13, height: '35%' },
      { left: 60, right: 20, top: '46%', height: '32%' },
    ],
    axisPointer: { link: [{ xAxisIndex: [0, 1] }] },
    xAxis: [0, 1].map((i) => ({
      ...a,
      type: 'category',
      data: days,
      gridIndex: i,
      splitLine: { show: false },
      boundaryGap: false,
      axisLabel: { ...a.axisLabel, show: i === 1, formatter: (x: string) => x.slice(0, 7) },
    })),
    yAxis: [scale(0), scale(1)],
    dataZoom: [
      {
        type: 'slider',
        bottom: 5,
        height: 17,
        xAxisIndex: [0, 1],
        showDataShadow: false,
        borderColor: c.soft,
        textStyle: { fontSize: 10, color: c.sub },
        fillerColor: c.brand + '22',
        brushSelect: false,
      },
    ],
    series: [
      {
        name: indexName,
        type: 'line',
        data: series.map((x) => x[3]),
        showSymbol: false,
        itemStyle: { color: c.blue },
        lineStyle: { width: 1.5 },
        tooltip: { valueFormatter: (v: number) => num(v, 2) },
      },
      {
        name: m.name,
        type: 'line',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: series.map((x) => x[2]),
        showSymbol: false,
        connectNulls: false,
        step: m.rule === 'rate' && ['china', 'hongkong', 'fed'].includes(m.key) ? 'end' : false,
        itemStyle: { color: c.brand },
        lineStyle: { width: 1.6 },
        tooltip: { valueFormatter: (v: number | null) => level(m, v) },
      },
    ],
  }
}
