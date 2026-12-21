<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, type TableInstance } from 'element-plus'
import AppIcon from '@/components/AppIcon.vue'
import BrandMark from '@/components/BrandMark.vue'
import { useAuthStore } from '@/stores/auth'
import { getStats } from '@/api/stats'
import * as adminApi from '@/api/admin'
import type { DocItem, DocSection, IndexVersion, ReviewItem } from '@/api/admin'
import * as modelApi from '@/api/models'
import type { CustomModel } from '@/api/models'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const activeTab = ref('docs')

const organizeDialog = ref(false)
const organizeStep = ref(1)
const createDialog = ref(false)
const entryChoiceDialog = ref(false)

const rawText = ref('')
const organizing = ref(false)
const onlineMode = ref(true)

const missingRequired = ref<string[]>([])
const missingOptional = ref<string[]>([])

const docs = ref<DocItem[]>([])
const loadingDocs = ref(false)
const docName = ref('')
const docContent = ref('')
const fileInput = ref<HTMLInputElement>()
const previewVisible = ref(false)
const preview = ref<{ name: string; chunk_count: number; sections: DocSection[] } | null>(null)

interface BatchRow {
  name: string
  content: string
  missing_required: string[]
  missing_optional: string[]
  editing: boolean
}
const batchInput = ref<HTMLInputElement>()
const batchDialog = ref(false)
const batchRows = ref<BatchRow[]>([])
const batchImporting = ref(false)
const batchSelection = ref<BatchRow[]>([])
const batchEditDialog = ref(false)
const batchEditRow = ref<BatchRow | null>(null)
const batchEditContent = ref('')

let completenessTimer: number | undefined
watch(docContent, () => {
  clearTimeout(completenessTimer)
  completenessTimer = window.setTimeout(checkCompleteness, 400)
})

async function checkCompleteness() {
  if (!docContent.value.trim()) {
    missingRequired.value = []
    missingOptional.value = []
    return
  }
  try {
    const r = await adminApi.analyzeDocument(docContent.value)
    missingRequired.value = r.missing_required
    missingOptional.value = r.missing_optional
  } catch {
    /* 分析失败不阻塞编辑 */
  }
}

const idxReady = ref(false)
const idxCurrent = ref<IndexVersion | null>(null)
const idxVersions = ref<IndexVersion[]>([])
const idxDir = ref('')
const loadingIdx = ref(false)
const rebuilding = ref(false)

const reviews = ref<ReviewItem[]>([])
const reviewSummary = ref<Record<string, number>>({})
const reviewFilter = ref('pending')
const reviewQuery = ref('')
const reviewSelection = ref<ReviewItem[]>([])
const reviewTableRef = ref<TableInstance>()
const reviewLoading = ref(false)
const reviewDialog = ref(false)
const reviewForm = reactive({ id: 0, status: 'resolved', note: '', drug: '', content: '', question: '', answer: '' })

const docQuery = ref('')
const docSort = ref<'updated' | 'name'>('updated')
const modelQuery = ref('')
const modelSort = ref<'created' | 'name'>('created')
const indexQuery = ref('')

const customModels = ref<CustomModel[]>([])
const modelDialog = ref(false)
const editingModelId = ref('')
const modelOptions = ref<string[]>([])
const modelTesting = ref(false)
const modelSaving = ref(false)
const modelTestMessage = ref('')
const modelTestOk = ref(false)
const editingKeyHint = ref('')
const editingKeySet = ref(false)
const editingKeyMask = ref('')
const modelForm = reactive({ protocol: 'auto', base_url: '', api_key: '', model: '', api_version: '2024-10-21', timeout: 45, activate: true })

const PROTOCOL_BASES: Record<string, string> = {
  auto: '',
  openai: 'https://api.openai.com/v1',
  anthropic: 'https://api.anthropic.com',
  gemini: 'https://generativelanguage.googleapis.com',
  ollama: 'http://127.0.0.1:11434',
  openrouter: 'https://openrouter.ai/api/v1',
  azure: '',
  custom: '',
}

const PROTOCOL_LABELS: Record<string, string> = {
  auto: '自动',
  openai: 'OpenAI 兼容',
  anthropic: 'Anthropic',
  gemini: 'Gemini',
  ollama: 'Ollama',
  openrouter: 'OpenRouter',
  azure: 'Azure',
  custom: 'LiteLLM',
}

function protocolLabel(value: string) {
  return PROTOCOL_LABELS[value] || '自定义'
}

const basePlaceholder = computed(() => {
  const map: Record<string, string> = {
    auto: 'https://api.example.com/v1',
    openai: 'https://api.openai.com/v1',
    anthropic: 'https://api.anthropic.com',
    gemini: 'https://generativelanguage.googleapis.com',
    ollama: 'http://127.0.0.1:11434',
    openrouter: 'https://openrouter.ai/api/v1',
    azure: 'https://{resource}.openai.azure.com',
    custom: 'https://...',
  }
  return map[modelForm.protocol] || 'https://api.example.com/v1'
})

onMounted(async () => {
  auth.restore()
  if (!auth.isAdmin) {
    ElMessage.warning('需要管理员权限')
    router.replace('/')
    return
  }
  const tab = route.query.tab
  if (tab === 'review' || tab === 'index' || tab === 'docs' || tab === 'models') activeTab.value = tab
  await Promise.all([refreshDocs(), refreshIndex(), refreshReviews(), refreshMode(), refreshModels()])
})

