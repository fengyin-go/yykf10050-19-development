import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult, ClaimCandidate, ClaimResult, ClaimSelection, ClaimSummary,
  EntryRow, OverviewResult, PageResult,
} from '@/data/types'

export { moduleMeta }

const PAGE_SIZE = 50

/** 拉取一个模块的列表（按页读全，保持原有行为）。 */
export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
  options: { page?: number; size?: number } = {},
): Promise<PageResult & { items: EntryRow[] }> {
  if (options.page || options.size) {
    return await fetchPage(key, filters, options.page ?? 1, options.size ?? 20)
  }
  const query = new URLSearchParams(filters)
  query.set('size', String(PAGE_SIZE))
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function fetchPage(
  key: string,
  filters: Record<string, string> = {},
  page = 1,
  size = PAGE_SIZE,
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('page', String(page))
  query.set('size', String(size))
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return (await response.json()) as PageResult
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- 复核领取 ----

export async function listClaimCandidates(
  filters: Record<string, string> = {},
  page = 1,
  size = PAGE_SIZE,
): Promise<PageResult & { items: ClaimCandidate[] }> {
  const query = new URLSearchParams(filters)
  query.set('page', String(page))
  query.set('size', String(size))
  const response = await request(`/api/review_claim/candidates?${query}`)
  if (!response.ok) throw new Error('复核候选读取失败')
  return (await response.json()) as PageResult & { items: ClaimCandidate[] }
}

export async function loadClaimSummary(
  filters: Record<string, string> = {},
): Promise<ClaimSummary> {
  const query = new URLSearchParams(filters)
  const response = await request(`/api/review_claim/candidates/summary?${query}`)
  if (!response.ok) throw new Error('复核候选统计读取失败')
  return (await response.json()) as ClaimSummary
}

export async function submitClaim(payload: {
  items: ClaimSelection[]
  operator: string
  remark?: string
  scope?: string
}): Promise<ClaimResult> {
  const response = await request('/api/review_claim/claims', {
    method: 'POST',
    body: JSON.stringify({
      values: {
        items: payload.items,
        经办人: payload.operator,
        复核意见: payload.remark ?? '',
        复核范围: payload.scope ?? '',
      },
    }),
  })
  return (await response.json()) as ClaimResult
}

export async function runClaimAction(
  claimId: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ClaimResult> {
  const response = await request(`/api/review_claim/claims/${claimId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return (await response.json()) as ClaimResult
}
