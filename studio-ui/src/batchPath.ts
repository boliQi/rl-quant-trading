import type { Edition, Market, Num } from './types'

export type BatchMode = 'all' | 'band' | 'portfolio'
export const batchModes: Record<BatchMode, string> = {
  all: '候选等额',
  band: '只算区间内',
  portfolio: '模拟资金',
}
export interface BatchPrice {
  symbol: string
  previous: number
  open: Num
  firstClose: Num
  gap: Num
  session: Num
  inside: boolean | null
}
export interface BatchMark {
  state: string
  close: Num
  net: Num
  stressed: Num
  gross: Num
  sinceFirst: Num
  index: Num
  inside: boolean | null
  invalidOn: string | null
  reviewOn: string | null
}
export interface BatchPoint {
  day: string
  sequence: number
  items: BatchMark[]
  portfolio: Num
  benchmark: Num
  exposure: Num
  funded: number
  triggered: number
  label: string
  known: boolean
  priced: number
  matched: number
  all: Num
  index: Num
  band: Num
  bandIndex: Num
  stressed: Num
  bandStressed: Num
}
export interface BatchPath {
  market: Market
  horizon: number
  edition: number
  day: string
  entry: string
  expires: string
  opened: boolean
  through: string
  version: number
  computed: string
  items: BatchPrice[]
  rows: BatchPoint[]
}

export function totalsAt(point: BatchPoint, mode: BatchMode, pressure: boolean) {
  const stress = pressure && mode !== 'portfolio'
  const value =
    mode === 'portfolio'
      ? point.portfolio
      : !point.known
        ? null
        : mode === 'band'
          ? stress
            ? point.bandStressed
            : point.band
          : stress
            ? point.stressed
            : point.all
  const base =
    mode === 'portfolio'
      ? point.benchmark
      : !point.known
        ? null
        : mode === 'band'
          ? point.bandIndex
          : point.index
  const active = value != null && base != null ? value - base : null
  return { value, base, active }
}
export function matchingBatch(data: BatchPath, ref: Edition, version: number) {
  const n = ref.items.length
  if (
    data.market !== ref.market ||
    data.day !== ref.day ||
    data.horizon !== ref.horizon ||
    data.version !== version ||
    data.edition !== ref.id ||
    data.entry !== ref.entry ||
    data.expires !== ref.expires
  )
    return false
  if (data.rows.length > data.horizon || data.items.length !== (data.rows.length ? n : 0)) return false
  if (data.items.some((v, i) => v.symbol !== ref.items[i]?.symbol)) return false
  if ((data.rows.length === data.horizon) !== data.through >= ref.expires) return false
  if (Boolean(data.rows.length) !== data.through >= ref.entry) return false
  return data.rows.every((row, i) => {
    if (row.items.length !== n || row.sequence !== i + 1 || row.day > data.through || row.day > ref.expires)
      return false
    if (i ? row.day <= data.rows[i - 1].day : row.day !== ref.entry) return false
    if ((row.day === ref.expires) !== (i + 1 === data.horizon)) return false
    const valid = row.items.filter((x) => x.net != null)
    const matched = valid.filter((x) => x.index != null).length
    if (valid.length !== row.priced || matched !== row.matched || row.known !== (n > 0 && matched === n))
      return false
    const means = [row.all, row.index, row.band, row.bandIndex, row.stressed, row.bandStressed]
    if (row.known ? means.some((x) => !Number.isFinite(x)) : means.some((x) => x != null)) return false
    return true
  })
}
export function batchCurves(data: BatchPath, mode: BatchMode, pressure: boolean) {
  const values = data.rows.map((r) => totalsAt(r, mode, pressure))
  const points = values
    .flatMap((v) => [v.value, v.base])
    .filter((v): v is number => v != null && Number.isFinite(v))
  const low = Math.min(0, ...points),
    high = Math.max(0, ...points)
  const top = high === low ? 0.01 : high
  const bottom = high === low ? -0.01 : low
  const height = top - bottom
  const x = (i: number) => (values.length < 2 ? 500 : 10 + (i * 980) / (values.length - 1))
  const y = (v: number) => 12 + (132 * (top - v)) / height
  function series(type: 'value' | 'base') {
    let prev = false,
      path = ''
    const dots: { x: number; y: number; i: number }[] = []
    values.forEach((v, i) => {
      const amount = v[type]
      if (amount == null || !Number.isFinite(amount)) {
        prev = false
        return
      }
      const a = x(i),
        b = y(amount)
      path += (prev ? 'L' : 'M') + a + ' ' + b
      dots.push({ x: a, y: b, i })
      prev = true
    })
    return { path, dots }
  }
  return {
    x,
    y,
    zero: y(0),
    top,
    bottom,
    valid: points.length > 0,
    value: series('value'),
    base: series('base'),
    values,
  }
}
export const stageName = (d: BatchPath) =>
  !d.opened
    ? '等待开盘'
    : !d.rows.length
      ? '等待首日收盘'
      : d.rows.length === d.horizon
        ? '已到期'
        : '持有期内'
export const emptyState = (state: string) =>
  (
    ({
      stale: '缺当日价',
      missing: '缺少报价',
      adjusted: '价格待核',
      pending: '等待行情',
      late: '未提前记录',
    }) as Record<string, string>
  )[state] || '待核对'
export function batchExport(ref: Edition, data: BatchPath) {
  const labels = [
    '市场',
    '持有交易日',
    '首版日期',
    '首次发布时间',
    '首版编号',
    '当前行情版本',
    '开盘日',
    '到期日',
    '估值日',
    '已过交易日',
    '到期',
    '股票代码',
    '名称',
    '原股数',
    '开盘区间下界',
    '开盘区间上界',
    '原参考价',
    '开盘',
    '在区间内',
    '首日收盘',
    '跳空',
    '首日开盘到收盘',
    '首日收盘后累计',
    '当日收盘',
    '累计毛涨跌',
    '成本基点',
    '单股累计净涨跌',
    '加压净涨跌',
    '状态',
    '首次失效',
    '首次复核',
    '同期指数',
    '全组可比数',
    '全组股数',
    '全组等额',
    '全组指数',
    '全组加压',
    '区间法',
    '区间法指数',
    '区间法加压',
    '当期预算',
    '模拟投入',
    '模拟资金回报',
    '同投入指数',
  ]
  const rows = data.rows.flatMap((t) =>
    t.items.map((mark, j) => {
      const q = data.items[j],
        item = ref.items[j]
      return [
        ref.market,
        ref.horizon,
        ref.day,
        ref.created,
        ref.id,
        data.version,
        ref.entry,
        ref.expires,
        t.day,
        t.sequence,
        t.day === ref.expires ? '是' : '否',
        q.symbol,
        item.name,
        item.shares,
        item.low,
        item.high,
        q.previous,
        q.open,
        q.inside == null ? '' : q.inside ? '是' : '否',
        q.firstClose,
        q.gap,
        q.session,
        mark.sinceFirst,
        mark.close,
        mark.gross,
        item.costBps,
        mark.net,
        mark.stressed,
        mark.net == null ? emptyState(mark.state) : t.day === ref.expires ? '到期' : '持有期内',
        mark.invalidOn,
        mark.reviewOn,
        mark.index,
        t.matched,
        t.items.length,
        t.all,
        t.index,
        t.stressed,
        t.band,
        t.bandIndex,
        t.bandStressed,
        ref.budget,
        t.exposure,
        t.portfolio,
        t.benchmark,
      ]
    }),
  )
  return { labels, rows }
}