async function doLogout() {
  try {
    await ElMessageBox.confirm(
      '退出后需要重新输入管理员口令才能进入后台，确认退出？',
      '退出登录',
      {
        type: 'warning',
        confirmButtonText: '退出登录',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }
  await auth.logout()
  ElMessage.success('已退出')
  router.replace('/')
}

async function refreshMode() {
  try {
    const st = await getStats()
    onlineMode.value = st.mode === 'online'
  } catch {
    /* 默认在线 */
  }
}

function openOrganize() {
  organizeStep.value = 1
  organizeDialog.value = true
}

function openCreate() {
  docName.value = ''
  docContent.value = ''
  missingRequired.value = []
  missingOptional.value = []
  createDialog.value = true
}

function openEntryChoice() {
  entryChoiceDialog.value = true
}

/** 选择录入方式后直接进入原有弹窗，业务逻辑保持不变。 */
function chooseEntry(mode: 'organize' | 'create') {
  entryChoiceDialog.value = false
  if (mode === 'organize') openOrganize()
  else openCreate()
}

async function doOrganize() {
  if (!rawText.value.trim()) return ElMessage.warning('请先粘贴药品说明书原文')
  organizing.value = true
  try {
    const res = await adminApi.organizeDocument(rawText.value)
    docContent.value = res.organized
    organizeStep.value = 2
    void checkCompleteness()
    ElMessage.success('整理完成，请确认内容后保存')
  } catch (e) {
    ElMessage.error((e as Error).message || 'AI 整理失败')
  } finally {
    organizing.value = false
  }
}

function openBatchFiles() {
  batchInput.value?.click()
}

function onBatchFiles(e: Event) {
  const files = Array.from((e.target as HTMLInputElement).files || [])
  if (!files.length) return
  batchRows.value = []
  let pending = files.length
  files.forEach((f) => {
    const reader = new FileReader()
    reader.onload = async () => {
      const content = String(reader.result || '').replace(/^\uFEFF/, '')
      const name = f.name.replace(/\.txt$/i, '') || f.name
      const row: BatchRow = { name, content, missing_required: [], missing_optional: [], editing: false }
      if (content.trim()) {
        try {
          const r = await adminApi.analyzeDocument(content)
          row.missing_required = r.missing_required
          row.missing_optional = r.missing_optional
        } catch { /* 忽略分析失败 */ }
      }
      batchRows.value.push(row)
      if (--pending <= 0) {
        batchDialog.value = true
        if (batchInput.value) batchInput.value.value = ''
      }
    }
    reader.readAsText(f, 'utf-8')
  })
}

function openBatchEdit(row: BatchRow) {
  batchEditRow.value = row
  batchEditContent.value = row.content
  batchEditDialog.value = true
}

function saveBatchEdit() {
  if (!batchEditRow.value) return
  batchEditRow.value.content = batchEditContent.value
  adminApi
    .analyzeDocument(batchEditContent.value)
    .then((r) => {
      batchEditRow.value!.missing_required = r.missing_required
      batchEditRow.value!.missing_optional = r.missing_optional
    })
    .catch(() => {})
  batchEditDialog.value = false
}

function batchDoesImportable(row: BatchRow) {
  return !!(row.content.trim() && row.name.trim() && !row.missing_required.length)
}

function batchSelectable(row: BatchRow) {
  return batchDoesImportable(row)
}

async function submitBatch() {
  const selected = batchSelection.value.filter(batchDoesImportable)
  if (!selected.length) return ElMessage.warning('请至少勾选一份有效的药物文档')
  batchImporting.value = true
  try {
    const res = await adminApi.batchImportDocuments(
      selected.map((r) => ({ name: r.name, content: r.content })),
    )
    ElMessage.success(`已导入 ${res.imported} 份，${res.results.filter((r) => !r.ok).length} 份失败`)
    batchDialog.value = false
    refreshDocs()
    void refreshIndex()
  } catch (e) {
    ElMessage.error((e as Error).message || '批量导入失败')
  } finally {
    batchImporting.value = false
  }
}

async function refreshDocs() {
  loadingDocs.value = true
  try {
    const res = await adminApi.listDocuments()
    docs.value = res.documents
  } finally {
    loadingDocs.value = false
  }
}

async function refreshIndex() {
  loadingIdx.value = true
  try {
    const res = await adminApi.getIndexState()
    idxReady.value = res.ready
    idxCurrent.value = res.current
    idxVersions.value = res.versions
    idxDir.value = res.dir
  } finally {
    loadingIdx.value = false
  }
}

function pickFile() {
  fileInput.value?.click()
}

function onFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  const f = input.files?.[0]
  if (!f) return
  docName.value = f.name.replace(/\.txt$/i, '')
  const reader = new FileReader()
  reader.onload = () => {
    docContent.value = String(reader.result ?? '')
  }
  reader.readAsText(f)
  input.value = ''
}

async function saveDoc() {
  const name = docName.value.trim()
  if (!name) return ElMessage.warning('请填写药品名')
  if (!docContent.value.trim()) return ElMessage.warning('请填写或读取说明书内容')
  try {
    const res = await adminApi.upsertDocument(name, docContent.value)
    const msg = res.existed ? `已更新「${name}」` : `已新增「${name}」`
    if (res.warnings?.length) {
      ElMessage.warning(`${msg}，但存在格式提醒：${res.warnings[0]}`)
      res.warnings.slice(1).forEach((w) => ElMessage.warning(w))
    } else {
      ElMessage.success(`「${name}」已保存并入库`)
    }
    await refreshDocs()
    void refreshIndex()
    organizeDialog.value = false
    createDialog.value = false
    organizeStep.value = 1
  } catch (e) {
    ElMessage.error((e as Error).message || '保存失败')
  }
}

async function loadTemplate() {
  try {
    const t = await adminApi.getDocTemplate()
    docContent.value = t.template
    ElMessage.info(`已载入标准模板（必填：${t.required.join('、')}），请替换为实际内容`)
  } catch (e) {
    ElMessage.error((e as Error).message || '模板加载失败')
  }
}

async function openPreview(row: DocItem) {
  preview.value = await adminApi.previewDocument(row.name)
  previewVisible.value = true
}

async function removeDoc(row: DocItem) {
  try {
    await ElMessageBox.confirm(`确认删除文档「${row.name}」？删除后需重建索引。`, '删除确认', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  await adminApi.deleteDocument(row.name)
  ElMessage.success(`已删除「${row.name}」`)
  await refreshDocs()
}

async function doRebuild() {
  try {
    await ElMessageBox.confirm(
      '重建索引会调用嵌入模型全量重算，耗时较长，是否继续？',
      '重建确认',
      { type: 'warning', confirmButtonText: '重建', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  rebuilding.value = true
  try {
    const res = await adminApi.rebuildIndex()
    ElMessage.success(`重建完成，共 ${res.chunk_count} 个分块`)
    await refreshIndex()
  } catch (e) {
    ElMessage.error((e as Error).message || '重建失败')
  } finally {
    rebuilding.value = false
  }
}

async function doRollback() {
  try {
    await ElMessageBox.confirm('回滚到上一版本索引？', '回滚确认', { type: 'warning' })
  } catch {
    return
  }
  const res = await adminApi.rollbackIndex()
  ElMessage.success(`已回滚到 ${res.current}`)
  await refreshIndex()
}

async function refreshModels() {
  try {
    const res = await modelApi.listCustomModels()
    customModels.value = res.models
  } catch {
    /* 后端未启动或旧版本无此接口时保持空列表，不打断后台其他栏目 */
  }
}

function resetModelForm() {
  modelForm.protocol = 'auto'
  modelForm.base_url = ''
  modelForm.api_key = ''
  modelForm.model = ''
  modelForm.api_version = '2024-10-21'
  modelForm.timeout = 45
  modelForm.activate = true
  modelOptions.value = []
  modelTestMessage.value = ''
  modelTestOk.value = false
  editingKeyHint.value = ''
  editingKeySet.value = false
  editingKeyMask.value = ''
}

function openAddModel() {
  editingModelId.value = ''
  resetModelForm()
  modelDialog.value = true
}

function openEditModel(row: CustomModel) {
  editingModelId.value = row.id
  resetModelForm()
  modelForm.protocol = row.protocol || 'auto'
  modelForm.base_url = row.base_url
  modelForm.model = row.model
  modelForm.api_version = row.api_version || '2024-10-21'
  modelForm.timeout = row.timeout
  modelForm.activate = row.active
  modelOptions.value = row.model ? [row.model] : []
  // 已保存的 Key 出于安全不回传明文：编辑时用密码框掩码回显（像常规 API 密钥输入框），
  // 未修改（含掩码/留空）保存不会覆盖原 Key，输入新值才会替换。
  editingKeySet.value = row.key_set ?? Boolean(row.key_hint)
  editingKeyHint.value = row.key_hint || ''
  if (editingKeySet.value) {
    const last4 = editingKeyHint.value.replace(/^•+/, '')
    editingKeyMask.value = `${'•'.repeat(32)}${last4}`
    modelForm.api_key = editingKeyMask.value
  }
  modelDialog.value = true
}

const apiKeyPlaceholder = computed(() => {
  if (editingModelId.value && editingKeySet.value) {
    return '留空表示不修改已保存的密钥'
  }
  return '请输入 API 密钥'
})

/** 提交给后端的真实 API Key：编辑时掩码/留空均传空串（后端保留原 Key）。 */
function normalizedApiKey() {
  const value = modelForm.api_key.trim()
  if (editingModelId.value && editingKeySet.value) {
    if (!value || value === editingKeyMask.value || value.includes('•')) {
      return ''
    }
  }
  return value
}

function onProtocolChange(value: string) {
  const defaults = Object.values(PROTOCOL_BASES).filter(Boolean)
  if (!modelForm.base_url.trim() || defaults.includes(modelForm.base_url.trim())) {
    modelForm.base_url = PROTOCOL_BASES[value] || ''
  }
}

async function testModelConnection() {
  if (modelForm.protocol === 'azure' && !modelForm.base_url.trim()) {
    return ElMessage.warning('请先填写 Azure Endpoint')
  }
  modelTesting.value = true
  modelTestMessage.value = ''
  modelTestOk.value = false
  try {
    const res = await modelApi.testCustomModel({
      base_url: modelForm.base_url.trim(),
      api_key: normalizedApiKey(),
      model_id: editingModelId.value,
      protocol: modelForm.protocol,
      model: modelForm.model.trim(),
      api_version: modelForm.api_version.trim(),
    })
    modelOptions.value = res.models
    if (res.base_url) modelForm.base_url = res.base_url
    if (!modelForm.model && res.models.length) modelForm.model = res.models[0]
    modelTestOk.value = true
    modelTestMessage.value = res.count ? `连接成功，发现 ${res.count} 个模型` : '连接成功'
  } catch (e) {
    modelTestMessage.value = (e as Error).message || '连接失败'
  } finally {
    modelTesting.value = false
  }
}

async function saveModel() {
  if (modelForm.protocol === 'azure' && !modelForm.base_url.trim()) {
    return ElMessage.warning('请填写 Azure Endpoint')
  }
  if (!modelForm.model.trim()) return ElMessage.warning('请选择或输入模型名称')
  modelSaving.value = true
  try {
    const payload = {
      base_url: modelForm.base_url.trim(),
      api_key: normalizedApiKey(),
      model: modelForm.model.trim(),
      protocol: modelForm.protocol,
      api_version: modelForm.protocol === 'azure' ? modelForm.api_version.trim() : '',
      timeout: modelForm.timeout,
      activate: modelForm.activate,
    }
    if (editingModelId.value) {
      await modelApi.updateCustomModel(editingModelId.value, payload)
      if (modelForm.activate) await modelApi.activateCustomModel(editingModelId.value)
      ElMessage.success('模型已更新')
    } else {
      await modelApi.createCustomModel(payload)
      ElMessage.success('模型已添加')
    }
    modelDialog.value = false
    await refreshModels()
  } catch (e) {
    ElMessage.error((e as Error).message || '保存失败')
  } finally {
    modelSaving.value = false
  }
}

async function activateModel(row: CustomModel) {
  if (row.active) return
  try {
    await modelApi.activateCustomModel(row.id)
    ElMessage.success(`已切换到 ${row.model}`)
    await refreshModels()
  } catch (e) {
    ElMessage.error((e as Error).message || '切换失败')
  }
}

async function removeModel(row: CustomModel) {
  try {
    await ElMessageBox.confirm(
      `确认删除模型「${row.model}」？若它正在使用，将回退到 .env 默认模型。`,
      '删除模型',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await modelApi.deleteCustomModel(row.id)
    ElMessage.success('已删除')
    await refreshModels()
  } catch (e) {
    ElMessage.error((e as Error).message || '删除失败')
  }
}

async function refreshReviews() {
  reviewLoading.value = true
  try {
    const res = await adminApi.listReviews(reviewFilter.value)
    reviews.value = res.reviews
    reviewSummary.value = res.summary
  } finally {
    reviewLoading.value = false
  }
}

function setReviewFilter(v: string) {
  reviewFilter.value = v
  void refreshReviews()
}

function openReview(row: ReviewItem) {
  reviewForm.id = row.id
  reviewForm.status = 'resolved'
  reviewForm.note = ''
  reviewForm.drug = ''
  reviewForm.content = ''
  reviewForm.question = row.question
  reviewForm.answer = row.answer
  reviewDialog.value = true
}

async function submitReview() {
  const res = await adminApi.resolveReview(reviewForm.id, {
    status: reviewForm.status,
    note: reviewForm.note,
    drug: reviewForm.drug,
    content: reviewForm.content,
  })
  ElMessage.success(res.reflowed ? '已处理，纠错知识已回流（记得重建索引）' : '已处理')
  reviewDialog.value = false
  clearReviewSelection()
  await refreshReviews()
}

function fmtTime(t: number) {
  return new Date(t * 1000).toLocaleString()
}

function matchesQuery(query: string, fields: unknown[]) {
  const keyword = query.trim().toLowerCase()
  return !keyword || fields.some((field) => String(field ?? '').toLowerCase().includes(keyword))
}

const filteredDocs = computed(() => {
  const list = docs.value.filter((row) => matchesQuery(docQuery.value, [row.name]))
  return [...list].sort((a, b) =>
    docSort.value === 'name'
      ? a.name.localeCompare(b.name, 'zh-CN')
      : (b.updated_at || 0) - (a.updated_at || 0),
  )
})

const filteredModels = computed(() => {
  const list = customModels.value.filter((row) =>
    matchesQuery(modelQuery.value, [row.model, row.base_url, row.protocol, row.provider]),
  )
  return [...list].sort((a, b) =>
    modelSort.value === 'name'
      ? a.model.localeCompare(b.model, 'zh-CN')
      : (b.created_at || 0) - (a.created_at || 0),
  )
})

const filteredIndexVersions = computed(() =>
  idxVersions.value.filter((row) =>
    matchesQuery(indexQuery.value, [row.name, row.path, row.status, row.built_at]),
  ),
)

const filteredReviews = computed(() =>
  reviews.value.filter((row) =>
    matchesQuery(reviewQuery.value, [row.id, row.question, row.answer, row.note, row.reviewed_by]),
  ),
)

function onReviewSelectionChange(rows: ReviewItem[]) {
  reviewSelection.value = rows
}

function clearReviewSelection() {
  reviewSelection.value = []
  reviewTableRef.value?.clearSelection()
}

function goReview() {
  activeTab.value = 'review'
  setReviewFilter('pending')
}

const sections = [
  { key: 'docs', icon: 'document', label: '药物库', desc: '整理、导入与校验药品说明书' },
  { key: 'models', icon: 'zap', label: '模型设置', desc: '配置自有模型与协议' },
  { key: 'index', icon: 'refresh', label: '索引管理', desc: '重建检索索引与版本回滚' },
  { key: 'review', icon: 'chatdotround', label: '反馈审核', desc: '处理被质疑的回答并回流纠错' },
]

const currentSection = computed(() => sections.find((s) => s.key === activeTab.value) ?? sections[0])

const contentRef = ref<HTMLElement>()
watch(activeTab, () => {
  contentRef.value?.scrollTo({ top: 0 })
})

watch([reviewFilter, reviewQuery], () => {
  clearReviewSelection()
})

const steps = [
  { num: '01', label: '粘贴原文' },
  { num: '02', label: '确认编辑' },
  { num: '03', label: '保存入库' },
]

const canSave = computed(() => !!(docName.value.trim() && docContent.value.trim() && !missingRequired.value.length))
</script>

<template>
  <div class="admin">
    <header class="topbar">
      <a class="brand" href="/" @click.prevent="router.push('/')">
        <BrandMark :size="20" />
        <span class="brand-name">医疗安全问答</span>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-en">MED · SAFETY</span>
      </a>
      <button class="btn-black" @click="router.push('/chat')">开始咨询</button>
    </header>

    <div class="shell">
      <!-- 栏目 -->
      <aside class="rail" aria-label="后台栏目">
        <p class="rail-label">栏目</p>
        <button
          v-for="s in sections"
          :key="s.key"
          class="nav-item"
          :class="{ active: activeTab === s.key }"
          @click="activeTab = s.key"
        >
          <AppIcon :name="s.icon" :size="14" class="nav-icon" />
          <span>{{ s.label }}</span>
          <span v-if="s.key === 'review' && (reviewSummary.pending ?? 0) > 0" class="nav-badge">
            {{ reviewSummary.pending }}
          </span>
        </button>

        <div class="rail-foot">
          <p class="rail-label">运行模式</p>
          <p class="run-state">
            <span class="run-dot" :class="{ off: !onlineMode }" aria-hidden="true"></span>
            {{ onlineMode ? '在线 · 大模型可用' : '离线 · 仅检索' }}
          </p>
          <button class="rail-logout" @click="doLogout">退出登录</button>
        </div>
      </aside>

      <!-- 内容 -->
      <main class="content" ref="contentRef">
        <div class="crumb">后台 / <strong>{{ currentSection.label }}</strong></div>
        <h1 class="page-title">{{ currentSection.label }}</h1>
        <p class="page-desc">{{ currentSection.desc }}</p>

        <!-- 药物库 -->
        <template v-if="activeTab === 'docs'">
          <section class="stats" aria-label="药物库概览">
            <div class="stat">
              <span class="stat-label">文档</span>
              <span class="stat-value">{{ docs.length }} <em>份</em></span>
            </div>
            <div class="stat">
              <span class="stat-label">分块</span>
              <span class="stat-value">{{ idxCurrent?.stats?.chunk_count ?? 0 }} <em>块</em></span>
            </div>
            <div class="stat">
              <span class="stat-label">索引</span>
              <span class="stat-value stat-status" :class="{ ok: idxReady }">
                <span class="run-dot" :class="{ off: !idxReady }" aria-hidden="true"></span>
                {{ idxReady ? '就绪' : '待重建' }}
              </span>
            </div>
            <button class="stat stat-link" type="button" @click="goReview">
              <span class="stat-label">待审核反馈</span>
              <span class="stat-value">{{ reviewSummary.pending ?? 0 }} <em>条</em></span>
            </button>
          </section>

          <!-- 统一录入入口：具体表单收进原有弹窗 -->
          <div class="action-cards action-cards--single">
            <article class="action-card action-card--wide card">
              <span class="action-icon"><AppIcon name="document" :size="20" /></span>
              <div class="action-body">
                <h2>说明书录入</h2>
                <p>支持原始说明书自动整理，也支持手动新增和更新药品文档。</p>
              </div>
              <button class="btn-black" @click="openEntryChoice">开始录入说明书</button>
            </article>
          </div>

          <section class="panel card library">
            <header class="panel-head">
              <div>
                <h2>药物库</h2>
                <p>{{ docs.length }} 份说明书已入库</p>
              </div>
              <button class="link-btn" @click="openBatchFiles">批量导入</button>
            </header>

            <div class="list-tools">
              <input
                v-model="docQuery"
                class="field list-search"
                type="search"
                placeholder="搜索说明书名称"
                aria-label="搜索说明书名称"
              />
              <select v-model="docSort" class="field list-sort" aria-label="说明书排序">
                <option value="updated">最近更新</option>
                <option value="name">按名称</option>
              </select>
              <button v-if="docQuery" class="link-btn" @click="docQuery = ''">清除</button>
            </div>

            <div v-if="filteredDocs.length" class="doc-list">
              <div
                v-for="row in filteredDocs"
                :key="row.name"
                class="doc-row"
                role="button"
                tabindex="0"
                @click="openPreview(row)"
                @keydown.enter.prevent="openPreview(row)"
                @keydown.space.prevent="openPreview(row)"
              >
                <span class="doc-icon"><AppIcon name="document" :size="16" /></span>
                <span class="doc-main">
                  <span class="doc-name">{{ row.name }}</span>
                  <span class="doc-meta">{{ row.chunks }} 个分块 · 已入库</span>
                </span>
                <span class="chip chip--ok"><span class="dot"></span>已入库</span>
                <button
                  type="button"
                  class="doc-del"
                  aria-label="删除文档"
                  @click.stop="removeDoc(row)"
                >
                  <AppIcon name="delete" :size="16" />
                </button>
              </div>
            </div>
            <div v-else-if="docs.length" class="list-empty">
              <span>没有匹配的说明书</span>
              <button class="link-btn" @click="docQuery = ''">清除搜索</button>
            </div>
            <p v-else class="library-empty">暂无文档，先整理或新增一份说明书。</p>
          </section>
        </template>

        <!-- 模型设置 -->
        <template v-else-if="activeTab === 'models'">
          <section class="panel card model-panel">
            <header class="panel-head">
              <div>
                <h2>自定义模型</h2>
              </div>
              <button class="btn-black" @click="openAddModel">添加模型</button>
            </header>

            <div class="list-tools">
              <input
                v-model="modelQuery"
                class="field list-search"
                type="search"
                placeholder="搜索模型名称或地址"
                aria-label="搜索模型"
              />
              <select v-model="modelSort" class="field list-sort" aria-label="模型排序">
                <option value="created">最近添加</option>
                <option value="name">按名称</option>
              </select>
              <button v-if="modelQuery" class="link-btn" @click="modelQuery = ''">清除</button>
            </div>

            <div v-if="filteredModels.length" class="model-list">
              <div v-for="row in filteredModels" :key="row.id" class="model-row">
                <span class="model-icon"><AppIcon name="zap" :size="16" /></span>
                <div class="model-main">
                  <span class="model-name">
                    {{ row.model }}
                    <span class="provider-tag">{{ protocolLabel(row.protocol) }}</span>
                  </span>
                  <span class="model-meta">{{ row.base_url }} · {{ row.key_hint || '无 Key' }}</span>
                </div>
                <span v-if="row.active" class="chip chip--ok"><span class="dot"></span>使用中</span>
                <div class="model-actions">
                  <button class="model-act" title="编辑" aria-label="编辑模型" @click="openEditModel(row)">
                    <svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                      <path d="M11.3 2.2a1.2 1.2 0 0 1 1.7 0l.8.8a1.2 1.2 0 0 1 0 1.7L6 12.4l-2.4.6.6-2.4 7.1-8.4Z" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round" />
                      <path d="m10.2 3.3 2.5 2.5" stroke="currentColor" stroke-width="1.2" />
                    </svg>
                  </button>
                  <button
                    class="model-act"
                    title="设为当前"
                    aria-label="设为当前模型"
                    :disabled="row.active"
                    @click="activateModel(row)"
                  >
                    <svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                      <path d="M6.8 9.2 9.2 6.8M7.5 4.6l1-1a2.5 2.5 0 0 1 3.5 3.5l-1 1M8.5 11.4l-1 1a2.5 2.5 0 0 1-3.5-3.5l1-1" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" />
                    </svg>
                  </button>
                  <button class="model-act" title="删除" aria-label="删除模型" @click="removeModel(row)">
                    <AppIcon name="delete" :size="16" />
                  </button>
                </div>
              </div>
            </div>
            <div v-else-if="customModels.length" class="list-empty">
              <span>没有匹配的模型</span>
              <button class="link-btn" @click="modelQuery = ''">清除搜索</button>
            </div>
            <p v-else class="model-empty">暂未接入自定义模型</p>

          </section>
        </template>

        <!-- 索引管理 -->
        <template v-else-if="activeTab === 'index'">
          <section class="panel card">
            <header class="panel-head">
              <div>
                <h2>当前索引</h2>
                <p>重建采用版本化流程，失败自动回滚</p>
              </div>
              <span class="chip" :class="idxReady ? 'chip--ok' : 'chip--risk'">
                <span class="dot"></span>{{ idxReady ? '就绪' : '待重建' }}
              </span>
            </header>
            <dl class="kv">
              <div class="kv-row">
                <dt>版本</dt>
                <dd>{{ idxCurrent?.name ?? '—' }}</dd>
              </div>
              <div class="kv-row">
                <dt>分块</dt>
                <dd>{{ idxCurrent?.stats?.chunk_count ?? '—' }}</dd>
              </div>
              <div class="kv-row">
                <dt>目录</dt>
                <dd class="kv-path">{{ idxDir || '—' }}</dd>
              </div>
            </dl>
            <div class="panel-actions">
              <el-button type="primary" :loading="rebuilding" @click="doRebuild">重建索引</el-button>
              <el-button :disabled="idxVersions.length < 2" @click="doRollback">回滚上一版本</el-button>
              <el-button @click="refreshIndex">刷新</el-button>
            </div>
          </section>

          <section class="panel card">
            <header class="panel-head">
              <div>
                <h2>索引版本</h2>
                <p>保留最近若干次构建，可随时回滚</p>
              </div>
              <span class="panel-note">{{ idxVersions.length }} 个版本</span>
            </header>
            <div class="list-tools">
              <input
                v-model="indexQuery"
                class="field list-search"
                type="search"
                placeholder="搜索版本或路径"
                aria-label="搜索索引版本"
              />
              <button v-if="indexQuery" class="link-btn" @click="indexQuery = ''">清除</button>
            </div>
            <el-table
              v-loading="loadingIdx"
              :data="filteredIndexVersions"
              class="table"
              empty-text="没有匹配的版本，试试清除搜索"
            >
              <el-table-column prop="name" label="版本" width="130" />
              <el-table-column label="分块数" width="100" align="center">
                <template #default="{ row }">{{ row.stats?.chunk_count ?? '-' }}</template>
              </el-table-column>
              <el-table-column prop="built_at" label="构建时间" width="200" />
              <el-table-column label="状态" width="100" align="center">
                <template #default="{ row }">
                  <span class="chip" :class="idxCurrent?.name === row.name ? 'chip--ok' : ''">
                    {{ idxCurrent?.name === row.name ? '当前' : row.status }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column prop="path" label="路径" min-width="220" />
            </el-table>
          </section>
        </template>

        <!-- 反馈审核 -->
        <template v-else>
          <section class="panel card">
            <header class="panel-head">
              <div>
                <h2>争议回答</h2>
                <p>待处理 {{ reviewSummary.pending ?? 0 }} · 已解决 {{ reviewSummary.resolved ?? 0 }} · 已忽略 {{ reviewSummary.ignored ?? 0 }}</p>
              </div>
              <div class="tabs-line" role="tablist">
                <button
                  v-for="f in [{ k: 'pending', t: '待处理' }, { k: 'resolved', t: '已解决' }, { k: 'ignored', t: '已忽略' }]"
                  :key="f.k"
                  class="tab-line"
                  :class="{ on: reviewFilter === f.k }"
                  @click="setReviewFilter(f.k)"
                >{{ f.t }}</button>
              </div>
            </header>
          </section>

          <section class="panel card">
            <header class="panel-head">
              <div>
                <h2>反馈记录</h2>
                <p>处理后可把纠错知识回流到知识库</p>
              </div>
              <span class="panel-note">{{ reviews.length }} 条</span>
            </header>
            <div class="list-tools">
              <input
                v-model="reviewQuery"
                class="field list-search"
                type="search"
                placeholder="搜索问题或回答"
                aria-label="搜索反馈记录"
              />
              <button v-if="reviewQuery" class="link-btn" @click="reviewQuery = ''">清除</button>
            </div>
            <el-table
              ref="reviewTableRef"
              v-loading="reviewLoading"
              :data="filteredReviews"
              row-key="id"
              class="table"
              :empty-text="reviewQuery ? '没有匹配的反馈，试试清除搜索' : '暂无反馈记录'"
              @selection-change="onReviewSelectionChange"
            >
              <el-table-column type="selection" width="44" />
              <el-table-column prop="id" label="ID" width="70" align="center" />
              <el-table-column label="问题" min-width="220" show-overflow-tooltip>
                <template #default="{ row }">{{ row.question }}</template>
              </el-table-column>
              <el-table-column label="原回答" min-width="260" show-overflow-tooltip>
                <template #default="{ row }">{{ row.answer }}</template>
              </el-table-column>
              <el-table-column prop="count" label="点踩数" width="90" align="center" />
              <el-table-column label="状态" width="100" align="center">
                <template #default="{ row }">
                  <span class="chip" :class="row.status === 'pending' ? 'chip--risk' : row.status === 'resolved' ? 'chip--ok' : ''">
                    {{ row.status === 'pending' ? '待处理' : row.status === 'resolved' ? '已解决' : '已忽略' }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="审核" width="170" align="center">
                <template #default="{ row }">
                  <div v-if="row.status !== 'pending'" class="review-cell" :title="row.note || ''">
                    <div>{{ row.reviewed_by || '-' }}</div>
                    <div class="review-cell-time">{{ row.reviewed_at ? fmtTime(row.reviewed_at) : '' }}</div>
                  </div>
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="100" align="center">
                <template #default="{ row }">
                  <el-button v-if="row.status === 'pending'" link type="primary" @click="openReview(row)">
                    处理
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
            <div v-if="reviewSelection.length" class="selection-bar">
              <span>已选 {{ reviewSelection.length }} 条</span>
              <button type="button" class="link-btn" @click="clearReviewSelection">清除选择</button>
            </div>
          </section>
        </template>
      </main>
    </div>

    <input ref="fileInput" type="file" accept=".txt,text/plain" style="display: none" @change="onFileChange" />
    <input ref="batchInput" type="file" accept=".txt" multiple style="display: none" @change="onBatchFiles" />

    <el-dialog v-model="entryChoiceDialog" title="选择录入方式" width="560px" top="12vh" class="entry-choice-dialog">
      <div class="entry-options">
        <button type="button" class="entry-option" @click="chooseEntry('organize')">
          <span class="entry-option-icon"><AppIcon name="document" :size="20" /></span>
          <span class="entry-option-body">
            <span class="entry-option-head">
              <strong>自动整理并导入</strong>
              <span class="recommend-tag">推荐</span>
            </span>
            <span class="entry-option-desc">粘贴原始 TXT 说明书，系统自动整理标准章节，确认后导入药物库。</span>
            <span class="entry-option-scene">适用场景：已有完整的原始说明书，需要自动整理后入库。</span>
          </span>
          <span class="entry-option-arrow" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
              <path d="m6 3 5 5-5 5" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
        </button>

        <button type="button" class="entry-option" @click="chooseEntry('create')">
          <span class="entry-option-icon"><AppIcon name="plus" :size="20" /></span>
          <span class="entry-option-body">
            <span class="entry-option-head">
              <strong>手动新增 / 更新</strong>
            </span>
            <span class="entry-option-desc">手动填写药品名称和章节内容，也可以读取文件后进行编辑。</span>
            <span class="entry-option-scene">适用场景：新增单个药品或修改已有说明书。</span>
          </span>
          <span class="entry-option-arrow" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
              <path d="m6 3 5 5-5 5" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
        </button>
      </div>

      <template #footer>
        <el-button @click="entryChoiceDialog = false">取消</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="organizeDialog" title="整理并导入说明书" width="720px" top="6vh">
      <ol class="steps dialog-steps" aria-label="导入流程">
        <li v-for="(s, i) in steps" :key="s.num" class="step" :class="{ active: organizeStep === i + 1 }">
          <span class="step-num">{{ s.num }}</span>
          <span class="step-label">{{ s.label }}</span>
          <span v-if="i < steps.length - 1" class="step-line" aria-hidden="true"></span>
        </li>
      </ol>

      <template v-if="organizeStep === 1">
        <div class="form-block">
          <label class="form-label" for="raw-text">说明书原文</label>
          <el-input
            id="raw-text"
            v-model="rawText"
            type="textarea"
            :rows="10"
            placeholder="粘贴药品说明书 TXT 原文，例如：&#10;【药品名称】布洛芬片&#10;【适应症】用于缓解轻至中度疼痛……&#10;【用法用量】口服，成人一次 1 片……"
          />
        </div>
        <div class="field-tools">
          <button class="link-btn" @click="rawText = ''">清空原文</button>
          <span class="tool-sep" aria-hidden="true">·</span>
          <span class="field-note">{{ onlineMode ? '大模型可用' : '离线模式，暂不可整理' }}</span>
        </div>
      </template>

      <template v-else>
        <div class="form-block">
          <label class="form-label" for="org-name">药品名（文件名）</label>
          <el-input id="org-name" v-model="docName" placeholder="例如：布洛芬片" />
        </div>
        <div class="form-block">
          <label class="form-label" for="org-content">标准章节内容</label>
          <el-input id="org-content" v-model="docContent" type="textarea" :rows="10" />
        </div>
        <div v-if="missingRequired.length || missingOptional.length" class="notice">
          <p class="notice-title">以下章节未完善，建议补充后再保存</p>
          <p v-if="missingRequired.length" class="notice-line">
            <span class="tag tag--danger">必填</span>{{ missingRequired.join('、') }}
          </p>
          <p v-if="missingOptional.length" class="notice-line">
            <span class="tag">可选</span>{{ missingOptional.join('、') }}
          </p>
        </div>
      </template>

      <template #footer>
        <el-button @click="organizeDialog = false">取消</el-button>
        <el-button
          v-if="organizeStep === 1"
          type="primary"
          :loading="organizing"
          :disabled="!onlineMode"
          @click="doOrganize"
        >整理为章节</el-button>
        <template v-else>
          <el-button @click="organizeStep = 1">上一步</el-button>
          <el-button type="primary" :disabled="!canSave" @click="saveDoc">保存入库</el-button>
        </template>
      </template>
    </el-dialog>

    <el-dialog v-model="createDialog" title="新增 / 更新文档" width="680px" top="6vh">
      <div class="form-block">
        <label class="form-label" for="new-name">药品名（文件名）</label>
        <el-input id="new-name" v-model="docName" placeholder="例如：布洛芬片" />
      </div>
      <div class="form-block">
        <label class="form-label" for="new-content">标准章节内容</label>
        <el-input
          id="new-content"
          v-model="docContent"
          type="textarea"
          :rows="12"
          placeholder="按【章节】结构化内容，含【适应症】与【用法用量】"
        />
      </div>
      <div class="field-tools">
        <button class="link-btn" @click="pickFile">从文件读取</button>
        <span class="tool-sep" aria-hidden="true">·</span>
        <button class="link-btn" @click="loadTemplate">载入模板</button>
      </div>
      <div v-if="missingRequired.length || missingOptional.length" class="notice">
        <p class="notice-title">以下章节未完善，建议补充后再保存</p>
        <p v-if="missingRequired.length" class="notice-line">
          <span class="tag tag--danger">必填</span>{{ missingRequired.join('、') }}
        </p>
        <p v-if="missingOptional.length" class="notice-line">
          <span class="tag">可选</span>{{ missingOptional.join('、') }}
        </p>
      </div>
      <template #footer>
        <el-button @click="createDialog = false">取消</el-button>
        <el-button type="primary" :disabled="!canSave" @click="saveDoc">保存文档</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="previewVisible" :title="`文档预览：${preview?.name ?? ''}`" width="720px" top="6vh">
      <div v-if="preview" class="preview">
        <p class="preview-meta">共 {{ preview.chunk_count }} 个分块 · {{ preview.sections.length }} 个章节</p>
        <div v-for="s in preview.sections" :key="s.section" class="preview-section">
          <p class="preview-section-name">【{{ s.section }}】</p>
          <p class="preview-section-text">{{ s.text }}</p>
        </div>
      </div>
    </el-dialog>

    <el-dialog v-model="reviewDialog" title="处理争议问题" width="620px" top="8vh">
      <div class="review-dialog">
        <div class="review-context">
          <p class="review-context-line"><span class="mono-label">问题</span>{{ reviewForm.question }}</p>
          <p class="review-context-line"><span class="mono-label">原回答</span>{{ reviewForm.answer }}</p>
        </div>
        <el-radio-group v-model="reviewForm.status">
          <el-radio label="resolved">标记已解决</el-radio>
          <el-radio label="ignored">忽略（无需处理）</el-radio>
        </el-radio-group>
        <el-input v-model="reviewForm.note" type="textarea" :rows="3" placeholder="审核备注（可选）" class="field-gap" />
        <el-divider content-position="left">回流知识库（可选）</el-divider>
        <el-input v-model="reviewForm.drug" placeholder="目标药品名（如 阿莫西林）" class="field-gap" />
        <el-input
          v-model="reviewForm.content"
          type="textarea"
          :rows="4"
          placeholder="纠错后补充的知识内容，将作为【人工审核补充】追加到该药品文档"
          class="field-gap"
        />

      </div>
      <template #footer>
        <el-button @click="reviewDialog = false">取消</el-button>
        <el-button type="primary" @click="submitReview">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchDialog" title="批量导入清单" width="780px" top="6vh">
      <p class="notice notice--info">
        黄色标记的文档缺少可选章节，红色标记缺少必填章节（必填缺失无法导入）。可点「编辑」补全后再勾选。
      </p>
      <el-table
        :data="batchRows"
        class="table"
        max-height="420"
        @selection-change="(v: BatchRow[]) => (batchSelection = v)"
      >
        <el-table-column type="selection" width="46" align="center" :selectable="batchSelectable" />
        <el-table-column label="药品名" prop="name" min-width="150" show-overflow-tooltip />
        <el-table-column label="完整性" min-width="210" align="center">
          <template #default="{ row }">
            <span v-if="row.missing_required.length" class="tag tag--danger">
              缺必填：{{ row.missing_required.join('、') }}
            </span>
            <span v-else-if="row.missing_optional.length" class="tag tag--warn">
              缺可选：{{ row.missing_optional.slice(0, 3).join('、') }}{{ row.missing_optional.length > 3 ? '…' : '' }}
            </span>
            <span v-else class="tag tag--ok">完整</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click="openBatchEdit(row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="batchDialog = false">取消</el-button>
        <el-button type="primary" :loading="batchImporting" @click="submitBatch">导入勾选项</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchEditDialog" title="编辑药物文档" width="720px" top="8vh">
      <el-input v-model="batchEditContent" type="textarea" :rows="12" placeholder="按【章节】结构化内容" />

      <template #footer>
        <el-button @click="batchEditDialog = false">取消</el-button>
        <el-button type="primary" @click="saveBatchEdit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="modelDialog" :title="editingModelId ? '编辑模型' : '添加模型'" width="620px" top="6vh">
      <div class="form-block">
        <label class="form-label">协议</label>
        <el-select v-model="modelForm.protocol" class="w-full" @change="onProtocolChange">
          <el-option label="自动识别" value="auto" />
          <el-option label="OpenAI 兼容" value="openai" />
          <el-option label="Anthropic" value="anthropic" />
          <el-option label="Google Gemini" value="gemini" />
          <el-option label="Ollama" value="ollama" />
          <el-option label="OpenRouter" value="openrouter" />
          <el-option label="Azure OpenAI" value="azure" />
          <el-option label="其他 LiteLLM 协议" value="custom" />
        </el-select>
      </div>

      <div class="form-block">
        <label class="form-label">接口地址</label>
        <el-input
          v-model="modelForm.base_url"
          :placeholder="basePlaceholder"
          spellcheck="false"
        />
      </div>

      <div class="form-block">
        <label class="form-label">API 密钥</label>
        <div class="key-row">
          <el-input
            v-model="modelForm.api_key"
            type="password"
            show-password
            :placeholder="apiKeyPlaceholder"
          />
          <el-button :loading="modelTesting" @click="testModelConnection">测试连接</el-button>
        </div>
        <p v-if="editingModelId && editingKeySet" class="key-saved">
          已保存密钥：<span class="key-mask">{{ editingKeyHint || '已配置' }}</span>
          <span class="key-tip">（掩码回显；留空或保持不动保存不会修改原 Key）</span>
        </p>
        <p v-else-if="editingModelId" class="key-saved is-empty">
          当前未配置 API 密钥，可输入新密钥后保存。
        </p>
        <p v-if="modelTestMessage" class="test-state" :class="modelTestOk ? 'is-ok' : 'is-err'">
          {{ modelTestMessage }}
        </p>
      </div>

      <div class="form-block">
        <label class="form-label">模型名称</label>
        <el-select
          v-model="modelForm.model"
          class="w-full"
          filterable
          allow-create
          default-first-option
          placeholder="选择或输入模型名称"
        >
          <el-option v-for="id in modelOptions" :key="id" :label="id" :value="id" />
        </el-select>
      </div>

      <details class="advanced" :open="Boolean(editingModelId)">
        <summary>高级配置</summary>
        <div v-if="modelForm.protocol === 'azure'" class="adv-row">
          <label for="model-api-version">API 版本</label>
          <el-input id="model-api-version" v-model="modelForm.api_version" placeholder="2024-10-21" />
        </div>
        <div class="adv-row">
          <label for="model-timeout">请求超时</label>
          <el-input-number
            id="model-timeout"
            v-model="modelForm.timeout"
            :min="10"
            :max="300"
            :step="5"
            size="small"
            controls-position="right"
          />
          <span class="field-help">秒</span>
          <el-checkbox v-model="modelForm.activate">保存后设为当前模型</el-checkbox>
        </div>
      </details>

      <template #footer>
        <el-button @click="modelDialog = false">取消</el-button>
        <el-button
          type="primary"
          :loading="modelSaving"
          :disabled="!modelForm.model.trim() || (modelForm.protocol === 'azure' && !modelForm.base_url.trim())"
          @click="saveModel"
        >
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.admin {
  height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--canvas);
}

/* ---------- 顶栏 ---------- */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-6);
  height: var(--size-64);
  padding: 0 var(--space-8);
  background: var(--surface);
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

/* ---------- 布局 ---------- */
.shell {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: var(--sidebar) minmax(0, 1fr);
  align-items: stretch;
  overflow: hidden;
}

.rail {
  display: flex;
  flex-direction: column;
  padding: var(--space-4) var(--space-3);
  background: var(--canvas-2);
  border-right: 1px solid var(--line);
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.rail-label {
  padding: var(--space-2) var(--space-2);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.nav-item {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  height: 36px;
  padding: 0 var(--space-2);
  margin-bottom: 2px;
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  font-size: var(--text-13);
  color: var(--ink-2);
  text-align: left;
  cursor: pointer;
  position: relative;
  transition: background-color var(--duration-2) var(--ease-out),
    color var(--duration-2) var(--ease-out);
}

.nav-item:hover {
  background: var(--surface-3);
  color: var(--ink);
}

.nav-item.active {
  background: var(--surface-3);
  color: var(--ink);
  font-weight: 600;
}

.nav-item.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 8px;
  bottom: 8px;
  width: 2px;
  border-radius: var(--radius-full);
  background: var(--ink);
}

.nav-icon {
  opacity: 0.6;
}

.nav-item.active .nav-icon {
  opacity: 1;
}

.nav-badge {
  margin-left: auto;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--radius-4);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--text-11);
  font-weight: 600;
}

.rail-foot {
  margin-top: auto;
  padding: var(--space-3) var(--space-2) var(--space-2);
  border-top: 1px solid var(--line);
}

.rail-logout {
  appearance: none;
  border: 0;
  background: none;
  padding: var(--space-2) var(--space-2) 0;
  font-size: var(--text-11);
  color: var(--ink-4);
  cursor: pointer;
}

.rail-logout:hover {
  color: var(--ink-2);
}

.run-state {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-2);
  font-size: var(--text-12);
  color: var(--ink-2);
}

.run-dot {
  width: 6px;
  height: 6px;
  border-radius: var(--radius-full);
  background: var(--ok);
  flex-shrink: 0;
}

.run-dot.off {
  background: #c98a2e;
}

/* ---------- 内容 ---------- */
.content {
  min-width: 0;
  height: 100%;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: var(--space-10) var(--space-12) var(--space-16);
  /* 内容宽度受限，但滚动容器保持整列 */
  max-width: 1060px;
}

.crumb {
  font-size: var(--text-12);
  color: var(--ink-3);
}

.crumb strong {
  font-weight: 600;
  color: var(--ink);
}

.page-title {
  margin-top: var(--space-6);
  font-size: var(--text-30);
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.25;
}

.page-desc {
  margin-top: var(--space-2);
  font-size: var(--text-13);
  color: var(--ink-2);
  line-height: 1.7;
}

/* 统计条 */
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-top: var(--space-6);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-12);
  overflow: hidden;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
  border-left: 1px solid var(--line);
}

.stat:first-child {
  border-left: 0;
}

.stat-label {
  font-size: var(--text-11);
  color: var(--ink-4);
}

.stat-value {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-20);
  font-weight: 600;
  line-height: 1.2;
}

.stat-value em {
  font-style: normal;
  font-size: var(--text-13);
  font-weight: 500;
  color: var(--ink-2);
}

.stat-link {
  appearance: none;
  border: 0;
  border-left: 1px solid var(--line);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--duration-2) var(--ease-out);
}

.stat-link:hover {
  background: var(--canvas-2);
}

.stat-link .stat-value {
  color: var(--accent);
}

.stat-status.ok {
  color: var(--ok);
}

/* 步骤条 */
.steps {
  display: flex;
  align-items: center;
  margin-top: var(--space-6);
}

.dialog-steps {
  margin: 0 0 var(--space-4);
  padding-bottom: var(--space-4);
  border-bottom: 1px solid var(--line);
}

.step {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.step-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-4);
  font-size: var(--text-11);
  color: var(--ink-3);
  background: var(--surface);
}

