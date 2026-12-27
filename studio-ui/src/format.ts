import type { Horizon, Market, News, Num, Page } from './types'

export const markets: Market[] = ['cn', 'hk', 'us']
export const labels: Record<Market, string> = { cn: 'A 股', hk: '港股', us: '美股' }
export const regions = { cn: '上海 / 深圳 / 北京', hk: '香港', us: '美国' }
export const benchmarks = { cn: '沪深 300', hk: '恒生指数', us: '标普 500' }
export const currencies = { cn: 'CNY', hk: 'HKD', us: 'USD' }
export const zones = { cn: 'Asia/Shanghai', hk: 'Asia/Hong_Kong', us: 'America/New_York' }
export const pages: Record<Page, string> = {
  home: '研究概览',
  terminal: '行情中心',
  book: '三地计划',
  screener: '股票筛选',
  watch: '我的自选',
  journal: '计划复盘',
  compare: '个股对比',
  industry: '行业观察',
  events: '信息追踪',
  validation: '历史验证',
  replay: '历史回放',
  sources: '数据中心',
  settings: '偏好设置',
}
export const parts: Record<string, string> = {
  price: '量价信号',
  quality: '盈利质量',
  growth: '成长性',
  value: '相对估值',
  industry: '行业强度',
  resilience: '波动控制',
}
export const names = {
  rule: '量价规则',
  blend: '模型融合',
  rolling: '滚动回归',
  momentum: '20 日动量',
  index: '市场基准',
}
export const newsNames = { policy: '机构发布', news: '新闻', filing: '公告', wire: '关联快讯' }
export const horizonName = (h: Horizon | number) => (Number(h) === 5 ? '短期' : '长期')
export function num(x: Num | undefined, places = 2, sign = false): string {
  if (x != null && Math.abs(x) < 0.5 * 10 ** -places) x = 0
  return x == null || !Number.isFinite(x)
    ? '—'
    : (sign && x > 0 ? '+' : '') +
        x.toLocaleString('en-US', {
          minimumFractionDigits: places,
          maximumFractionDigits: places,
        })
}
export function pct(x: Num | undefined, places = 2, raw = false, sign = true) {
  return x == null || !Number.isFinite(x) ? '—' : num(raw ? x : x * 100, places, sign) + '%'
}
export function price(x: Num | undefined, m?: Market) {
  return num(
    x,
    m === 'hk' && x != null && (x < 10 || Math.abs(Math.round(x * 100) - x * 100) > 0.001) ? 3 : 2,
  )
}
export function amount(x: Num | undefined, precision = 1) {
  if (x == null) return '—'
  const a = Math.abs(x)
  if (a >= 1e12) return num(x / 1e12, precision) + ' 万亿'
  if (a >= 1e8) return num(x / 1e8, precision) + ' 亿'
  if (a >= 1e4) return num(x / 1e4, precision) + ' 万'
  return num(x, 0)
}
export function tone(n: Num | undefined) {
  return !n ? 'muted' : n > 0 ? 'up' : 'down'
}
export function shortDate(s?: string | null, divider = '/') {
  return s ? s.slice(5, 10).replace('-', divider) : '—'
}
export function planDate(s?: string | null, asOf?: string | null) {
  if (!s) return '—'
  return asOf && s.slice(0, 4) === asOf.slice(0, 4) ? shortDate(s) : s.slice(0, 10).replaceAll('-', '/')
}
export function dt(s?: string | null, full = false, tz = 'Asia/Shanghai') {
  if (!s) return '—'
  const time = new Date(s)
  if (!Number.isFinite(time.getTime())) return '—'
  const v = new Intl.DateTimeFormat('sv-SE', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(time)
  return full ? v : v.slice(5)
}
export function eventTime(n: News) {
  return n.precision === 'date' ? n.day : dt(n.published, true)
}
export function clock(s: Date, timezone = 'Asia/Shanghai') {
  return s.toLocaleTimeString('zh-CN', {
    timeZone: timezone,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
  })
}
export function code(s: string) {
  return s.endsWith('.HK') || /\.(SH|SZ|BJ)$/.test(s) ? s.split('.')[0] : s
}
export const labelKey = (m: string, s: string) => m + '|' + s
export function safeLink(url?: string) {
  if (!url) return undefined
  try {
    const u = new URL(url)
    return ['http:', 'https:'].includes(u.protocol) && !u.username && !u.password ? u.href : undefined
  } catch {
    return undefined
  }
}
