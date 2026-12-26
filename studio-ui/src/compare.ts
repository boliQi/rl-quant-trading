import { reactive } from 'vue'
import type { Market, Num, IndexData, Bar } from './types'
import { markets } from './format'
import { notify } from './state'

const storageKey = 'zhiheng-compare-v1'
const empty = (): Record<Market, string[]> => ({ cn: [], hk: [], us: [] })
function read() {
  const out = empty()
  try {
    const all = JSON.parse(localStorage.getItem(storageKey) || '{}')
    for (const m of markets) {
      if (Array.isArray(all[m]))
        out[m] = [
          ...new Set<string>(
            all[m].filter((s: unknown) => typeof s === 'string' && /^[A-Z0-9.-]{1,25}$/.test(s)),
          ),
        ].slice(0, 4)
    }
  } catch {
    /* Users can always start a new comparison. */
  }
  return out
}
export const choices = reactive(read())
export function selectGroup(m: Market, symbols: string[]) {
  choices[m] = [...new Set(symbols)].slice(0, 4)
  try {
    localStorage.setItem(storageKey, JSON.stringify(choices))
  } catch {
    notify('本次对比可用，浏览器没有保存选择', 'error')
  }
}
export function compareStock(m: Market, symbol: string, feedback = true) {
  const group = choices[m]
  if (group.includes(symbol)) {
    selectGroup(
      m,
      group.filter((x) => x !== symbol),
    )
    if (feedback) notify('已从对比中移除 ' + symbol)
    return
  }
  if (group.length >= 4) {
    notify('同一市场最多比较 4 只。请先在「个股对比」移除一只。', 'error')
    return
  }
  selectGroup(m, [...group, symbol])
  if (feedback) notify('已加入「个股对比」 · ' + symbol)
}

export function changePath(index: IndexData['series'], bars: Bar[], span: number) {
  const period = index.slice(-span - 1)
  const missing = { rates: [] as Num[], gain: null, excess: null, observations: 0 }
  if (period.length !== span + 1) return missing
  const values = new Map(bars.map((b) => [b[0], b[4]]))
  const start = values.get(period[0][0]),
    last = values.get(period[span][0])
  if (!start || !last || start <= 0 || last <= 0) return missing
  const rates = period.map(([day]) => {
    const close = values.get(day)
    return close && close > 0 ? close / start - 1 : null
  })
  const gain = last / start - 1
  return {
    rates,
    gain,
    excess: gain - (period[span][1] / period[0][1] - 1),
    observations: rates.filter((x) => x != null).length,
  }
}
