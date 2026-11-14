<template>
  <div>
    <div class="card">
      <div class="toolbar">
        <el-button type="primary" icon="MagicStick" :disabled="!requirements.length" @click="genDialog = true">
          {{ cases.length ? '重新生成测试用例' : '生成测试用例' }}
        </el-button>
        <el-button icon="Plus" :disabled="!requirements.length" @click="openEditor(null)">新增用例</el-button>
        <el-divider direction="vertical" />
        <el-select v-model="filters.req" placeholder="关联需求" clearable size="default" class="w160">
          <el-option v-for="r in requirements" :key="r.req_id" :label="`${r.req_id} ${r.data.title}`" :value="r.req_id" />
        </el-select>
        <el-select v-model="filters.type" placeholder="测试类型" clearable class="w120">
          <el-option v-for="t in SCENARIO_TYPES" :key="t.value" :label="t.label" :value="t.value" />
        </el-select>
        <el-select v-model="filters.status" placeholder="状态" clearable class="w120">
          <el-option v-for="(s, k) in CASE_STATUS" :key="k" :label="s.label" :value="k" />
        </el-select>
        <el-checkbox v-model="filters.toConfirm">仅看待确认</el-checkbox>
        <el-input v-model="filters.q" placeholder="搜索名称 / 步骤 / 预期" clearable prefix-icon="Search" class="w220" />
      </div>
      <div class="chips">
        <span class="chip">共 <b>{{ cases.length }}</b> 条</span>
        <span v-for="t in SCENARIO_TYPES" :key="t.value" class="chip" :style="{ borderColor: t.color, color: t.color }">
          {{ t.label }} {{ typeCount(t.value) }}</span>
        <span class="chip warn">待确认 {{ cases.filter((c) => c.data.certainty === 'to_confirm').length }}</span>
        <span class="chip muted">重复 {{ cases.filter((c) => c.data.status === 'duplicate').length }}</span>
        <span class="chip warn">待复核 {{ cases.filter((c) => c.data.status === 'needs_review').length }}</span>
      </div>
    </div>

    <div class="card">
      <el-tabs v-model="tab">
        <el-tab-pane :label="`测试用例（${filtered.length}）`" name="cases">
          <el-table v-loading="loading" :data="filtered" row-key="pk" size="small" stripe
                    :row-class-name="({ row }) => row.data.status" empty-text="暂无测试用例">
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="expand">
                  <el-row :gutter="20">
                    <el-col :md="12">
                      <div class="field-label">前置条件</div>
                      <ul class="item-list"><li v-for="(p, i) in row.data.preconditions" :key="i">{{ p }}</li></ul>
                      <div class="field-label">测试步骤</div>
                      <ol class="item-list"><li v-for="(s, i) in row.data.steps" :key="i">{{ s }}</li></ol>
                    </el-col>
                    <el-col :md="12">
                      <div class="field-label">输入数据</div>
                      <el-descriptions v-if="row.data.test_data.length" :column="1" size="small" border>
                        <el-descriptions-item v-for="d in row.data.test_data" :key="d.name" :label="d.name">{{ d.value }}</el-descriptions-item>
                      </el-descriptions>
                      <span v-else class="muted">—</span>
                      <div class="field-label">预期结果</div>
                      <div>{{ row.data.expected_result }}</div>
                      <template v-if="row.data.review_notes.length">
                        <div class="field-label">审查意见</div>
                        <ul class="item-list warn-text"><li v-for="(n, i) in row.data.review_notes" :key="i">{{ n }}</li></ul>
                      </template>
                      <div v-if="row.data.duplicate_of" class="field-label">与 {{ row.data.duplicate_of }} 重复</div>
                      <div v-if="row.data.scenario_id" class="field-label">来源场景：{{ row.data.scenario_id }}</div>
                    </el-col>
                  </el-row>
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="data.id" label="编号" width="82" class-name="mono" />
            <el-table-column label="测试名称" min-width="220">
              <template #default="{ row }">{{ row.data.title }}</template>
            </el-table-column>
            <el-table-column label="关联需求" width="130">
              <template #default="{ row }">
                <el-tag v-for="r in row.data.requirement_ids" :key="r" size="small" effect="plain" class="mr">{{ r }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="类型" width="86">
              <template #default="{ row }">
                <el-tag size="small" effect="dark" :color="typeColor(row.data.type)" class="type-tag">{{ typeLabel(row.data.type) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="预期结果" min-width="240" show-overflow-tooltip>
              <template #default="{ row }">{{ row.data.expected_result }}</template>
            </el-table-column>
            <el-table-column label="优先级" width="70">
              <template #default="{ row }"><el-tag size="small" :type="PRIORITY[row.data.priority].tag">{{ PRIORITY[row.data.priority].label }}</el-tag></template>
            </el-table-column>
            <el-table-column label="确定性" width="80">
              <template #default="{ row }"><el-tag size="small" effect="plain" :type="CERTAINTY[row.data.certainty].tag">{{ CERTAINTY[row.data.certainty].label }}</el-tag></template>
            </el-table-column>
            <el-table-column label="状态" width="80">
              <template #default="{ row }"><el-tag size="small" :type="CASE_STATUS[row.data.status].tag">{{ CASE_STATUS[row.data.status].label }}</el-tag></template>
            </el-table-column>
            <el-table-column label="来源" width="90">
              <template #default="{ row }"><span class="muted">{{ SOURCE[row.data.source] || row.data.source }}{{ row.data.round ? ` R${row.data.round}` : '' }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="96" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" icon="Edit" @click="openEditor(row)" />
                <el-popconfirm title="删除该用例？" @confirm="remove(row)">
                  <template #reference><el-button link type="danger" icon="Delete" /></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`测试场景（${scenarios.length}）`" name="scenarios">
          <el-table :data="scenarios" size="small" stripe empty-text="暂无测试场景">
            <el-table-column prop="data.id" label="场景编号" width="110" class-name="mono" />
            <el-table-column label="需求" width="120">
              <template #default="{ row }">{{ row.data.requirement_ids.join('、') }}</template>
            </el-table-column>
            <el-table-column label="类型" width="86">
              <template #default="{ row }"><el-tag size="small" effect="dark" :color="typeColor(row.data.type)" class="type-tag">{{ typeLabel(row.data.type) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="设计方法" width="120">
              <template #default="{ row }">{{ METHODS[row.data.design_method] || row.data.design_method }}</template>
            </el-table-column>
            <el-table-column label="场景" min-width="200">
              <template #default="{ row }">
                <div>{{ row.data.title }}</div>
                <div class="muted">{{ row.data.conditions.join('；') }}</div>
              </template>
            </el-table-column>
            <el-table-column label="预期结果" min-width="200">
              <template #default="{ row }">{{ row.data.expected_outcome }}</template>
            </el-table-column>
            <el-table-column label="依据" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.data.basis }}</template>
            </el-table-column>
            <el-table-column label="确定性" width="88">
              <template #default="{ row }"><el-tag size="small" effect="plain" :type="CERTAINTY[row.data.certainty].tag">{{ CERTAINTY[row.data.certainty].label }}</el-tag></template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>

    <el-dialog v-model="genDialog" title="生成测试用例" width="560px" align-center>
      <el-form label-position="top">
        <el-form-item label="生成范围">
          <el-radio-group v-model="gen.scope">
            <el-radio value="all">全部需求（保留手工用例）</el-radio>
            <el-radio value="some">指定需求</el-radio>
          </el-radio-group>
          <el-select v-if="gen.scope === 'some'" v-model="gen.ids" multiple class="full" placeholder="选择需要重新生成的需求">
            <el-option v-for="r in requirements" :key="r.req_id" :label="`${r.req_id} ${r.data.title}`" :value="r.req_id" />
          </el-select>
        </el-form-item>
        <el-form-item label="生成策略">
          <div class="opts">
            <el-checkbox v-model="gen.use_quality_check">结合需求质量问题（相关场景标记为待确认）</el-checkbox>
            <el-checkbox v-model="gen.use_review">第三阶段一致性检查与遗漏补充</el-checkbox>
            <el-checkbox v-model="gen.use_coverage_feedback">覆盖反馈：自动补充未覆盖 / 部分覆盖需求</el-checkbox>
          </div>
        </el-form-item>
        <el-alert type="info" :closable="false" show-icon
                  title="三阶段生成：结构化需求 + 设计建议 → 测试场景 → 标准测试用例 → 一致性检查；每条需求并行处理。" />
      </el-form>
      <template #footer>
        <el-button @click="genDialog = false">取消</el-button>
        <el-button type="primary" @click="generate">开始生成</el-button>
      </template>
    </el-dialog>

    <CaseEditor v-model="editorOpen" :test-case="editingCase?.data" :requirements="requirements" @save="saveCase" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import { runJob } from '../composables/useJob'
import CaseEditor from '../components/CaseEditor.vue'
import { CASE_STATUS, CERTAINTY, PRIORITY, SCENARIO_TYPES, SOURCE, typeColor, typeLabel } from '../utils/labels'

const props = defineProps({ project: Object })
const emit = defineEmits(['refresh'])

const METHODS = { equivalence_partitioning: '等价类划分', boundary_value: '边界值分析', decision_table: '决策表',
  state_transition: '状态迁移', error_guessing: '错误推测', scenario: '场景法' }

const cases = ref([])
const scenarios = ref([])
const requirements = ref([])
const loading = ref(true)
const tab = ref('cases')
const filters = reactive({ req: '', type: '', status: '', toConfirm: false, q: '' })
const genDialog = ref(false)
const gen = reactive({ scope: 'all', ids: [], use_quality_check: true, use_review: true, use_coverage_feedback: true })
const editorOpen = ref(false)
const editingCase = ref(null)

const typeCount = (t) => cases.value.filter((c) => c.data.type === t && c.data.status !== 'duplicate').length
const filtered = computed(() => cases.value.filter(({ data: c }) => {
  if (filters.req && !c.requirement_ids.includes(filters.req)) return false
  if (filters.type && c.type !== filters.type) return false
  if (filters.status && c.status !== filters.status) return false
  if (filters.toConfirm && c.certainty !== 'to_confirm') return false
  if (filters.q) {
    const hay = [c.title, c.expected_result, ...c.steps].join(' ')
    if (!hay.includes(filters.q)) return false
  }
  return true
}))

async function load() {
  loading.value = true
  try {
    ;[cases.value, scenarios.value, requirements.value] = await Promise.all([
      api.cases(props.project.id), api.scenarios(props.project.id), api.requirements(props.project.id)])
  } finally {
    loading.value = false
  }
}

async function generate() {
  if (gen.scope === 'some' && !gen.ids.length) return ElMessage.warning('请选择需求')
  if (gen.scope === 'all' && cases.value.some((c) => c.data.source !== 'manual')) {
    try {
      await ElMessageBox.confirm('将替换所有自动生成的测试用例（手工用例保留），是否继续？', '提示', { type: 'warning' })
    } catch {
      return
    }
  }
  genDialog.value = false
  const { scope, ids, ...options } = gen
  await runJob(() => api.generate({ project_id: props.project.id, requirement_ids: scope === 'some' ? ids : null, options }), {
    title: '测试用例生成',
    onDone: async () => { await load(); emit('refresh') },
  })
}

function openEditor(row) {
  editingCase.value = row
  editorOpen.value = true
}
async function saveCase(data) {
  if (editingCase.value) await api.updateCase(editingCase.value.pk, data)
  else await api.createCase({ project_id: props.project.id, data })
  editorOpen.value = false
  ElMessage.success('已保存')
  await load()
  emit('refresh')
}
async function remove(row) {
  await api.deleteCase(row.pk)
  await load()
  emit('refresh')
}

onMounted(load)
</script>

<style scoped>
.w120 { width: 120px; }
.w160 { width: 180px; }
.w220 { width: 220px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.chip { font-size: 12px; border: 1px solid #d1d5db; border-radius: 12px; padding: 2px 10px; }
.chip.warn { border-color: #f59e0b; color: #b45309; }
.expand { padding: 4px 48px 8px; }
.mr { margin: 0 4px 2px 0; }
.type-tag { border: none; }
.warn-text { color: #b45309; }
.full { width: 100%; margin-top: 8px; }
.opts { display: flex; flex-direction: column; }
:deep(.el-table .duplicate) { opacity: .5; }
:deep(.el-table .needs_review td:first-child) { box-shadow: inset 3px 0 #f59e0b; }
</style>
