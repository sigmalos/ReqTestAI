<template>
  <div>
    <!-- 原始需求 -->
    <div class="card">
      <div class="card-title">
        <span><el-icon><EditPen /></el-icon> 原始需求</span>
        <div class="toolbar">
          <template v-if="editing">
            <el-button size="small" @click="editing = false">取消</el-button>
            <el-button size="small" type="primary" @click="saveText">保存</el-button>
          </template>
          <template v-else>
            <el-upload :show-file-list="false" accept=".txt,.md,.markdown" :http-request="uploadDoc">
              <el-button size="small" icon="Upload">替换文档</el-button>
            </el-upload>
            <el-button size="small" icon="Edit" @click="startEdit">编辑</el-button>
          </template>
          <el-button type="primary" icon="MagicStick" :disabled="!project.raw_text.trim()" @click="analyze(false)">
            {{ requirements.length ? '重新分析' : '开始需求分析' }}
          </el-button>
          <el-button v-if="answeredCount || project.clarifications.length" type="success" icon="RefreshRight"
                     @click="analyze(true)">带澄清重新分析（{{ answeredCount + project.clarifications.length }}）</el-button>
        </div>
      </div>
      <el-input v-if="editing" v-model="text" type="textarea" :rows="10" />
      <pre v-else class="raw-text raw">{{ project.raw_text || '（暂无需求文本，请点击编辑输入）' }}</pre>
      <el-collapse v-if="project.clarifications.length" class="clar">
        <el-collapse-item :title="`澄清记录（${project.clarifications.length} 条，已作为原文明确信息参与分析）`">
          <div v-for="(c, i) in project.clarifications" :key="i" class="clar-item">
            <div><b>问：</b>{{ c.question }}</div>
            <div><b>答：</b>{{ c.answer }}</div>
          </div>
        </el-collapse-item>
      </el-collapse>
    </div>

    <el-empty v-if="!loading && !requirements.length" description="尚未进行需求分析" class="card" />

    <template v-else>
      <!-- 概览 -->
      <div class="grid stats-grid card">
        <div class="stat"><span class="value">{{ requirements.length }}</span><span class="label">结构化需求</span></div>
        <div class="stat"><span class="value">{{ itemStats.explicit }}</span><span class="label">原文明确条目</span></div>
        <div class="stat"><span class="value warn">{{ itemStats.inferred }}</span><span class="label">模型推断条目</span></div>
        <div class="stat"><span class="value danger">{{ itemStats.to_confirm }}</span><span class="label">待确认条目</span></div>
        <div class="stat"><span class="value danger">{{ openIssues }}</span><span class="label">待处理问题</span></div>
        <div class="stat"><span class="value">{{ verified }}/{{ requirements.length }}</span><span class="label">来源已核验</span></div>
      </div>

      <el-row :gutter="16" class="main-row">
        <!-- 结构化需求 -->
        <el-col :xs="24" :lg="14">
          <div class="card">
            <div class="card-title">
              <span><el-icon><Tickets /></el-icon> 结构化需求模型</span>
              <div class="toolbar">
                <el-radio-group v-model="view" size="small">
                  <el-radio-button value="card">卡片</el-radio-button>
                  <el-radio-button value="json">JSON</el-radio-button>
                </el-radio-group>
                <el-button size="small" icon="Plus" @click="openEditor(null)">新增需求</el-button>
                <el-button size="small" type="primary" icon="Right" @click="$router.push(`/projects/${project.id}/testcases`)">
                  去生成测试用例</el-button>
              </div>
            </div>
            <pre v-if="view === 'json'" class="mono json">{{ JSON.stringify({ requirements: requirements.map((r) => r.data) }, null, 2) }}</pre>
            <el-collapse v-else v-model="expanded" v-loading="loading">
              <el-collapse-item v-for="r in requirements" :key="r.id" :name="r.id">
                <template #title>
                  <div class="req-head">
                    <span class="mono rid">{{ r.req_id }}</span>
                    <span class="rtitle">{{ r.data.title || r.data.description }}</span>
                    <el-tag size="small" effect="plain">{{ REQ_TYPES[r.data.type] }}</el-tag>
                    <el-tag size="small" :type="CONFIRM_STATUS[r.confirm_status].tag">{{ CONFIRM_STATUS[r.confirm_status].label }}</el-tag>
                    <el-tag v-if="issueCount(r.req_id)" size="small" type="danger" effect="plain">{{ issueCount(r.req_id) }} 个问题</el-tag>
                    <el-tag size="small" type="info" effect="plain">{{ r.case_count }} 用例</el-tag>
                  </div>
                </template>
                <div class="req-body" :class="{ rejected: r.confirm_status === 'rejected' }">
                  <p class="desc">{{ r.data.description }}
                    <el-tag size="small" :type="CERTAINTY[r.data.certainty].tag" effect="plain">{{ CERTAINTY[r.data.certainty].label }}</el-tag>
                  </p>
                  <div class="source">
                    <el-icon><Paperclip /></el-icon>
                    原文：<span>{{ r.data.source_text || '—' }}</span>
                    <el-tag v-if="!r.source_verified" size="small" type="warning">来源未在原文中找到</el-tag>
                  </div>
                  <el-row :gutter="16">
                    <el-col :sm="12">
                      <ItemList label="前置条件" :items="r.data.preconditions" />
                      <ItemList label="业务规则" :items="r.data.business_rules" />
                      <ItemList label="约束条件" :items="r.data.constraints" />
                    </el-col>
                    <el-col :sm="12">
                      <ItemList label="预期行为" :items="r.data.expected_behavior" />
                      <ItemList label="异常处理" :items="r.data.error_handling" />
                      <div v-if="r.data.inputs.length">
                        <div class="field-label">输入参数</div>
                        <div class="inputs">
                          <el-tag v-for="f in r.data.inputs" :key="f.name" size="small" effect="plain" class="input-tag">
                            {{ f.name }} · {{ f.data_type }}{{ rangeText(f) }}
                          </el-tag>
                        </div>
                      </div>
                    </el-col>
                  </el-row>
                  <ItemList v-if="r.data.open_questions.length" label="分析时发现的待澄清问题" :items="r.data.open_questions" />
                  <div v-if="r.data.depends_on.length" class="field-label">依赖：{{ r.data.depends_on.join('、') }}</div>
                  <div class="req-actions">
                    <el-button size="small" icon="Edit" @click="openEditor(r)">编辑</el-button>
                    <el-button v-if="r.confirm_status !== 'confirmed'" size="small" type="success" plain icon="Check"
                               @click="setStatus(r, 'confirmed')">确认</el-button>
                    <el-button v-if="r.confirm_status !== 'rejected'" size="small" type="warning" plain icon="Hide"
                               @click="setStatus(r, 'rejected')">排除（不计入覆盖）</el-button>
                    <el-button v-else size="small" plain @click="setStatus(r, 'unconfirmed')">恢复</el-button>
                    <el-popconfirm title="删除该需求？关联关系将一并删除" @confirm="removeReq(r)">
                      <template #reference><el-button size="small" type="danger" link icon="Delete">删除</el-button></template>
                    </el-popconfirm>
                  </div>
                </div>
              </el-collapse-item>
            </el-collapse>
          </div>
        </el-col>

        <!-- 质量问题 -->
        <el-col :xs="24" :lg="10">
          <div class="card issues-card">
            <div class="card-title">
              <span><el-icon><Warning /></el-icon> 需求质量问题与澄清建议</span>
              <el-select v-model="issueFilter" size="small" class="filter">
                <el-option label="全部" value="all" />
                <el-option label="待处理" value="open" />
                <el-option v-for="(t, k) in ISSUE_TYPES" :key="k" :label="t.label" :value="k" />
              </el-select>
            </div>
            <el-empty v-if="!filteredIssues.length" description="没有需求问题" :image-size="80" />
            <div v-for="i in filteredIssues" :key="i.id" class="issue" :class="i.status">
              <div class="issue-head">
                <span class="mono">{{ i.issue_id }}</span>
                <el-tag size="small" :type="ISSUE_TYPES[i.type]?.tag">{{ ISSUE_TYPES[i.type]?.label }}</el-tag>
                <el-tag size="small" :type="PRIORITY[i.severity]?.tag" effect="plain">严重度 {{ PRIORITY[i.severity]?.label }}</el-tag>
                <span class="mono muted">{{ i.requirement_id || '全局' }}</span>
                <el-tag size="small" effect="plain" type="info">{{ i.source === 'rule' ? '规则检查' : 'LLM 检查' }}</el-tag>
                <el-tag size="small" class="status" :type="ISSUE_STATUS[i.status].tag">{{ ISSUE_STATUS[i.status].label }}</el-tag>
              </div>
              <p class="issue-desc">{{ i.description }}</p>
              <p v-if="i.evidence" class="evidence">“{{ i.evidence }}”</p>
              <ul v-if="i.clarification_questions.length" class="item-list questions">
                <li v-for="(q, k) in i.clarification_questions" :key="k">{{ q }}</li>
              </ul>
              <el-input v-model="answers[i.id]" type="textarea" autosize size="small" placeholder="填写需求方的澄清答复…" />
              <div class="issue-actions">
                <el-button size="small" type="primary" plain :disabled="!answers[i.id]?.trim()" @click="answer(i)">保存答复</el-button>
                <el-button v-if="i.status !== 'ignored'" size="small" link @click="setIssue(i, 'ignored')">忽略</el-button>
                <el-button v-else size="small" link @click="setIssue(i, 'open')">恢复</el-button>
              </div>
            </div>
          </div>
        </el-col>
      </el-row>
    </template>

    <RequirementEditor v-model="editorOpen" :requirement="editing_req?.data" :requirement-ids="requirements.map((r) => r.req_id)"
                       :saving="saving" @save="saveReq" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { runJob } from '../composables/useJob'
