export type Decimal = number | null
export type Observation = 'gap' | 'session' | 'holding'
export type RankKey = 'combined' | 'price'
export interface Band {
  group: number
  size: number
  observed: number
  mean: Decimal
  median: Decimal
  positive: Decimal
  adjusted: number
  residual: Decimal
}
export interface Profile {
  groups: Band[]
  spread: Decimal
  relative: Decimal
  correlation: Decimal
  neutralCorrelation: Decimal
}
export interface Movement {
  count: number
  mean: Decimal
  combined: Profile
  price: Profile
}
export interface RankReport {
  market: string
  day: string
  created: string
  entry: string
  expires: string
  horizon: number
  method: string
  revision: string
  through: string
  days: string[]
  size: number
  issues: Record<string, number>
  entryQuotes: number | null
  exitQuotes: number | null
  values: Partial<Record<Observation, Movement>>
}
export const paths: RankKey[] = ['combined', 'price']
export const labels = { combined: '综合排名', price: '量价排名' }
export const spans: Observation[] = ['gap', 'session', 'holding']
export const times = { gap: '开盘跳空', session: '首日盘内', holding: '持有至到期' }
export const issues: Record<string, string> = {
  listing: '上市日不符',
  absent: '缺首日日线',
  adjusted: '价格口径有变',
  bad: '量价异常',
  conflict: '开盘价冲突',
  closeConflict: '首日收盘价冲突',
  incomplete: '持有期缺交易日',
  invalid: '持有期量价异常',
  exitConflict: '到期价冲突',
}

export function tableRows(r: RankReport) {
  return spans.flatMap((k) => {
    const value = r.values[k]
    return value
      ? paths.flatMap((p) =>
          value[p].groups.map((v) => [
            r.market,
            r.day,
            r.created,
            r.entry,
            r.expires,
            r.horizon,
            r.revision,
            r.method,
            r.through,
            times[k],
            labels[p],
            v.group,
            v.size,
            v.observed,
            v.mean,
            v.median,
            v.positive,
            v.adjusted,
            v.residual,
            value[p].spread,
            value[p].relative,
            value[p].correlation,
            value[p].neutralCorrelation,
          ]),
        )
      : []
  })
}
export const columns = [
  '市场',
  '信号日',
  '记录时间',
  '首日',
  '到期日',
  '周期',
  '版本',
  '量价方法',
  '数据截至',
  '观察段',
  '排序',
  '组号',
  '原组只数',
  '有效只数',
  '等权均值',
  '中位数',
  '上涨占比',
  '同行可比只数',
  '扣除行业后均值',
  '首尾差',
  '扣除行业后首尾差',
  '排名IC',
  '扣除行业后排名IC',
]
