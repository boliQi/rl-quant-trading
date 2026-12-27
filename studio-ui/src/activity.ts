import type { ActivityKey, ActivityRow, Market, Num } from './types'
import { amount, num, pct } from './format'
type Field = { key: ActivityKey; title: string; unit: string }
const f = (key: ActivityKey, title: string, unit: string): Field => ({ key, title, unit })
export const fields: Record<Market, Field[]> = {
  cn: [
    f('net', '融资净买入', '元'),
    f('balance', '融资余额', '元'),
    f('floatRatio', '占流通市值', '%'),
    f('buy', '融资买入', '元'),
    f('repay', '融资偿还', '元'),
    f('loanShares', '融券余量', '股'),
    f('loanValue', '融券余额', '元'),
    f('change', '融资余额变动', '%'),
  ],
  hk: [
    f('shortValue', '申报淡仓金额', '港元'),
    f('shortShares', '申报股数', '股'),
    f('delta', '较上期增减', '股'),
    f('change', '较上期变化', '%'),
  ],
  us: [
    f('reported', '场外成交量', '股'),
    f('shortVolume', '卖空成交量', '股'),
    f('volumeRatio', '卖空占比', '%'),
    f('delta', '占比日变化', '百分点'),
    f('exempt', '其中豁免卖空', '股'),
  ],
}
export const titles: Record<Market, string> = { cn: '融资融券明细', hk: '每周申报淡仓', us: '场外卖空成交' }
export const notes = {
  cn: '融资净买入为融资买入减偿还，余额占比以流通市值计算。沪、深、北可能分批更新，缺失记录不补零。',
  hk: '香港证监会按申报日汇总达到申报门槛的淡仓。未列出不代表没有淡仓，股数变化也可能涉及公司行动。',
  us: 'FINRA 的常规时段 TRF / ADF 公开成交口径。比例的分母仅含该文件中的场外成交，卖空量已包含豁免卖空。不能据此推算未平仓空头或全市场占比。',
}
export const chartKeys: Record<Market, ActivityKey> = { cn: 'balance', hk: 'shortShares', us: 'volumeRatio' }
export function show(m: Market, key: ActivityKey, v?: Num, exact = false) {
  if (v == null) return '—'
  if (['floatRatio', 'volumeRatio', 'change'].includes(key))
    return pct(v, exact ? 4 : 2, true, key === 'change')
  if (key === 'delta' && m === 'us') return num(v, exact ? 4 : 2, true) + ' 个百分点'
  const sign = (key === 'delta' || key === 'net') && v > 0 ? '+' : ''
  if (exact || Math.abs(v) < 10000) return sign + num(v, Number.isInteger(v) ? 0 : m === 'us' ? 6 : 2)
  return sign + amount(v, 2)
}
export const rowTitle = (m: Market, k: ActivityKey, v: ActivityRow) =>
  show(m, k, v[k], true) +
  (k === 'change' || k === 'delta' ? (v.previous ? ' · 与 ' + v.previous + ' 比较' : ' · 缺少可比数据') : '')
export function parts(venues: string) {
  return venues
    .split(',')
    .map((s) => ({ SH: '沪', SZ: '深', BJ: '北' })[s] || s)
    .join('、')
}
export function summary(m: Market, items: ActivityRow[]) {
  const sum = (k: ActivityKey) => items.reduce((acc, row) => acc + (row[k] ?? 0), 0)
  const metric = (name: string, value: Num, unit: string, format?: ActivityKey) => ({
    name,
    value: format ? show(m, format, value) : amount(value, 2),
    unit,
  })
  if (m === 'cn')
    return [
      metric('融资余额', sum('balance'), '元'),
      metric('融资净买入', sum('net'), '元', 'net'),
      metric('融券余额', sum('loanValue'), '元'),
      metric('融资净买入为正', items.filter((x) => (x.net ?? 0) > 0).length, '只'),
    ]
  if (m === 'hk')
    return [
      metric('申报淡仓金额', sum('shortValue'), '港元'),
      metric('有申报淡仓', items.filter((x) => x.shortShares).length, '只'),
      metric('股数增加', items.filter((x) => (x.delta ?? 0) > 0).length, '只'),
      metric('股数减少', items.filter((x) => (x.delta ?? 0) < 0).length, '只'),
    ]
  const total = sum('reported')
  return [
    metric('场外成交', total, '股'),
    metric('卖空成交', sum('shortVolume'), '股'),
    metric('合计卖空占比', total ? (sum('shortVolume') / total) * 100 : null, '', 'volumeRatio'),
    metric('其中豁免卖空', sum('exempt'), '股'),
  ]
}