import ItemList from '../components/ItemList.vue'
import RequirementEditor from '../components/RequirementEditor.vue'
import { CERTAINTY, CONFIRM_STATUS, ISSUE_STATUS, ISSUE_TYPES, PRIORITY, REQ_TYPES } from '../utils/labels'

const props = defineProps({ project: Object })
const emit = defineEmits(['refresh'])

const requirements = ref([])
const issues = ref([])
const loading = ref(true)
const editing = ref(false)
const text = ref('')
const view = ref('card')
const expanded = ref([])
const issueFilter = ref('all')
const answers = reactive({})
const editorOpen = ref(false)
const editing_req = ref(null)
const saving = ref(false)

const openIssues = computed(() => issues.value.filter((i) => i.status === 'open').length)
const answeredCount = computed(() => issues.value.filter((i) => i.status === 'answered').length)
const verified = computed(() => requirements.value.filter((r) => r.source_verified).length)
const itemStats = computed(() => {
  const s = { explicit: 0, inferred: 0, to_confirm: 0 }
  for (const r of requirements.value) {
    for (const k of ['preconditions', 'business_rules', 'constraints', 'expected_behavior', 'error_handling']) {
      for (const it of r.data[k]) s[it.certainty]++
    }
  }
  return s
})
const filteredIssues = computed(() => issues.value.filter((i) =>
  issueFilter.value === 'all' ? true : issueFilter.value === 'open' ? i.status === 'open' : i.type === issueFilter.value))
