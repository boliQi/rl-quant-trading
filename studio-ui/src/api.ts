import type {
  Detail,
  Home,
  Job,
  Market,
  Mode,
  News,
  Saved,
  Status,
  Stock,
  Study,
  Horizon,
  Forward,
} from './types'

let token = ''
let handshake: Promise<string> | undefined
async function init() {
  if (!handshake) {
    handshake = request<{ token: string }>('session')
      .then((r) => (token = r.token))
      .finally(() => (handshake = undefined))
  }
  return handshake
}
async function request<T>(route: string, body?: object, signal?: AbortSignal, retry = true): Promise<T> {
  if (body && !token) await init()
  const headers: Record<string, string> = { 'X-Zhiheng': '1' }
  if (body) Object.assign(headers, { 'Content-Type': 'application/json', 'X-Session': token })
  let result: Response
  try {
    result = await fetch('/api/' + route, {
      headers,
      method: body ? 'POST' : 'GET',
      body: body ? JSON.stringify(body) : undefined,
      signal,
    })
  } catch (err) {
    if (signal?.aborted) throw err
    throw new Error('未能连接本机研究服务，请重新启动知衡投研')
  }
  if (result.status === 403 && body && retry) {
    token = ''
    return request<T>(route, body, signal, false)
  }
  const value = await result.json().catch(() => null)
  if (!result.ok || !value) throw new Error(value?.error || '读取失败，请稍后重试')
  return value as T
}
export const api = {
  home: () => request<Home>('home'),
  status: () => request<Status>('status'),
  search: (q: string, m: Market, signal?: AbortSignal) =>
    request<Stock[]>('search?m=' + m + '&q=' + encodeURIComponent(q), undefined, signal),
  stock: (m: Market, symbol: string, signal?: AbortSignal) =>
    request<Detail>('stock?m=' + m + '&symbol=' + encodeURIComponent(symbol), undefined, signal),
  stocks: (m: Market, signal?: AbortSignal) =>
    request<{ id: number; market: Market; items: Stock[] }>('stocks?m=' + m, undefined, signal),
  feed: (m: Market, signal?: AbortSignal) =>
    request<{ id: number; items: News[] }>('feed?m=' + m, undefined, signal),
  studies: (m: Market, signal?: AbortSignal) =>
    request<Record<Horizon, Study>>('study?m=' + m, undefined, signal),
  journal: () => request<Saved[]>('journal'),
  forward: (m: Market, h: Horizon, signal?: AbortSignal) =>
    request<Forward>('forward?m=' + m + '&h=' + h, undefined, signal),
  refresh: (market: Market | 'all', mode: Mode, symbol?: string) =>
    request<Job>('refresh', { market, mode, symbol }),
  cancel: () => request<Job>('cancel', {}),
  update: (action: 'holding' | 'settings' | 'watch' | 'save' | 'journal', payload: object) =>
    request<{ ok: boolean; revision: number }>(action, payload),
}