.step-label {
  font-size: var(--text-13);
  color: var(--ink-3);
}

.step-line {
  width: var(--space-8);
  height: 1px;
  background: var(--line-strong);
  margin: 0 var(--space-3);
}

.step.active .step-num {
  background: var(--black);
  border-color: var(--black);
  color: var(--ink-inverse);
}

.step.active .step-label {
  color: var(--ink);
  font-weight: 600;
}

/* 入口卡片 */
.action-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-4);
  margin-top: var(--space-4);
}

.action-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-5);
}

.action-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-40);
  height: var(--size-40);
  border-radius: var(--radius-8);
  border: 1px solid var(--line);
  background: var(--canvas-2);
}

.action-body h2 {
  font-size: var(--text-16);
  font-weight: 600;
  letter-spacing: -0.01em;
}

.action-body p {
  margin-top: var(--space-1);
  max-width: 36ch;
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.action-card .btn-black,
.action-card .btn-ghost {
  margin-top: auto;
}

/* 统一录入入口 */
.action-cards--single {
  grid-template-columns: minmax(0, 1fr);
}

.action-card--wide {
  flex-direction: row;
  align-items: center;
  gap: var(--space-4);
}

.action-card--wide .action-body {
  flex: 1;
  min-width: 0;
}

.action-card--wide .action-body p {
  max-width: 60ch;
}

.action-card--wide .btn-black {
  flex: none;
  margin-top: 0;
}

/* 录入方式选择 */
.entry-options {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.entry-option {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--canvas);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out),
    background var(--duration-2) var(--ease-out);
}