const issueCount = (rid) => issues.value.filter((i) => i.requirement_id === rid && i.status === 'open').length
const rangeText = (f) => {
  if (f.min_value == null && f.max_value == null) return f.allowed_values?.length ? ` ∈ {${f.allowed_values.join(',')}}` : ''
  return ` [${f.min_value ?? '-∞'}, ${f.max_value ?? '+∞'}]`
}

async function load() {
  loading.value = true
  try {
    ;[requirements.value, issues.value] = await Promise.all([api.requirements(props.project.id), api.issues(props.project.id)])
    for (const i of issues.value) answers[i.id] = i.answer
    if (!expanded.value.length) expanded.value = requirements.value.slice(0, 2).map((r) => r.id)
  } finally {
    loading.value = false
  }
}

function startEdit() {
  text.value = props.project.raw_text
  editing.value = true
}
async function saveText() {
  await api.updateProject(props.project.id, { raw_text: text.value })
  editing.value = false
  ElMessage.success('已保存，可点击“重新分析”更新需求模型')
  emit('refresh')
}
async function uploadDoc({ file }) {
  const fd = new FormData()
  fd.append('file', file)
  await fetch(`/api/projects/${props.project.id}/document`, { method: 'POST', body: fd }).then((r) => {
    if (!r.ok) throw new Error('上传失败')
  }).catch((e) => ElMessage.error(e.message))
  emit('refresh')
}

