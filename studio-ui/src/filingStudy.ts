import type { Market } from './types'
export type Span = '1' | '5' | '20' | '63'
export type FilingScope = 'all' | 'single'
export interface FilingGroup {
  counts: Record<'base' | 'missing' | 'jump' | 'pending' | 'ok', number>
  multiple: number
  summary: {
    days: number
    count: number
    first?: string
    last?: string
    median?: number
    excess?: number
    positive?: number
    beat?: number
    low?: number
    high?: number
  }
  daily: [string, number, number, number][]
}
interface FilingStudy {
  market: Market
  asOf: string
  benchmark: string
  created: string
  from: string
  to: string
  minimum: number
  stats: Record<
    | 'headers'
    | 'kept'
    | 'days'
    | 'windows'
    | 'late'
    | 'available'
    | 'multiple'
    | 'noListing'
    | 'symbols'
    | 'matched'
    | 'incomplete'
    | 'missing'
    | 'partial'
    | 'identity'
    | 'unlisted'
    | 'time'
    | 'outside'
    | 'unsupported',
    number
  >
  results: Record<Span, Record<string, Record<FilingScope, FilingGroup>>>
}
export interface FilingStudyResponse {
  id: number
  stale: boolean
  report: FilingStudy | null
}
