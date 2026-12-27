import type { MarketData, Stock } from './types'
import { amount, num, price } from './format'
type Metric = 'cap' | 'amount20' | 'price'
export function gateMetric(reason: string, data: MarketData) {
  const rule = data.constraints
  let field: Metric
  let limit: number | undefined
  let name: string
  if (reason === '20 日成交额中位数不足') {
    field = 'amount20'
    limit = rule.minTurnover
    name = '20 日成交额中位数'
  } else if (reason === '低于市值门槛或市值缺失') {
    field = 'cap'
    limit = rule.researchCap
    name = '研究市值'
  } else if (reason === '低价证券风控') {
    field = 'price'
    limit = rule.minPrice
    name = '收盘价'
  } else return
  if (!limit || !Number.isFinite(limit) || limit <= 0) return
  const base = limit
  return {
    field,
    base,
    name,
    threshold: (field === 'price' ? price(base, data.market) : amount(base, 2)) + ' ' + data.currency,
    distance: (r: Stock) => {
      const x = r[field]
      if (x == null || x <= 0 || !Number.isFinite(x)) return '无法核对'
      const gap = 100 * (1 - x / base)
      if (gap <= 0) return '请核对数据'
      return gap < 0.1 ? '差距 <0.1%' : '差 ' + num(gap, 1) + '%'
    },
  }
}
export function reasonCounts(stocks: Stock[]) {
  const result = new Map<string, number>()
  for (const { reason } of stocks) if (reason) result.set(reason, (result.get(reason) || 0) + 1)
  return Array.from(result).sort(([a, x], [b, y]) => y - x || a.localeCompare(b, 'zh-CN'))
}