.entry-option:hover {
  border-color: var(--ink-4);
  background: var(--canvas-2);
}

.entry-option:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.entry-option-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: var(--size-40);
  height: var(--size-40);
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--canvas-2);
}

.entry-option-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}

.entry-option-head {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.entry-option-head strong {
  font-size: var(--text-14);
  font-weight: 600;
  color: var(--ink);
}

.recommend-tag {
  height: 20px;
  padding: 0 6px;
  border: 1px solid var(--accent-line);
  border-radius: var(--radius-4);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: var(--text-11);
  font-weight: 500;
  line-height: 18px;
}

.entry-option-desc {
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.entry-option-scene {
  font-size: var(--text-11);
  line-height: 1.6;
  color: var(--ink-4);
}

.entry-option-arrow {
  display: inline-flex;
  align-self: center;
  flex: none;
  color: var(--ink-4);
  transition: color var(--duration-2) var(--ease-out);
}

.entry-option:hover .entry-option-arrow {
  color: var(--ink);
}



/* 面板 */
.panel {
  margin-top: var(--space-4);
  padding: var(--space-6);
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
  padding-bottom: var(--space-4);
  border-bottom: 1px solid var(--line);
}

.panel-head h2 {
  font-size: var(--text-16);
  font-weight: 600;
  letter-spacing: -0.01em;
}

.panel-head p {
  margin-top: var(--space-1);
  font-size: var(--text-12);
  color: var(--ink-3);
  line-height: 1.6;
}

.panel-note {
  font-size: var(--text-12);
  color: var(--ink-3);
  white-space: nowrap;
}

.list-tools {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-4);
  flex-wrap: wrap;
}

.list-search {
  flex: 1;
  min-width: 180px;
  height: 36px;
  font-size: var(--text-12);
}

.list-sort {
  width: 120px;
  height: 36px;
  font-size: var(--text-12);
}

.list-empty {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-6) 0;
  font-size: var(--text-13);
  color: var(--ink-3);
}

