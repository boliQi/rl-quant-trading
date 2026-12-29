import { csv } from './data'
import type { Horizon, Market, Num } from './types'
import { cases, accounts, windows, type Case, type Ledger, type Scope, type Summary } from './sessionStudy'
import { num, labels } from './format'

export const hypotheses = { joint: '双条件', matched: '同组内挑选' } as const
export const estimators = { base: '训练均值', linear: '逻辑回归', tree: '分类树', joint: '两者平均' } as const
export const names = {
  blend: '量价融合',
  rolling: '原滚动',
  joint: '双条件',
  mixed: '名次各半',
  matched: '同组内挑选',
  together: '组内名次各半',
  reverse: '反向分组',
} as const
export const details = {
  blend: '沿用规则与树模型的量价排序，作为前五比较的参照。',
  rolling: '按最近已到期的量价样本更新线性模型。',
  joint: '让两个模型分别估计扣费后赚钱且跑赢价格指数的概率，再取均值排序。',
  mixed: '原量价融合与双条件的全池名次各占一半。',
  matched: '保留原量价前十的波动与成交额分组，在同组内按双条件分数依次选股。',
  together: '沿用原量价前十的分组，在组内将量价名次与双条件名次各取一半。',
  reverse: '保留双条件前十的分组，按原量价名次在组内选股。',
} as const
export const checks = {
  rate: '前五达标率',
  bounds: '前五差值区间',
  loss: '预测误差',
  lossBounds: '误差改善区间',
  payoff: '每笔平均盈亏',
  tail: '最差 5% 均值',
  base: '各项组合',
  lag5: '并购结算',
} as const
export type Target = keyof typeof hypotheses
export type Method = keyof typeof names
export type Estimator = keyof typeof estimators
export type Rule = keyof typeof checks
export type Metric = 'stress' | 'zero' | 'regular'
type Interval = { n: number; share: number; expected: Num; actual: Num }
type Estimate = {
  mean: number
  brier: number
  logLoss: number
  bias: number
  error: number
  improvement: Record<'brier' | 'logLoss', Summary>
  bins: Interval[]
}
export interface Payment {
  rate: number
  positive: number
  ahead: number
  lags: number
  down: number
  neither: number
  positiveMean: Num
  otherMean: Num
  positivePart: number
  otherPart: number
  tail: number
  bottom: number
  mean: number
  median: number
  index: number
  allPositive: number
  allNonpositive: number
  basketBottom: number
  basketPositive: number
}
type Counts = { total: number; seen: number; hits: number; bounds: [number, number] }
export type Paired = { days: number; control: Payment; tested: Payment; hit: Summary; net: Summary }
type Exposure = { n: number; mean: Num; gap: Num; absolute: Num }
export type Leader = Counts & {
  days: number
  overlap: number
  common: Paired | null
  exposure: Record<'volatility' | 'risk' | 'liquidity', Exposure>
}
export type Pool = Counts & {
  eligible: number
  days: number
  rate: number
  estimates: Record<Estimator, Estimate>
}
export type Account = {
  regular: number
  stress: number
  zero: number
  drawdown: number
  entered: number
  held: number
  credited: number
}
type Result = { med: number; wins: number; losses: number; n: number }
type Reference = 'blend' | 'rolling' | 'joint' | 'index' | 'fund'
type AccountCheck = {
  methods: Record<Method, Account>
  targets: Record<
    Target,
    {
      checks: Record<'stress' | 'zero' | 'risk', boolean>
      changes: Record<Metric, Partial<Record<Reference, Result | null>>>
    }
  >
}
type Tuple = [number, number, number, number, number, number, number]
type Books<T> = Record<Ledger, Record<Case, T>>
type Path = {
  start: string
  entry: string
  end: string
  signals: number
  cycles: number
  index: number
  fund: Num
  arms: Books<Record<Method, Tuple>>
}
type Group = {
  first: string
  last: string
  start: string
  end: string
  pool: Pool
  leaders: Record<Method, Leader>
  arms: Books<AccountCheck>
  checks: Record<Target, Partial<Record<Rule, boolean | null>>>
  offsets: Path[]
  fits: { split: string; first: string; lastLabel: string; sessions: number; rows: number; base: number }[]
}
export type OutcomeReport = {
  market: Market
  asOf: string
  created: string
  version: number
  cost: number
  extra: number
  index: string
  fund: string
  note: string
  stale: boolean
  passed: Record<Horizon, Record<Target, boolean>>
  scopes: Partial<Record<Scope, { asOf: string; retained: boolean; tests: Record<Horizon, Group> }>>
}
export function bound(v?: Summary, scale = 100) {
  return v?.interval
    ? v.interval.map((x) => num(x * scale, scale === 100 ? 2 : 5, true)).join(' 至 ')
    : '样本不足'
}
export function delta(v: Num | undefined) {
  return v == null ? '—' : num(100 * v, 2, true) + ' 个百分点'
}
export const ordered = Object.keys(names) as Method[]
export const controls = (name: Target): Reference[] => [
  'blend',
  name === 'joint' ? 'rolling' : 'joint',
  'index',
  'fund',
]

