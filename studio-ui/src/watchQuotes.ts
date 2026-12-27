import { amount, num, pct, price } from './format'
import type { Stock } from './types'

export const quoteLabels = {
  price: '收盘价',
  change: '涨跌幅',
  r5: '5 日涨跌',
  r20: '20 日涨跌',
  r63: '63 日涨跌',
  short: '短期分',
  long: '长期分',
  amount: '成交额',
  cap: '总市值',
  pe: '市盈率',
  roe: 'ROE',
  profitYoY: '净利同比',
  salesYoY: '营收同比',
  dd1y: '近一年回撤',
} as const
export type QuoteKey = keyof typeof quoteLabels
export type QuoteSort = 'recent' | QuoteKey
export const quoteKeys = Object.keys(quoteLabels) as QuoteKey[]
export const fields: Record<'table' | 'finance', QuoteKey[]> = {
  table: ['price', 'change', 'r5', 'r20', 'r63', 'short', 'long', 'amount'],
  finance: ['price', 'change', 'cap', 'pe', 'roe', 'salesYoY', 'profitYoY', 'dd1y'],
}
export function quoteText(s: Stock, k: QuoteKey) {
  switch (k) {
    case 'price':
      return price(s.price, s.market)
    case 'change':
      return pct(s.change, 2, true)
    case 'short':
    case 'long':
      return num(s[k], 1)
    case 'amount':
    case 'cap':
      return amount(s[k])
    case 'pe':
      return num(s[k], 2)
    case 'roe':
    case 'profitYoY':
    case 'salesYoY':
      return pct(s[k], 1, true, k !== 'roe')
    default:
      return pct(s[k])
  }
}