.selection-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-top: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--accent-line);
  border-radius: var(--radius-6);
  background: var(--accent-soft);
  font-size: var(--text-12);
  color: var(--ink-2);
}

.form-block {
  margin-top: var(--space-4);
}

.form-label {
  display: block;
  margin-bottom: var(--space-2);
  font-size: var(--text-12);
  font-weight: 500;
  color: var(--ink-2);
}

.form-block :deep(.el-input__wrapper),
.form-block :deep(.el-textarea__inner) {
  background: var(--surface);
}

.form-block :deep(.el-textarea__inner) {
  min-height: 0;
  line-height: 1.7;
}

.form-block :deep(.el-input__prefix) {
  color: var(--ink-4);
}

.field-tools {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-2);
}

.field-note {
  font-size: var(--text-11);
  color: var(--ink-4);
}

.tool-sep {
  color: var(--line-strong);
}

.panel-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-4);
  flex-wrap: wrap;
}

.link-btn {
  appearance: none;
  border: 0;
  background: none;
  padding: 0;
  font-size: var(--text-12);
  color: var(--ink-2);
  cursor: pointer;
  transition: color var(--duration-2) var(--ease-out);
}

.link-btn:hover {
  color: var(--accent);
}

/* 提示 */
.notice {
  margin-top: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-left: 2px solid var(--warn);
  border-radius: 0 var(--radius-4) var(--radius-4) 0;
  background: var(--warn-soft);
  font-size: var(--text-12);
  line-height: 1.7;
  color: var(--warn);
}

