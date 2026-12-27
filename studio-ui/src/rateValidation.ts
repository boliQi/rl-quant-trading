import { csv } from './data'
import { labels, safeLink } from './format'
import { iso, bucket, type Study, type Measure } from './rates'

export const titles = {
  prior: '历史上涨频率',
  price: '只看指数价格',
  plus: '价格＋指标',
  delayed: '价格＋延后指标',
} as const
export type Arm = keyof typeof titles
interface Pair {
  plus: number
  delayed: number
  count: number
}
interface Year extends Pair {
  year: number
  train: number
  from: string
  through: string
  first: string
  last: string
  end: string
  loss: number[]
}
export interface Validation {
  delay: number
  history: number
  minYears: number
  yearsBack: number
  minTrain: number
  penalty: number
  minPhase: number
  original: number
  common: number
  tested: number
  positive?: number
  first: string | null
  end: string | null
  years: Year[]
  phases: (Pair & { offset: number })[]
  scores: { name: Arm; brier: number; accuracy: number; change: number }[]
  details?: [
    number,
    number,
    number,
    number,
    number,
    number,
    number,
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
export function exportValidation(info: Study, title: string, metric: Measure, v: Validation) {
  const years = new Map(v.years.map((y) => [y.year, y]))
  if (!v.details?.length || v.details.length !== v.tested) throw new Error('滚动验证样本不完整，请重新读取。')
  const lead = String(info.lag) + ' 天'
  const strict = String(v.delay) + ' 天'
  csv(
    [labels[info.market], title, metric.name, info.h + '日滚动验证', info.asOf]
      .join('-')
      .replaceAll('/', '_'),
    [
      '指数',
      '代码',
      '外部指标',
      '来源',
      '来源链接',
      '指标说明',
      '资料更新UTC',
      '周期天数',
      '对齐日',
      '偏移交易日',
      '训练首个对齐日',
      '训练最后结算日',
      '训练窗口',
      lead + '指标日期',
      lead + '分组',
      strict + '指标日期',
      strict + '分组',
      '基准起点',
      '起点收盘',
      '基准终点',
      '终点收盘',
      '上涨记1',
      '历史上涨频率',
      '价格估计',
      '价格加指标估计',
      '价格加延后指标估计',
      '历史频率平方误差',
      '价格平方误差',
      '加指标平方误差',
      '加延后指标平方误差',
    ],
    v.details.map(([day, offset, before, group, late, lagged, start, a, end, b, y, ...scores]) => {
      const yr = years.get(Math.trunc(day / 10000))
      if (!yr || yr.through >= iso(day)) throw new Error('训练期与验证期重叠，请重新读取。')
      return [
        title,
        info.index,
        metric.name,
        metric.source,
        safeLink(metric.url),
        metric.note,
        info.fetched,
        info.h,
        iso(day),
        offset,
        yr.from,
        yr.through,
        yr.train,
        iso(before),
        bucket(metric, group),
        iso(late),
        bucket(metric, lagged),
        iso(start),
        a,
        iso(end),
        b,
        y,
        ...scores,
        ...scores.map((score) => Number(((score - y) ** 2).toFixed(10))),
      ]
    }),
  )
}
