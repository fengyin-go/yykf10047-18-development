<template>
  <section class="page" data-module="reagent-check">
    <header class="page-head">
      <div>
        <h2>试剂批次对照单</h2>
        <p class="page-desc">
          交接原表导入后生成批次对照登记；同一批次出现两种有效期时并列保留并开核验记录，
          标定人员按瓶身登记办理领用，确认时写明实际采用的交接证据。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-import" type="button" @click="importOpen = true">
          导入交接原表
        </button>
        <button class="btn" type="button" @click="reloadAll">刷新对照单</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">对照来源</span>
        <strong class="stat-value">{{ sources.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">登记行</span>
        <strong class="stat-value">{{ entries.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">冲突批次核验</span>
        <strong class="stat-value" :class="{ 'conflict-num': checks.length }">{{ checks.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待确认领用</span>
        <strong class="stat-value" :class="{ 'conflict-num': pendingClaims.length }">{{ pendingClaims.length }}</strong>
      </article>
    </div>

    <nav class="tab-bar" data-testid="tab-bar">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === tab.key }"
        :data-testid="`tab-${tab.key}`"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </nav>

    <p v-if="notice" class="notice-text" data-testid="notice">{{ notice }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="error">{{ errorMessage }}</p>

    <!-- 对照登记行 -->
    <div v-if="activeTab === 'entry'" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="col in entryColumns" :key="col">{{ col }}</th>
            <th>冲突</th>
            <th>当前状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in entries" :key="String(row.id)" :data-testid="`entry-row-${row.id}`">
            <td v-for="col in entryColumns" :key="col">{{ row[col] ?? '—' }}</td>
            <td>
              <span v-if="row.有效期冲突" class="badge conflict">有效期冲突</span>
              <span v-else class="badge">正常</span>
            </td>
            <td>{{ row.状态 }}</td>
            <td class="row-actions">
              <button
                v-if="row.状态 === '可领取'"
                class="link"
                type="button"
                :data-testid="`claim-${row.id}`"
                @click="openClaim(row)"
              >
                按瓶身领取
              </button>
              <span v-else class="muted">不可领取</span>
            </td>
          </tr>
          <tr v-if="!entries.length">
            <td :colspan="entryColumns.length + 3" class="empty-state">暂无对照登记，请先导入交接原表</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 标定领用清单 -->
    <div v-if="activeTab === 'claim'" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="col in claimColumns" :key="col">{{ col }}</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in claims" :key="String(row.id)" :data-testid="`claim-row-${row.id}`">
            <td v-for="col in claimColumns" :key="col">{{ row[col] ?? '—' }}</td>
            <td>
              <span class="badge" :class="{ conflict: row.核验编号 }">{{ row.状态 }}</span>
            </td>
            <td class="row-actions">
              <button
                v-if="row.状态 === '待确认'"
                class="link"
                type="button"
                :data-testid="`confirm-${row.id}`"
                @click="openConfirm(row)"
              >
                提交确认
              </button>
              <button
                v-if="row.状态 === '已退回'"
                class="link"
                type="button"
                :data-testid="`supplement-${row.id}`"
                @click="openSupplement(row)"
              >
                补证重办
              </button>
              <button
                v-if="row.状态 !== '已退回'"
                class="link danger-link"
                type="button"
                :data-testid="`return-${row.id}`"
                @click="openReturn(row)"
              >
                退回补证
              </button>
              <button class="link" type="button" :data-testid="`detail-${row.id}`" @click="detailRow = row">
                采用依据
              </button>
            </td>
          </tr>
          <tr v-if="!claims.length">
            <td :colspan="claimColumns.length + 2" class="empty-state">暂无标定领用记录</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 批次核验记录 -->
    <div v-if="activeTab === 'check'">
      <div v-for="check in checks" :key="String(check.id)" class="check-card" :data-testid="`check-card-${check.id}`">
        <div class="check-head">
          <strong>{{ check.核验编号 }}｜{{ check.试剂名称 }}｜批次 {{ check.批次编号 }}</strong>
          <span class="badge conflict" data-testid="check-status">{{ check.状态 }}</span>
        </div>
        <p class="muted">{{ check.冲突说明 }}</p>
        <table class="data-table inner-table">
          <thead>
            <tr>
              <th v-for="col in evidenceColumns" :key="col">{{ col }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(item, index) in check.登记对照" :key="index">
              <td v-for="col in evidenceColumns" :key="col">{{ item[col] ?? '—' }}</td>
            </tr>
          </tbody>
        </table>
        <div class="page-actions">
          <button class="btn" type="button" :data-testid="`review-${check.id}`" @click="openReview(check)">
            登记核验结论
          </button>
        </div>
        <ul v-if="asArray(check.处理记录).length" class="history-list">
          <li v-for="(log, index) in asArray(check.处理记录)" :key="index">
            {{ log.时间 }}：{{ log.核验结论 ?? (`采用 ${log.采用来源编号} 原表行 ${log.采用原表行号}（有效期 ${log.有效期限}）${log.备注 ?? ''}`) }}
          </li>
        </ul>
      </div>
      <p v-if="!checks.length" class="empty-state">暂无有效期冲突核验记录</p>
    </div>

    <!-- 对照来源 -->
    <div v-if="activeTab === 'source'" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="col in sourceColumns" :key="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in sources" :key="String(row.id)" :data-testid="`source-row-${row.id}`">
            <td v-for="col in sourceColumns" :key="col">{{ row[col] ?? '—' }}</td>
          </tr>
          <tr v-if="!sources.length">
            <td :colspan="sourceColumns.length" class="empty-state">暂无导入来源</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 导入弹窗 -->
    <div v-if="importOpen" class="modal-backdrop" data-testid="import-modal">
      <form class="modal" @submit.prevent="submitImport">
        <h3>导入交接原表（CSV）</h3>
        <p class="muted">
          必需列：{{ SHEET_COLUMNS.join('、') }}。同一原表上传两次只生成一个来源；
          同号且登记一致的行重复导入只记一次。
        </p>
        <label class="create-field">
          <span>原表文件名</span>
          <input v-model="importFilename" data-testid="import-filename" required />
        </label>
        <label class="create-field">
          <span>选择 CSV 文件</span>
          <input type="file" accept=".csv,text/csv" data-testid="import-file" @change="onFilePick" />
        </label>
        <label class="create-field">
          <span>或粘贴 CSV 文本（含表头）</span>
          <textarea v-model="importText" rows="6" data-testid="import-text"></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="importOpen = false">取消</button>
          <button class="btn primary" data-testid="import-submit" type="submit" :disabled="importing">
            {{ importing ? '导入中…' : '开始导入' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 领取弹窗 -->
    <div v-if="claimTarget" class="modal-backdrop" data-testid="claim-modal">
      <form class="modal" @submit.prevent="submitClaim">
        <h3>按瓶身登记领取</h3>
        <p class="muted">
          {{ claimTarget.试剂名称 }}｜批次 {{ claimTarget.批次编号 }}｜瓶身号 {{ claimTarget.瓶身号 }}
          ｜有效期 {{ claimTarget.有效期限 }}
        </p>
        <p v-if="claimTarget.有效期冲突" class="conflict-text">
          该批次存在两种有效期，领取后须在核验记录中写明实际采用的交接证据才能确认。
        </p>
        <label class="create-field">
          <span>领取人</span>
          <input v-model="claimForm.receiver" data-testid="claim-receiver" required />
        </label>
        <label class="create-field">
          <span>用量</span>
          <input v-model="claimForm.usage" data-testid="claim-usage" placeholder="如 100mL" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="claimTarget = null">取消</button>
          <button class="btn primary" data-testid="claim-submit" type="submit">确认领取</button>
        </div>
      </form>
    </div>

    <!-- 确认弹窗（冲突时强制采用依据） -->
    <div v-if="confirmTarget" class="modal-backdrop" data-testid="confirm-modal">
      <form class="modal" @submit.prevent="submitConfirm">
        <h3>确认领用 {{ confirmTarget.领用编号 }}</h3>
        <p class="muted">
          批次 {{ confirmTarget.批次编号 }}｜瓶身号 {{ confirmTarget.瓶身号 }}｜有效期
          {{ confirmTarget.有效期限 }}
        </p>
        <div v-if="confirmTarget.核验编号" class="conflict-box">
          <strong>有效期冲突（{{ confirmTarget.核验编号 }}）：不能静默选用任一有效期，</strong>
          须写明本次实际采用的交接证据（来源编号或原表行号），且必须与本领用瓶身登记一致。
          <ul v-if="evidenceHint.length" class="history-list">
            <li v-for="item in evidenceHint" :key="item.对照行编号">
              {{ item.对照行编号 }}｜来源 {{ item.来源编号 }}｜原表行 {{ item.原表行号 }}｜
              {{ item.交接班次 }}｜有效期 {{ item.有效期限 }}
            </li>
          </ul>
        </div>
        <label class="create-field">
          <span>采用依据（来源编号 / 原表行号）{{ confirmTarget.核验编号 ? '（必填）' : '' }}</span>
          <input v-model="confirmForm.evidence" data-testid="confirm-evidence" :required="Boolean(confirmTarget.核验编号)" />
        </label>
        <label class="create-field">
          <span>确认备注</span>
          <input v-model="confirmForm.remark" data-testid="confirm-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="confirmTarget = null">取消</button>
          <button class="btn primary" data-testid="confirm-submit" type="submit">提交确认</button>
        </div>
      </form>
    </div>

    <!-- 退回补证弹窗 -->
    <div v-if="returnTarget" class="modal-backdrop" data-testid="return-modal">
      <form class="modal" @submit.prevent="submitReturn">
        <h3>退回补证 {{ returnTarget.领用编号 }}</h3>
        <p class="muted">系统将按原领件资料留痕，前次确认日期、用量与采用依据仍可回查。</p>
        <label class="create-field">
          <span>退回 / 补证原因（必填）</span>
          <textarea v-model="returnReason" rows="4" data-testid="return-reason" required></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="returnTarget = null">取消</button>
          <button class="btn primary" data-testid="return-submit" type="submit">确认退回</button>
        </div>
      </form>
    </div>

    <!-- 补证重办弹窗 -->
    <div v-if="supplementTarget" class="modal-backdrop" data-testid="supplement-modal">
      <form class="modal" @submit.prevent="submitSupplement">
        <h3>补证重办 {{ supplementTarget.领用编号 }}</h3>
        <p class="muted">
          按原领件资料补证后重新办理：瓶身号 {{ supplementTarget.瓶身号 }}、批次
          {{ supplementTarget.批次编号 }} 与有效期 {{ supplementTarget.有效期限 }} 保持不变，
          前次确认日期、用量与退回留痕可回查，重办后须再次确认采用依据。
        </p>
        <label class="create-field">
          <span>补证说明（必填）</span>
          <textarea v-model="supplementNote" rows="4" data-testid="supplement-note" required></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="supplementTarget = null">取消</button>
          <button class="btn primary" data-testid="supplement-submit" type="submit">补证并重新办理</button>
        </div>
      </form>
    </div>

    <!-- 核验结论弹窗 -->
    <div v-if="reviewTarget" class="modal-backdrop" data-testid="review-modal">
      <form class="modal" @submit.prevent="submitReview">
        <h3>登记核验结论 {{ reviewTarget.核验编号 }}</h3>
        <p class="muted">核对结论只作审批留痕，两笔交接登记继续并列，系统不替标定员选择批次。</p>
        <label class="create-field">
          <span>核对结论（必填）</span>
          <textarea v-model="reviewConclusion" rows="4" data-testid="review-conclusion" required></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="reviewTarget = null">取消</button>
          <button class="btn primary" data-testid="review-submit" type="submit">保存结论</button>
        </div>
      </form>
    </div>

    <!-- 采用依据详情 -->
    <div v-if="detailRow" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal">
        <h3>领用 {{ detailRow.领用编号 }} 采用依据</h3>
        <table class="data-table inner-table">
          <tbody>
            <tr><th>状态</th><td>{{ detailRow.状态 }}</td></tr>
            <tr><th>领取/确认日期</th><td>{{ detailRow.领取日期 }} ／ {{ detailRow.确认日期 ?? '—' }}</td></tr>
            <tr><th>原表行号 / 对照行</th><td>{{ detailRow.原表行号 }} ／ {{ detailRow.对照行编号 }}</td></tr>
            <tr><th>瓶身号 / 批次</th><td>{{ detailRow.瓶身号 }} ／ {{ detailRow.批次编号 }}</td></tr>
            <tr><th>有效期限</th><td>{{ detailRow.有效期限 }}</td></tr>
            <tr><th>核验编号</th><td>{{ detailRow.核验编号 ?? '—' }}</td></tr>
            <tr><th>采用依据</th><td><pre class="json-box">{{ JSON.stringify(detailRow.采用依据, null, 2) }}</pre></td></tr>
            <tr><th>领件资格快照</th><td><pre class="json-box">{{ JSON.stringify(detailRow.资格快照, null, 2) }}</pre></td></tr>
            <tr v-if="asArray(detailRow.退回补证).length">
              <th>退回补证留痕</th>
              <td><pre class="json-box">{{ JSON.stringify(detailRow.退回补证, null, 2) }}</pre></td>
            </tr>
          </tbody>
        </table>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="detailRow = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>来源 {{ sources.length }} 个 · 登记 {{ entries.length }} 行 · 核验 {{ checks.length }} 条 · 领用 {{ claims.length }} 笔</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  SHEET_COLUMNS,
  confirmClaim,
  createClaim,
  importSheet,
  listCheckRecords,
  returnClaim,
  reviewCheck,
  supplementClaim,
  type CheckRecord,
} from '@/api/reagent-check'

const tabs = [
  { key: 'entry', label: '对照登记行' },
  { key: 'claim', label: '标定领用清单' },
  { key: 'check', label: '批次冲突核验' },
  { key: 'source', label: '对照来源' },
] as const

type TabKey = (typeof tabs)[number]['key']
const activeTab = ref<TabKey>('entry')

const entryColumns = ['对照行编号', '试剂名称', '批次编号', '瓶身号', '有效期限', '交接班次', '原表行号', '来源编号']
const claimColumns = ['领用编号', '试剂名称', '批次编号', '瓶身号', '有效期限', '交接班次', '核验编号', '领取人', '领取日期', '确认日期', '用量']
const evidenceColumns = ['对照行编号', '来源编号', '原表文件名', '原表行号', '交接班次', '瓶身号', '有效期限']
const sourceColumns = ['来源编号', '原表文件名', '导入时间', '状态', '内容指纹']

const entries = ref<CheckRecord[]>([])
const claims = ref<CheckRecord[]>([])
const checks = ref<CheckRecord[]>([])
const sources = ref<CheckRecord[]>([])
const errorMessage = ref('')
const notice = ref('')

const pendingClaims = computed(() => claims.value.filter((row) => row.状态 === '待确认'))

/** 后端嵌套数组在通用索引签名下是 unknown，模板里统一经此收窄。 */
function asArray(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? (value as Array<Record<string, unknown>>) : []
}

async function loadType(type: CheckRecord['record_type']) {
  const result = await listCheckRecords(type)
  if (type === 'entry') entries.value = result.items
  if (type === 'claim') claims.value = result.items
  if (type === 'check') checks.value = result.items
  if (type === 'source') sources.value = result.items
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    await Promise.all([loadType('entry'), loadType('claim'), loadType('check'), loadType('source')])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '对照单读取失败'
  }
}

function flash(message: string) {
  notice.value = message
  window.setTimeout(() => {
    if (notice.value === message) notice.value = ''
  }, 6000)
}

// ---------------------------------------------------------------- 导入
const importOpen = ref(false)
const importFilename = ref('')
const importText = ref('')
const importing = ref(false)

function onFilePick(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  importFilename.value = file.name
  const reader = new FileReader()
  reader.onload = () => {
    importText.value = String(reader.result ?? '')
  }
  reader.readAsText(file, 'utf-8')
}

async function submitImport() {
  if (!importText.value.trim()) {
    errorMessage.value = '请选择 CSV 文件或粘贴 CSV 文本'
    return
  }
  importing.value = true
  errorMessage.value = ''
  try {
    const result = await importSheet(importFilename.value || '未命名交接表', importText.value)
    flash(result.message)
    importOpen.value = false
    importText.value = ''
    await reloadAll()
    if (result.conflict_checks?.length) activeTab.value = 'check'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导入失败'
  } finally {
    importing.value = false
  }
}

// ---------------------------------------------------------------- 领取
const claimTarget = ref<CheckRecord | null>(null)
const claimForm = ref({ receiver: '', usage: '' })

function openClaim(row: CheckRecord) {
  claimTarget.value = row
  claimForm.value = { receiver: '', usage: '' }
}

async function submitClaim() {
  if (!claimTarget.value) return
  errorMessage.value = ''
  try {
    const result = await createClaim(Number(claimTarget.value.id), claimForm.value.receiver, claimForm.value.usage)
    flash(result.message)
    claimTarget.value = null
    await reloadAll()
    activeTab.value = 'claim'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '领取失败'
  }
}

// ---------------------------------------------------------------- 确认
const confirmTarget = ref<CheckRecord | null>(null)
const confirmForm = ref({ evidence: '', remark: '' })

const evidenceHint = computed(() => {
  if (!confirmTarget.value?.核验编号) return []
  const check = checks.value.find((item) => item.核验编号 === confirmTarget.value?.核验编号)
  return (check?.登记对照 as Array<Record<string, string>> | undefined) ?? []
})

function openConfirm(row: CheckRecord) {
  confirmTarget.value = row
  confirmForm.value = { evidence: '', remark: '' }
}

async function submitConfirm() {
  if (!confirmTarget.value) return
  errorMessage.value = ''
  try {
    const result = await confirmClaim(
      Number(confirmTarget.value.id),
      confirmForm.value.evidence,
      confirmForm.value.remark,
    )
    flash(result.message)
    confirmTarget.value = null
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '确认失败'
  }
}

// ---------------------------------------------------------------- 退回
const returnTarget = ref<CheckRecord | null>(null)
const returnReason = ref('')

function openReturn(row: CheckRecord) {
  returnTarget.value = row
  returnReason.value = ''
}

async function submitReturn() {
  if (!returnTarget.value) return
  errorMessage.value = ''
  try {
    const result = await returnClaim(Number(returnTarget.value.id), returnReason.value)
    flash(result.message)
    returnTarget.value = null
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '退回失败'
  }
}

// ---------------------------------------------------------------- 补证重办
const supplementTarget = ref<CheckRecord | null>(null)
const supplementNote = ref('')

function openSupplement(row: CheckRecord) {
  supplementTarget.value = row
  supplementNote.value = ''
}

async function submitSupplement() {
  if (!supplementTarget.value) return
  errorMessage.value = ''
  try {
    const result = await supplementClaim(Number(supplementTarget.value.id), supplementNote.value)
    flash(result.message)
    supplementTarget.value = null
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补证重办失败'
  }
}

// ---------------------------------------------------------------- 核验
const reviewTarget = ref<CheckRecord | null>(null)
const reviewConclusion = ref('')
const detailRow = ref<CheckRecord | null>(null)

function openReview(row: CheckRecord) {
  reviewTarget.value = row
  reviewConclusion.value = ''
}

async function submitReview() {
  if (!reviewTarget.value) return
  errorMessage.value = ''
  try {
    const result = await reviewCheck(Number(reviewTarget.value.id), reviewConclusion.value)
    flash(result.message)
    reviewTarget.value = null
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核验保存失败'
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.tab-bar {
  display: flex;
  gap: 8px;
  margin: 12px 0;
  flex-wrap: wrap;
}
.tab-btn {
  border: 1px solid var(--border, #d0d7de);
  background: #fff;
  border-radius: 6px;
  padding: 6px 16px;
  cursor: pointer;
}
.tab-btn.active {
  background: #1f6feb;
  color: #fff;
  border-color: #1f6feb;
}
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  background: #eaeef2;
  font-size: 12px;
}
.badge.conflict,
.conflict-num {
  background: #ffebe9;
  color: #cf222e;
}
.conflict-text {
  color: #cf222e;
  font-weight: 600;
}
.conflict-box {
  border: 1px solid #cf222e;
  background: #fff5f5;
  border-radius: 6px;
  padding: 10px 12px;
  margin-bottom: 10px;
  font-size: 13px;
}
.check-card {
  border: 1px solid var(--border, #d0d7de);
  border-radius: 8px;
  padding: 14px;
  margin-bottom: 16px;
}
.check-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}
.inner-table {
  margin: 8px 0;
}
.history-list {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 13px;
  color: #57606a;
}
.muted {
  color: #57606a;
  font-size: 13px;
}
.notice-text {
  color: #1a7f37;
  background: #dafbe1;
  border-radius: 6px;
  padding: 8px 12px;
}
.json-box {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-all;
  font-size: 12px;
}
.danger-link {
  color: #cf222e;
}
textarea {
  width: 100%;
  font-family: inherit;
}
</style>