.notice-title {
  font-weight: 600;
  margin-bottom: var(--space-1);
}

.notice-line {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
}

.notice--info {
  border-left-color: var(--accent);
  background: var(--accent-soft);
  color: var(--ink-2);
  margin: 0 0 var(--space-4);
}

.tag {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 6px;
  border-radius: var(--radius-4);
  border: 1px solid var(--line);
  background: var(--surface);
  font-size: var(--text-11);
  color: var(--ink-2);
  line-height: 1;
  white-space: nowrap;
}

.tag--danger {
  background: var(--danger-soft);
  border-color: var(--danger-line);
  color: var(--danger);
}

.tag--warn {
  background: var(--warn-soft);
  border-color: var(--warn-line);
  color: var(--warn);
}

.tag--ok {
  background: var(--ok-soft);
  border-color: var(--ok-line);
  color: var(--ok);
}

/* 自定义模型 */
.model-panel {
  margin-top: var(--space-4);
}

.model-list {
  margin-top: var(--space-4);
  border-top: 1px solid var(--line);
}

.model-empty {
  padding: var(--space-6) 0;
  text-align: center;
  font-size: var(--text-12);
  color: var(--ink-4);
}

.model-row {
  display: grid;
  grid-template-columns: var(--size-32) minmax(0, 1fr) auto auto;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--line);
}

