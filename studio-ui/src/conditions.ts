/** Small local grammar. Conditions are data, never eval'd and never sent to an LLM. */
import { labels as technical } from './patterns'
import type { Market, Stock } from './types'

type Unit = 'ratio' | 'percent' | 'money' | 'price' | 'score' | 'multiple' | 'days' | 'number' | 'drawdown'
type Field = keyof Pick<
  Stock,
  | 'short'
  | 'long'
  | 'r5'
  | 'r20'
  | 'r63'
  | 'r1y'
  | 'change'
  | 'profitYoY'
  | 'salesYoY'
  | 'roe'
  | 'vol'
  | 'dd1y'
  | 'amount20'
  | 'amount'
  | 'cap'
  | 'price'
  | 'pe'
  | 'volRatio'
  | 'historyDays'
  | 'amplitude'
  | 'gap5'
  | 'gap20'
  | 'gap60'
  | 'newsCount'
>
type Definition = [Field, Unit, string, ...string[]]
const definitions: Definition[] = [
  ['short', 'score', '短期分', '短期评分', '短线分', '5日评分'],
  ['long', 'score', '长期分', '长期评分', '长线分', '中长期分', '63日评分'],
  ['change', 'percent', '当日涨跌', '涨幅', '涨跌幅', '今日涨幅', '当日涨幅'],
  ['r5', 'ratio', '5日涨跌', '5日涨幅', '5日涨跌幅', '5日收益率'],
  ['r20', 'ratio', '20日涨跌', '20日涨幅', '20日涨跌幅', '20日收益率'],
  ['r63', 'ratio', '63日涨跌', '63日涨幅', '63日涨跌幅', '63日收益率'],
  ['r1y', 'ratio', '1年涨跌', '1年涨幅', '一年涨幅'],
  ['profitYoY', 'percent', '净利同比', '净利润同比', '净利润增速', '净利润同比增长'],
  ['salesYoY', 'percent', '营收同比', '营收增速', '营收同比增长', '营业收入同比'],
  ['roe', 'percent', 'ROE', '净资产收益率'],
  ['vol', 'ratio', '年化波动', '年化波动率', '波动率'],
  ['dd1y', 'drawdown', '1年最大回撤幅度', '一年最大回撤', '1年最大回撤'],
  ['amount20', 'money', '20日成交额中位数', '20日成交中位', '20日成交额中位'],
  ['amount', 'money', '成交额', '当日成交额', '今日成交额'],
  ['cap', 'money', '市值', '总市值'],
  ['price', 'price', '收盘价', '股价', '价格'],
  ['pe', 'multiple', '正市盈率', '市盈率', 'PE'],
  ['volRatio', 'multiple', '量能倍数'],
  ['historyDays', 'days', '有效日数', '历史日线', '日线条数'],
  ['amplitude', 'ratio', '振幅', '当日振幅'],
  ['gap5', 'ratio', '距MA5', '距5日线'],
  ['gap20', 'ratio', '距MA20', '距20日线'],
  ['gap60', 'ratio', '距MA60', '距60日线'],
  ['newsCount', 'number', '新闻条数', '个股新闻条数'],
]
const aliases = new Map<string, Definition>()
for (const def of definitions) for (const name of def.slice(2)) aliases.set(name, def)
export const names = definitions.map((d) => d[2])
const currencies = { cn: '元', hk: '港元', us: '美元' }
const multipliers: Record<string, number> = { '': 1, 万: 1e4, 百万: 1e6, 千万: 1e7, 亿: 1e8, 万亿: 1e12 }
export type Clause = { raw: string; label: string; match: (stock: Stock) => boolean }
export type Conditions = { clauses: Clause[]; error: string }
const operators: Record<string, string> = {
  '>': '>',
  大于: '>',
  高于: '>',
  超过: '>',
  '<': '<',
  小于: '<',
  低于: '<',
  不足: '<',
  '>=': '≥',
  '≥': '≥',
  至少: '≥',
  不低于: '≥',
  不少于: '≥',
  大于等于: '≥',
  '<=': '≤',
  '≤': '≤',
  至多: '≤',
  不高于: '≤',
  不超过: '≤',
  小于等于: '≤',
  '=': '=',
  等于: '=',
}
function compare(x: number, op: string, y: number) {
  const eq = Math.abs(x - y) <= 1e-10
  if (op === '=') return eq
  if (eq) return op === '≤' || op === '≥'
  return op === '<' || op === '≤' ? x < y : x > y
}
const fixed: Record<string, Clause['match']> = {
  有新闻: (r) => (r.newsCount || 0) > 0,
  已查无匹配新闻: (r) => !!r.newsChecked && !r.newsIncomplete && !r.newsCount,
  有公告: (r) => !!r.lastNotice,
  有关联快讯: (r) => !!r.wireCount,
  已评分: (r) => r.short != null,
  未评分: (r) => r.short == null,
  净利润增长: (r) => (r.profitYoY ?? 0) > 0,
  营收增长: (r) => (r.salesYoY ?? 0) > 0,
  站上5日线: (r) => (r.gap5 ?? 0) > 0,
  站上20日线: (r) => (r.gap20 ?? 0) > 0,
  站上60日线: (r) => (r.gap60 ?? 0) > 0,
}
for (const [id, name] of Object.entries(technical)) {
  const match = (r: Stock) => !!r.patterns?.includes(id)
  fixed[name.replaceAll(' ', '')] = match
  if (id === 'maUp') fixed['均线金叉'] = match
  if (id === 'maDown') fixed['均线死叉'] = match
}
export const flags = [
  '有新闻',
  '有公告',
  '有关联快讯',
  '站上20日线',
  '未来30天有财报',
  ...Object.values(technical),
]

