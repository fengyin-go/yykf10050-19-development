/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  kind?: string
  领取状态?: string
  [field: string]: string | number | boolean | string[] | null | undefined
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 额外的查询筛选字段（如「办理紧急程度」「复核范围」），不占用展示列。 */
  filters?: string[]
  /** 是否可选行并带入复核领取。 */
  claimable?: boolean
  /** 复核领取的专用页签说明。 */
  claimNote?: string
  /** 在候选队列上增加「等候领用 / 已经领用」两栏。 */
  queues?: boolean
  /** 该模块是复核领取记录页，操作直接走领取办理接口。 */
  claimRecords?: boolean
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | Record<string, unknown> | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 复核领取候选（评估依据）与领取记录。 */
export type ClaimCandidate = {
  id: number
  kind: string
  合同编号: string
  条款编号: string
  评估编号: string
  风险等级: string
  风险证据?: string
  办理紧急程度: string
  确认状态: string
  复核范围: string
  领取状态: string
  等待领用: boolean
  领取编号?: string | null
  经办人?: string | null
  签字人?: string | null
  可签字人?: string[]
  [field: string]: unknown
}

export type ClaimSummary = {
  total: number
  等候领用: number
  已经领用: number
}

export type ClaimResult = {
  ok: boolean
  message: string
  entry?: Record<string, unknown> | null
}

/** 带入复核办理的选中范围。 */
export type ClaimSelection = {
  合同编号: string
  条款编号: string
  评估编号: string
}