.model-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  border-radius: var(--radius-6);
  border: 1px solid var(--line);
  background: var(--canvas-2);
}

.model-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.model-name {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
  min-width: 0;
}

.provider-tag {
  flex: none;
  height: 20px;
  padding: 0 6px;
  border: 1px solid var(--line);
  border-radius: var(--radius-4);
  font-size: var(--text-11);
  font-weight: 400;
  line-height: 18px;
  color: var(--ink-3);
}

.model-meta {
  font-size: var(--text-11);
  color: var(--ink-4);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-actions {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}

.model-act {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  color: var(--ink-3);
  cursor: pointer;
  transition: background var(--duration-2) var(--ease-out), color var(--duration-2) var(--ease-out);
}

.model-act:hover:not(:disabled) {
  background: var(--canvas-2);
  color: var(--ink);
}

.model-act:disabled {
  opacity: 0.35;
  cursor: default;
}

.model-foot {
  margin-top: var(--space-3);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.field-help {
  margin-top: var(--space-2);
  font-size: var(--text-11);
  line-height: 1.6;
  color: var(--ink-4);
}

.key-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.key-row :deep(.el-input) {
  flex: 1;
}

.key-saved {
  margin-top: var(--space-2);
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.key-saved.is-empty {
  color: var(--ink-4);
}

.key-mask {
  font-family: var(--font-mono);
  color: var(--ink-2);
}

.key-tip {
  margin-left: var(--space-1);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.test-state {
  margin-top: var(--space-2);
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.test-state.is-ok {
  color: var(--ok);
}

.test-state.is-err {
  color: var(--danger);
}

.advanced {
  margin-top: var(--space-4);
  padding-top: var(--space-3);
  border-top: 1px solid var(--line);
}

.advanced summary {
  font-size: var(--text-12);
  color: var(--ink-2);
  cursor: pointer;
  list-style: none;
}

.advanced summary::-webkit-details-marker {
  display: none;
}

.advanced summary::before {
  content: '+';
  display: inline-block;
  width: var(--size-16);
  color: var(--ink-4);
}

.advanced[open] summary::before {
  content: '−';
}

.adv-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  margin-top: var(--space-3);
  font-size: var(--text-12);
  color: var(--ink-3);
}

.w-full {
  width: 100%;
}

.form-block :deep(.el-select) {
  width: 100%;
}

/* 已入库文档行 */
.library {
  margin-top: var(--space-4);
}

.library-empty {
  padding: var(--space-8) 0;
  text-align: center;
  font-size: var(--text-13);
  color: var(--ink-3);
}

.doc-list {
  margin-top: var(--space-4);
  border-top: 1px solid var(--line);
}

.doc-row {
  display: grid;
  grid-template-columns: var(--size-32) minmax(0, 1fr) auto var(--size-32);
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-3) 0;
  border: 0;
  border-bottom: 1px solid var(--line);
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.doc-row:hover .doc-name {
  color: var(--accent);
}

.doc-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  border-radius: var(--radius-6);
  border: 1px solid var(--line);
  background: var(--canvas-2);
}

.doc-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.doc-name {
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
  transition: color var(--duration-2) var(--ease-out);
}

.doc-meta {
  font-size: var(--text-11);
  color: var(--ink-4);
}

.doc-del {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  padding: 0;
  border: 0;
  background: transparent;
  border-radius: var(--radius-6);
  color: var(--ink-4);
  cursor: pointer;
}

.doc-del:hover {
  background: var(--danger-soft);
}

/* 键值 */
.kv {
  margin-top: var(--space-4);
  border-top: 1px solid var(--line);
}

.kv-row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: var(--space-4);
  align-items: baseline;
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--line);
}

.kv-row dt {
  font-size: var(--text-12);
  color: var(--ink-3);
}

.kv-row dd {
  font-size: var(--text-13);
  color: var(--ink);
}

.kv-path {
  font-family: var(--font-mono);
  font-size: var(--text-12) !important;
  color: var(--ink-2) !important;
  word-break: break-all;
}

/* 下划线 tabs */
.tabs-line {
  display: flex;
  gap: var(--space-4);
}

.tab-line {
  appearance: none;
  border: 0;
  background: none;
  padding: 4px 0 6px;
  font-size: var(--text-13);
  color: var(--ink-3);
  cursor: pointer;
  border-bottom: 2px solid transparent;
  transition: color var(--duration-2) var(--ease-out),
    border-color var(--duration-2) var(--ease-out);
}

.tab-line.on {
  color: var(--ink);
  font-weight: 600;
  border-bottom-color: var(--ink);
}

/* 表格 */
.table {
  --el-table-border-color: var(--line);
  --el-table-header-bg-color: transparent;
  --el-table-row-hover-bg-color: var(--canvas-2);
  --el-table-text-color: var(--ink);
  --el-table-header-text-color: var(--ink-3);
  width: 100%;
  margin-top: var(--space-4);
  font-size: var(--text-12);
}

.table :deep(.el-table__inner-wrapper::before) {
  display: none;
}

.table :deep(th.el-table__cell) {
  height: var(--size-40);
  padding: 0;
  background: transparent;
  border-bottom: 1px solid var(--line-strong) !important;
  font-size: var(--text-11);
  font-weight: 500;
  color: var(--ink-3);
}

.table :deep(td.el-table__cell) {
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--line) !important;
  line-height: 1.6;
}