export function downloadOutcomes(d: OutcomeReport, h: Horizon, s: Scope, book: Ledger, c: Case) {
  const r = d.scopes[s]
  if (!r || r.retained || d.stale) return
  const f = r.tests[h]
  const rows = f.offsets.flatMap((row) =>
    ordered.map((k) => {
      const y = row.arms[book][c][k]
      const pair = f.leaders[k].common
      return [
        labels[d.market],
        d.asOf,
        r.asOf,
        windows[s],
        h,
        accounts[book],
        cases[c],
        names[k],
        d.cost,
        d.extra,
        row.start,
        row.entry,
        row.end,
        row.cycles,
        row.signals,
        ...y,
        d.index,
        row.index,
        d.fund,
        row.fund,
        pair?.days,
        pair?.control.rate,
        pair?.tested.rate,
        pair?.control.mean,
        pair?.tested.mean,
        pair?.control.tail,
        pair?.tested.tail,
      ]
    }),
  )
  csv(
    ['命中与收益', d.market, r.asOf, h, s, book, c].join('-'),
    [
      '市场',
      '快照日期',
      '样本截至',
      '样本范围',
      '交易日',
      '结算',
      '组合',
      '量价排序',
      '往返基点',
      '另加基点',
      '首个观察日',
      '首次开盘',
      '结束日',
      '轮数',
      '有信号轮数',
      '年化',
      '加压年化',
      '期末滞留折零年化',
      '常规最深回撤',
      '期末滞留证券数',
      '入场次数',
      '已结算公司事件',
      '价格指数',
      '指数年化',
      '分红调整基金',
      '基金加压年化',
      '全段前五共同日数',
      '同日原达标率',
      '同日该方法达标率',
      '同日原每笔平均',
      '同日该方法每笔平均',
      '同日原最差5%均值',
      '同日该方法最差5%均值',
    ],
    rows,
  )
}
export function downloadEstimates(d: OutcomeReport, h: Horizon, s: Scope) {
  const r = d.scopes[s]
  if (!r || r.retained || d.stale) return
  const pool = r.tests[h].pool
  csv(
    ['概率校验', d.market, r.asOf, h, s].join('-'),
    [
      '市场',
      '截止',
      '样本',
      '交易日',
      '方法',
      '合格日',
      '全部记录',
      '可核记录',
      '均方误差',
      '对数损失',
      '分档加权绝对差',
      '档位下限',
      '档位上限',
      '记录数',
      '日期等权占比',
      '预测均值',
      '实际达标比例',
    ],
    (Object.keys(estimators) as Estimator[]).flatMap((k) => {
      const est = pool.estimates[k]
      return est.bins.map((v, i) => [
        labels[d.market],
        r.asOf,
        windows[s],
        h,
        estimators[k],
        pool.days,
        pool.total,
        pool.seen,
        est.brier,
        est.logLoss,
        est.error,
        i / 10,
        (i + 1) / 10,
        v.n,
        v.share,
        v.expected,
        v.actual,
      ])
    }),
  )
}