function compile(raw: string, m: Market): Clause {
  const part = raw
    .normalize('NFKC')
    .toUpperCase()
    .replace(/\s+/g, '')
    .replace(/−/g, '-')
    .replace(/^最近/, '近')
    .replace(
      /^(.+?)在?([+-]?\d+(?:\.\d+)?(?:%|倍|分|万|千万|百万|亿|万亿|亿元|元|亿港元|亿美元)?)以上$/,
      '$1≥$2',
    )
    .replace(
      /^(.+?)在?([+-]?\d+(?:\.\d+)?(?:%|倍|分|万|千万|百万|亿|万亿|亿元|元|亿港元|亿美元)?)以下$/,
      '$1≤$2',
    )
  if (Object.hasOwn(fixed, part)) {
    const label = part === '均线金叉' ? technical.maUp : part === '均线死叉' ? technical.maDown : part
    return { raw, label, match: fixed[part] }
  }
  const deadline =
    /^(?:未来|今后)?(\d{1,3})(?:天|日)(?:内)?(?:有)?(财报|业绩|会议|财报或会议|除权除息|解禁)$/.exec(part)
  if (deadline) {
    const n = Number(deadline[1])
    const k = deadline[2] === '除权除息' ? 'exDate' : deadline[2] === '解禁' ? 'unlockDate' : 'reportDate'
    if (!n || n > 90 || (k === 'unlockDate' && m !== 'cn')) throw Error('日程限 1 至 90 天，解禁仅限 A 股')
    const name = k === 'reportDate' ? '财报或会议' : deadline[2]
    return {
      raw,
      label: n + ' 天内有' + name,
      match: (r) => r[k] != null && r[k].days >= 0 && r[k].days <= n,
    }
  }
  const pair =
    /^(.+?)(>=|<=|[=<>≥≤]|不少于|不低于|不高于|不超过|小于等于|大于等于|至少|至多|超过|高于|低于|大于|小于|等于|不足)([+-]?\d+(?:\.\d+)?)([%A-Z\u4e00-\u9fff]*)$/.exec(
      part,
    )
  const def = pair && aliases.get(pair[1].replace(/^近(?=(?:5|20|63)日|1年|一年)/, ''))
  if (!pair || !def) throw Error('无法识别「' + raw + '」，请用逗号分隔，或从下方示例选择')
  const [, , cmp, digits, unit] = pair
  const [key, kind, title] = def
  let value = Number(digits)
  const op = operators[cmp]
  let display = String(value)
  if (!Number.isFinite(value) || Math.abs(value) > 1e14) throw Error('请核对「' + raw + '」的数值')
  if (kind === 'money' || kind === 'price') {
    const [scale, ccy] = [
      unit.replace(/(?:人民币|港元|美元|元|CNY|HKD|USD)$/, ''),
      { cn: 'CNY', us: 'USD', hk: 'HKD' }[m],
    ]
    const suffix = unit.slice(scale.length)
    if (
      !Object.hasOwn(multipliers, scale) ||
      value < 0 ||
      (kind === 'price' && scale) ||
      (kind === 'money' && !unit) ||
      ![currencies[m], ccy, '', ...(m === 'cn' ? ['人民币'] : [])].includes(suffix)
    )
      throw Error(title + '按当前市场货币填写，例如 ' + (kind === 'money' ? '5亿' : '20') + currencies[m])
    value *= multipliers[scale]
    display += scale + currencies[m]
  } else if (kind === 'ratio' || kind === 'percent' || kind === 'drawdown') {
    if ((unit && unit !== '%') || (kind === 'drawdown' && value < 0))
      throw Error(title + '请用百分数' + (kind === 'drawdown' ? '的正值表示回撤幅度' : ''))
    display += '%'
    if (kind !== 'percent') value /= 100
  } else {
    const tail = kind === 'score' ? '分' : kind === 'multiple' ? '倍' : kind === 'number' ? '条' : '日'
    if (
      value < 0 ||
      (kind === 'score' && (value > 100 || (op === '>' && value === 100) || (op === '<' && value === 0))) ||
      (unit && unit !== tail) ||
      (['number', 'days'].includes(kind) && !Number.isInteger(value))
    )
      throw Error('请核对「' + raw + '」的数值和单位')
    display += tail
  }
  return {
    raw,
    label: title + ' ' + op + ' ' + display,
    match: (r) => {
      const n = key === 'newsCount' && r.newsChecked && !r.newsIncomplete ? r.newsCount || 0 : r[key]
      if (n == null || !Number.isFinite(n) || (key === 'pe' && n <= 0)) return false
      return compare(kind === 'drawdown' ? Math.abs(n) : n, op, value)
    },
  }
}

export function parseConditions(text: string, m: Market): Conditions {
  if (!text.trim()) return { clauses: [], error: '' }
  try {
    const pieces = text.split(/[,，、;；\n]|并且|且|同时/g).map((s) => s.trim())
    if (text.length > 120 || pieces.length > 8) throw Error('最多 8 项条件、120 字')
    if (pieces.includes('')) throw Error('分隔符之间需要完整条件')
    return { clauses: pieces.map((p) => compile(p, m)), error: '' }
  } catch (e) {
    return { clauses: [], error: e instanceof Error ? e.message : '请核对条件' }
  }
}
export function applyConditions(stocks: Stock[], rule: Conditions) {
  let rows = rule.error ? [] : stocks
  const trail = rule.clauses.map((clause) => {
    rows = rows.filter(clause.match)
    return { label: clause.label, remaining: rows.length }
  })
  return { rows, trail }
}