.table :deep(.el-table__row:last-child td.el-table__cell) {
  border-bottom: 0 !important;
}

.muted {
  color: var(--ink-4);
}

.review-cell {
  font-size: var(--text-12);
  line-height: 1.4;
}

.review-cell-time {
  color: var(--ink-4);
  font-size: var(--text-11);
}

/* 弹窗 */
.preview-meta {
  font-size: var(--text-12);
  color: var(--ink-3);
  margin-bottom: var(--space-3);
}

.preview-section {
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--line);
}

.preview-section:last-child {
  border-bottom: 0;
}

.preview-section-name {
  font-size: var(--text-13);
  font-weight: 600;
  margin-bottom: var(--space-1);
}

.preview-section-text {
  font-size: var(--text-13);
  line-height: 1.8;
  color: var(--ink-2);
  white-space: pre-wrap;
}

.review-dialog {
  max-height: 60vh;
  overflow-y: auto;
}

.review-context {
  padding: var(--space-3) var(--space-4);
  border-left: 2px solid var(--line-strong);
  border-radius: 0 var(--radius-4) var(--radius-4) 0;
  background: var(--canvas-2);
  margin-bottom: var(--space-4);
  max-height: 160px;
  overflow-y: auto;
}

.review-context-line {
  display: flex;
  gap: var(--space-2);
  align-items: baseline;
  font-size: var(--text-13);
  line-height: 1.7;
  color: var(--ink-2);
}

.review-context-line + .review-context-line {
  margin-top: var(--space-2);
}

.review-context-line .mono-label {
  flex-shrink: 0;
  letter-spacing: 0;
  color: var(--ink-3);
}

.field-gap {
  margin-top: var(--space-4);
}

/* ---------- 响应式 ---------- */
@media (max-width: 1100px) {
  .content {
    padding: var(--space-8) var(--space-8) var(--space-12);
  }
}

@media (max-width: 860px) {
  .topbar {
    height: 56px;
    padding: 0 var(--space-5);
  }
  .brand-en,
  .brand-divider {
    display: none;
  }
  .admin {
    height: 100dvh;
  }
  .shell {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
  }
  /* 栏目改为横向标签条 */
  .rail {
    flex-direction: row;
    align-items: center;
    gap: var(--space-1);
    padding: var(--space-2) var(--space-4);
    border-right: 0;
    border-bottom: 1px solid var(--line);
    min-height: 0;
    overflow-x: auto;
  }
  .rail-label {
    display: none;
  }
  .nav-item {
    width: auto;
    flex: 0 0 auto;
    margin-bottom: 0;
    padding: 0 var(--space-3);
  }
  .nav-item.active::before {
    display: none;
  }
  .nav-item.active {
    box-shadow: inset 0 -2px 0 var(--ink);
  }
  .rail-foot {
    display: none;
  }
  .content {
    padding: var(--space-5) var(--space-4) var(--space-10);
    max-width: none;
  }
  .page-title {
    margin-top: var(--space-4);
    font-size: 24px;
  }
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    margin-top: var(--space-4);
  }
  .stat {
    padding: var(--space-3) var(--space-3);
  }
  .stat:nth-child(3) {
    border-left: 0;
    border-top: 1px solid var(--line);
  }
  .stat:nth-child(4) {
    border-top: 1px solid var(--line);
  }
  .stat-value {
    font-size: var(--text-16);
  }
  .steps {
    flex-wrap: wrap;
    row-gap: var(--space-2);
    margin-top: var(--space-4);
  }
  .action-cards {
    grid-template-columns: minmax(0, 1fr);
  }
  .action-card {
    padding: var(--space-4);
  }
  .action-card--wide {
    flex-direction: column;
    align-items: flex-start;
  }
  .action-card--wide .btn-black {
    margin-top: var(--space-1);
  }
  .panel {
    padding: var(--space-4);
  }
  .panel-head {
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-2);
  }
  .panel-head .chip {
    order: 3;
  }
  .doc-row {
    grid-template-columns: var(--size-32) minmax(0, 1fr) auto;
  }
  .doc-row .chip {
    display: none;
  }
  .model-row {
    grid-template-columns: var(--size-32) minmax(0, 1fr) auto;
  }
  .model-row .chip {
    display: none;
  }
  .admin :deep(.el-input__inner),
  .admin :deep(.el-textarea__inner) {
    font-size: var(--text-16);
  }
  .table {
    font-size: var(--text-11);
  }
}

@media (max-width: 420px) {
  .content {
    padding: var(--space-4) var(--space-3) var(--space-8);
  }
  .stat {
    padding: var(--space-3) var(--space-2);
  }
  .stat-value {
    font-size: var(--text-15);
  }
  .stat-value em {
    font-size: var(--text-11);
  }
  .step-line {
    width: var(--space-4);
    margin: 0 var(--space-2);
  }
}
</style>
