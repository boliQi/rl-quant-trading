import type { HistoryGap } from './types'

export const gapLabels: Record<HistoryGap, string> = {
  gapDaily: '日线待核',
  gapRange: '价格冲突',
  gapQuote: '报价不全',
  gapRecheck: '收盘待复核',
}

export const gapHints: Record<HistoryGap, string> = {
  gapDaily: '报价齐全，尚缺可用日线',
  gapRange: '开盘价或收盘价超出高低区间',
  gapQuote: '开高低收或成交量缺失、无效',
  gapRecheck: '等待收盘缓冲期后的再次核对',
}

export const gapKeys = Object.keys(gapLabels) as HistoryGap[]
