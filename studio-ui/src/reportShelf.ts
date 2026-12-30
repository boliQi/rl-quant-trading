import type { Market, Horizon } from './types'

export const topics = {
  overview: '总览',
  signal: '推荐效果',
  risk: '组合风险',
  data: '数据核对',
}
export type Topic = keyof typeof topics
export type Operation = 'verify' | 'open' | 'folder'
export type LocalFile = {
  state: 'present' | 'verified' | 'changed' | 'missing' | 'unavailable'
  size: number
}
export type FilePair = { page: LocalFile; bundle: LocalFile | null }
export type ReportResult = FilePair | { opened: true }
export type LocalReport = FilePair & {
  id: string
  file: string
  day: string
  title: string
  question: string
  finding: string
  limit: string
  topic: Topic
  stage: 'snapshot' | 'interim'
  markets: Market[]
  periods: Horizon[]
}
export type Shelf = {
  reports: LocalReport[]
  canOpen: boolean
}

export function fileLabel(file: LocalFile) {
  const state = {
    present: '待核验',
    verified: '核验相符',
    changed: '文件有变',
    missing: '未找到',
    unavailable: '不可用',
  }
  if (file.state !== 'present' && file.state !== 'verified') return state[file.state]
  const size =
    file.size < 1024 ** 2 ? Math.ceil(file.size / 1024) + ' KB' : (file.size / 1024 ** 2).toFixed(1) + ' MB'
  return size + ' · ' + state[file.state]
}
export function available(file: LocalFile) {
  return file.state === 'present' || file.state === 'verified'
}
