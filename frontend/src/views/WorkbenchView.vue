<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
        <p v-if="meta.claimNote" class="claim-note">{{ meta.claimNote }}</p>
      </div>
      <div class="page-actions">
        <button
          v-if="meta.claimable"
          class="btn primary"
          data-testid="open-claim"
          type="button"
          :disabled="!selectedCount || claiming"
          @click="openClaim"
        >
          带入复核办理（已选 {{ selectedCount }} 条）
        </button>
        <button v-if="!meta.claimable && !meta.claimRecords" class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <div v-if="queued" class="queue-row">
      <button
        v-for="queue in queues"
        :key="queue.value"
        class="queue-chip"
        :class="{ active: activeQueue === queue.value }"
        :data-testid="`queue-${queue.value}`"
        type="button"
        @click="switchQueue(queue.value)"
      >
        <span>{{ queue.label }}</span>
        <strong>{{ queue.count }}</strong>
      </button>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="applyFilters">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <select v-if="selectOptions(field)" v-model="filters[field]" :data-testid="`filter-${field}`">
          <option value="">全部</option>
          <option v-for="option in selectOptions(field)" :key="option" :value="option">{{ option }}</option>
        </select>
        <input
          v-else
          v-model="filters[field]"
          :data-testid="`filter-${field}`"
          :placeholder="`按${field}检索`"
        />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-if="selectable" class="select-col">
            <input
              type="checkbox"
              data-testid="select-page"
              :checked="pageAllSelected"
              @change="togglePage"
            />
          </th>
          <th v-for="column in displayFields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="String(row.id)"
          :data-testid="`row-${row.id}`"
          :data-status="String(row.status)"
          :data-kind="String(row.kind ?? '')"
          :data-claim="String(row['领取状态'] ?? '')"
        >
          <td v-if="selectable" class="select-col">
            <input
              type="checkbox"
              :data-testid="`select-${row.id}`"
              :checked="isSelected(row)"
              :disabled="!rowSelectable(row)"
              @change="toggleRow(row)"
            />
          </td>
          <td v-for="column in displayFields" :key="column">
            <span v-if="column === '领取状态'" class="claim-badge" :data-claim-state="String(row[column] ?? '')">
              {{ row[column] ?? '—' }}
            </span>
            <span v-else>{{ row[column] ?? '—' }}</span>
          </td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in actionList"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runRowAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="displayFields.length + (selectable ? 3 : 2)" class="empty-state">
            当前筛选下没有{{ meta.name }}记录，可换个复核范围再查
          </td>
        </tr>
      </tbody>
    </table></div>

    <div class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录 · 第 {{ page }} / {{ pageCount }} 页</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </div>

    <div class="pager">
      <button class="btn" data-testid="prev-page" type="button" :disabled="page <= 1" @click="goPage(page - 1)">上一页</button>
      <span data-testid="page-indicator">第 {{ page }} 页，共 {{ total }} 条</span>
      <button class="btn" data-testid="next-page" type="button" :disabled="page >= pageCount" @click="goPage(page + 1)">下一页</button>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showClaim" class="modal-backdrop" data-testid="claim-modal">
      <form class="modal" @submit.prevent="confirmClaim">
        <h3>把选中范围带入复核办理</h3>
        <p class="page-desc">下列定位将原样写入复核单，不会在办理时改换合同或评估依据。</p>
        <ul class="claim-selection" data-testid="claim-selection">
          <li v-for="item in selectedRows" :key="String(item.评估编号)" :data-testid="`claim-item-${item.评估编号}`">
            {{ item.kind }} · 合同 {{ item.合同编号 }} · 条款 {{ item.条款编号 }} · 评估 {{ item.评估编号 }}
          </li>
        </ul>
        <label class="create-field">
          <span>经办人</span>
          <select v-model="claimOperator" data-testid="claim-operator" required>
            <option v-for="person in reviewers" :key="person" :value="person">{{ person }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>复核意见</span>
          <input v-model="claimRemark" data-testid="claim-remark" placeholder="复核意见" />
        </label>
        <p v-if="claimMessage" class="claim-message" data-testid="claim-message">{{ claimMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showClaim = false">取消</button>
          <button class="btn primary" data-testid="submit-claim" type="submit" :disabled="claiming">
            {{ claiming ? '提交中…' : '确认领取' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showHandoff" class="modal-backdrop" data-testid="handoff-modal">
      <form class="modal" @submit.prevent="confirmHandoff">
        <h3>交签字</h3>
        <p class="page-desc">候选实际可交给：{{ handoffSigners.join('、') || '暂无可交签字人' }}</p>
        <label class="create-field">
          <span>签字人</span>
          <select v-model="handoffSigner" data-testid="handoff-signer" required>
            <option v-for="person in handoffSigners" :key="person" :value="person">{{ person }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>或手填签字人（会校验确认资格）</span>
          <input v-model="handoffSigner" data-testid="handoff-signer-input" placeholder="签字人姓名" />
        </label>
        <p v-if="handoffMessage" class="claim-message" data-testid="handoff-message">{{ handoffMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showHandoff = false">取消</button>
          <button class="btn primary" data-testid="submit-handoff" type="submit" :disabled="handing">
            {{ handing ? '提交中…' : '确认交签字' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  fetchPage,
  loadClaimSummary,
  moduleMeta,
  runAction as applyAction,
  runClaimAction,
  submitClaim,
} from '@/api/backend-service'
import type { ClaimCandidate, ClaimSelection, EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const isClaimReview = computed(() => Boolean(meta.claimRecords))
const queued = computed(() => Boolean(meta.queues))
const selectable = computed(() => Boolean(meta.claimable))

const rows = ref<EntryRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const appliedFilters = ref<Record<string, string>>({})
const filterFields = computed(() =>
  meta.filters?.length ? meta.filters : meta.fields.slice(0, 3),
)
const displayFields = computed(() => meta.fields)
const actionList = computed(() => {
  if (isClaimReview.value) return meta.actions
  // 人工复核候选的 id 是评估依据编号，不能拿它去改复核记录，故不在候选行上挂动作。
  if (meta.key === 'review') return []
  return meta.actions
})

const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const selected = ref<Map<number, EntryRow>>(new Map())
const selectedCount = computed(() => selected.value.size)
const selectedRows = computed(() => Array.from(selected.value.values()))

const showClaim = ref(false)
const claiming = ref(false)
const claimOperator = ref('')
const claimRemark = ref('')
const claimMessage = ref('')
const reviewers = ref<string[]>([])

const showHandoff = ref(false)
const handing = ref(false)
const handoffSigners = ref<string[]>([])
const handoffSigner = ref('')
const handoffMessage = ref('')
const handoffClaimId = ref<number | null>(null)

const activeQueue = ref('')
const queueCounts = ref<Record<string, number>>({ total: 0, 等候领用: 0, 已经领用: 0 })
const queues = computed(() => [
  { label: meta.claimRecords ? '全部领取' : '全部候选', value: '', count: queueCounts.value.total ?? total.value },
  { label: meta.claimRecords ? '等候办理' : '等候领用', value: '等候领用', count: queueCounts.value['等候领用'] ?? 0 },
  { label: meta.claimRecords ? '已领用' : '已经领用', value: '已经领用', count: queueCounts.value['已经领用'] ?? 0 },
])

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
const pageAllSelected = computed(() =>
  rows.value.length > 0 && rows.value.every((row) => rowSelectable(row) && isSelected(row)),
)

function selectOptions(field: string): string[] | null {
  if (field === '风险等级') return ['高', '中', '低']
  if (field === '确认状态') return ['未确认', '已确认']
  if (field === '领取状态') return ['等候领用', '已经领用']
  if (field === '办理紧急程度') return ['紧急', '普通', '缓办']
  return null
}

function rowSelectable(row: EntryRow): boolean {
  if (isClaimReview.value) return false
  if (row['领取状态'] && row['领取状态'] !== '等候领用') return false
  if (row.status === '已确认' && meta.key === 'risk_result') return false
  return true
}

function isSelected(row: EntryRow): boolean {
  return selected.value.has(Number(row.id))
}

function toggleRow(row: EntryRow) {
  if (!rowSelectable(row)) return
  const key = Number(row.id)
  const next = new Map(selected.value)
  if (next.has(key)) next.delete(key)
  else next.set(key, { ...row })
  selected.value = next
}

function togglePage() {
  const next = new Map(selected.value)
  if (pageAllSelected.value) {
    for (const row of rows.value) next.delete(Number(row.id))
  } else {
    for (const row of rows.value) {
      if (rowSelectable(row)) next.set(Number(row.id), { ...row })
    }
  }
  selected.value = next
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, appliedFilters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runRowAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  if (action === '交签字') {
    handoffClaimId.value = Number(row.id)
    handoffSigners.value = Array.isArray(row['可签字人'])
      ? (row['可签字人'] as string[])
      : reviewers.value.filter((name) => name !== row['经办人'])
    handoffSigner.value = handoffSigners.value[0] ?? ''
    handoffMessage.value = ''
    showHandoff.value = true
    return
  }
  try {
    const result = isClaimReview.value
      ? await runClaimAction(Number(row.id), action, {})
      : await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function confirmHandoff() {
  if (handoffClaimId.value === null) return
  handing.value = true
  handoffMessage.value = ''
  try {
    const result = await runClaimAction(handoffClaimId.value, '交签字', { 签字人: handoffSigner.value })
    handoffMessage.value = result.message
    if (result.ok) showHandoff.value = false
    await reload()
  } catch (error) {
    handoffMessage.value = error instanceof Error ? error.message : '交签字失败'
  } finally {
    handing.value = false
  }
}

function openClaim() {
  claimMessage.value = ''
  claimRemark.value = ''
  showClaim.value = true
}

function toSelection(row: EntryRow): ClaimSelection {
  return {
    合同编号: String(row['合同编号'] ?? ''),
    条款编号: String(row['条款编号'] ?? ''),
    评估编号: String(row['评估编号'] ?? row['评估依据'] ?? ''),
  }
}

async function confirmClaim() {
  claiming.value = true
  claimMessage.value = ''
  try {
    const result = await submitClaim({
      items: selectedRows.value.map(toSelection),
      operator: claimOperator.value,
      remark: claimRemark.value,
      scope: appliedFilters.value['复核范围'] ?? '',
    })
    claimMessage.value = result.message
    if (result.ok) {
      selected.value = new Map()
      showClaim.value = false
    }
    await reload()
  } catch (error) {
    claimMessage.value = error instanceof Error ? error.message : '复核领取失败'
  } finally {
    claiming.value = false
  }
}

function resetFilters() {
  filters.value = {}
  appliedFilters.value = {}
  activeQueue.value = ''
  selected.value = new Map()
  void goPage(1)
}

function applyFilters() {
  // 查询只改已生效条件，避免输入过程中把翻页后的候选定位换掉
  appliedFilters.value = Object.fromEntries(
    Object.entries(filters.value).filter(([, value]) => value),
  )
  void goPage(1)
}

async function switchQueue(value: string) {
  activeQueue.value = value
  await goPage(1)
}

function goPage(target: number) {
  page.value = Math.min(Math.max(1, target), pageCount.value)
  return reload()
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    if (queued.value) {
      await loadCandidatePage(current)
      return
    }
    const payload = await fetchPage(meta.key, appliedFilters.value, page.value, pageSize.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

async function loadCandidatePage(current: number) {
  // 风险评估 / 人工复核页展示同一份评估依据候选；领取记录页按领取单据查询。
  const claimFilters: Record<string, string> = { ...appliedFilters.value }
  if (meta.claimRecords) {
    if (activeQueue.value) claimFilters['状态'] = activeQueue.value
  } else if (activeQueue.value) {
    claimFilters['领取状态'] = activeQueue.value
  }
  const payload = await fetchPage(
    meta.claimRecords ? 'review_claim/claims' : 'review_claim/candidates',
    claimFilters,
    page.value,
    pageSize.value,
  )
  if (current !== requestNumber) return
  rows.value = payload.items
  total.value = payload.total
  const summary = await loadClaimSummary({ ...appliedFilters.value })
  queueCounts.value = { total: summary.total, 等候领用: summary['等候领用'], 已经领用: summary['已经领用'] }
}

async function loadReviewers() {
  const payload = await fetchPage('reviewer', {}, 1, 200)
  reviewers.value = (payload.items as unknown as ClaimCandidate[])
    .filter((item) => item['确认资格'] === '已取得确认资格')
    .map((item) => String(item['姓名']))
  if (!claimOperator.value) claimOperator.value = reviewers.value[0] ?? ''
}

onMounted(async () => {
  await Promise.all([loadReviewers(), reload()])
})

// 翻页和筛选都不会清空已选范围：先前选中的条款照样带入复核办理。
</script>