async function analyze(useClarifications) {
  if (props.project.stats.test_cases) {
    try {
      await ElMessageBox.confirm('重新分析会重建需求编号，并清空现有的测试场景与测试用例，是否继续？', '提示', { type: 'warning' })
    } catch {
      return
    }
  }
  await runJob(() => api.analyze({ project_id: props.project.id, use_clarifications: useClarifications }), {
    title: '需求分析',
    onDone: async () => {
      expanded.value = []
      emit('refresh')
      await load()
    },
  })
}

async function answer(i) {
  const r = await api.updateIssue(i.id, { answer: answers[i.id] })
  Object.assign(i, r)
  ElMessage.success('已保存答复，可“带澄清重新分析”')
}
async function setIssue(i, status) {
  Object.assign(i, await api.updateIssue(i.id, { status }))
  emit('refresh')
}

function openEditor(r) {
  editing_req.value = r
  editorOpen.value = true
}
async function saveReq(data) {
  saving.value = true
  try {
    if (editing_req.value) await api.updateRequirement(editing_req.value.id, { data })
    else await api.createRequirement({ project_id: props.project.id, data })
    editorOpen.value = false
    ElMessage.success('需求已保存')
    await load()
    emit('refresh')
  } finally {
    saving.value = false
  }
}
async function setStatus(r, status) {
  Object.assign(r, await api.updateRequirement(r.id, { confirm_status: status }))
}
async function removeReq(r) {
  await api.deleteRequirement(r.id)
  await load()
  emit('refresh')
}

onMounted(load)
</script>

<style scoped>
.raw { background: #f8fafc; border-radius: 8px; padding: 12px 14px; margin: 0; max-height: 260px; overflow: auto; font-size: 14px; }
.clar { margin-top: 10px; }
.clar-item { padding: 6px 0; border-bottom: 1px dashed #e5e7eb; font-size: 13px; }
.stats-grid { grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); margin-top: 16px; }
.value.warn { color: #d97706; }
.value.danger { color: #dc2626; }
.main-row { margin-top: 16px; }
.main-row > .el-col { margin-bottom: 16px; }
.req-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; overflow: hidden; }
.rid { color: var(--brand); font-weight: 700; }
.rtitle { font-weight: 600; max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.req-body { padding: 0 4px 4px; }
.req-body.rejected { opacity: .55; }
.desc { margin: 0 0 6px; font-size: 14px; }
.source { font-size: 12px; color: #6b7280; display: flex; align-items: center; gap: 4px; flex-wrap: wrap; background: #f8fafc; padding: 4px 8px; border-radius: 6px; }
.source span { color: #374151; }
.inputs { display: flex; flex-wrap: wrap; gap: 4px; }
.req-actions { margin-top: 10px; display: flex; gap: 6px; flex-wrap: wrap; }
.json { max-height: 640px; overflow: auto; background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; font-size: 12px; }
.issues-card { max-height: calc(100vh - 140px); overflow: auto; position: sticky; top: 72px; }
.filter { width: 110px; }
.issue { border: 1px solid #eef0f3; border-left: 4px solid #ef4444; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; }
.issue.answered, .issue.resolved { border-left-color: #22c55e; }
.issue.ignored { border-left-color: #cbd5e1; opacity: .6; }
.issue-head { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 12px; }
.issue-head .status { margin-left: auto; }
.issue-desc { margin: 8px 0 4px; font-size: 14px; }
.evidence { margin: 0 0 6px; font-size: 12px; color: #6b7280; font-style: italic; }
.questions { font-size: 13px; color: #1f6fb2; margin-bottom: 8px; }
.issue-actions { margin-top: 6px; display: flex; gap: 4px; }
</style>
