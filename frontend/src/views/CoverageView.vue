<template>
  <div v-loading="loading">
    <el-empty v-if="cov && !cov.total_requirements" description="还没有结构化需求，请先进行需求分析" class="card" />
    <template v-else-if="cov">
      <div class="grid stats-grid">
        <div class="card stat"><span class="value">{{ cov.total_requirements }}</span><span class="label">有效需求总数</span></div>
        <div class="card stat"><span class="value ok">{{ cov.covered_requirements }}</span><span class="label">已覆盖需求</span></div>
        <div class="card stat"><span class="value danger">{{ cov.uncovered_requirements.length }}</span><span class="label">未覆盖需求</span></div>
        <div class="card stat"><span class="value warn">{{ cov.partial_requirements.length }}</span><span class="label">部分覆盖需求</span></div>
        <div class="card stat"><span class="value">{{ cov.valid_cases }}</span><span class="label">有效测试用例</span></div>
        <div class="card stat"><span class="value warn">{{ cov.to_confirm_cases }}</span><span class="label">待确认用例</span></div>
      </div>

      <el-row :gutter="16" class="row">
        <el-col :xs="24" :md="8">
          <div class="card">
            <div class="card-title">覆盖率
              <el-tooltip content="需求条目覆盖率 = 至少关联一条有效用例的需求数 / 有效需求总数；场景类型覆盖率衡量每条需求应具备的场景类型是否齐全">
                <el-icon><QuestionFilled /></el-icon>
              </el-tooltip>
            </div>
            <EChart :option="gaugeOption" height="260px" />
          </div>
        </el-col>
        <el-col :xs="24" :md="8">
          <div class="card">
            <div class="card-title">测试场景类型分布</div>
            <EChart :option="pieOption" height="260px" />
          </div>
        </el-col>
        <el-col :xs="24" :md="8">
          <div class="card">
            <div class="card-title">用例来源</div>
            <EChart :option="sourceOption" height="260px" />
          </div>
        </el-col>
      </el-row>

      <div class="card">
        <div class="card-title">
          <span>需求 × 场景类型追踪矩阵</span>
          <div class="toolbar">
            <span class="legend"><i class="cell ok" />已覆盖</span>
            <span class="legend"><i class="cell miss" />应覆盖但缺失</span>
            <span class="legend"><i class="cell extra" />额外覆盖</span>
            <el-button type="primary" icon="MagicStick" :disabled="!needSupplement" @click="supplement">
              覆盖反馈补充（{{ cov.uncovered_requirements.length + cov.partial_requirements.length }}）
            </el-button>
          </div>
        </div>
        <el-table :data="cov.items" size="small" border>
          <el-table-column prop="requirement_id" label="需求编号" width="96" class-name="mono" fixed />
          <el-table-column prop="title" label="需求" min-width="180" show-overflow-tooltip />
          <el-table-column v-for="t in SCENARIO_TYPES" :key="t.value" :label="t.label" width="86" align="center">
            <template #default="{ row }">
              <span class="cell" :class="cellClass(row, t.value)">{{ countOf(row.requirement_id, t.value) || (row.expected_types.includes(t.value) ? '✗' : '') }}</span>
            </template>
          </el-table-column>
          <el-table-column label="关联测试用例" min-width="220">
            <template #default="{ row }">
              <span class="mono small">{{ row.case_ids.join('、') || '无' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="覆盖状态" width="96" fixed="right">
            <template #default="{ row }">
              <el-tag size="small" :type="COVERAGE_STATUS[row.status].tag">{{ COVERAGE_STATUS[row.status].label }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
        <p class="muted note">注：需求条目覆盖率只说明需求存在关联用例，不等同于代码语句覆盖率或分支覆盖率；因此额外统计场景类型覆盖情况。</p>
      </div>

      <div v-if="stats" class="card">
        <div class="card-title">LLM 调用统计</div>
        <el-table :data="statRows" size="small">
          <el-table-column prop="stage" label="阶段" width="160" />
          <el-table-column prop="calls" label="调用次数" />
          <el-table-column prop="attempts" label="总尝试（含修正）" />
          <el-table-column prop="failed" label="失败" />
          <el-table-column prop="prompt_tokens" label="输入 tokens" />
          <el-table-column prop="completion_tokens" label="输出 tokens" />
          <el-table-column prop="latency_s" label="累计耗时 (s)" />
        </el-table>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { runJob } from '../composables/useJob'
import EChart from '../components/EChart.vue'
import { COVERAGE_STATUS, SCENARIO_TYPES, SOURCE } from '../utils/labels'

const props = defineProps({ project: Object })
const emit = defineEmits(['refresh'])
const cov = ref(null)
const cases = ref([])
const stats = ref(null)
const loading = ref(true)

const STAGES = { analysis: '需求理解', quality: '质量检查', scenario: '场景生成', testcase: '用例生成', review: '一致性检查',
  supplement: '覆盖补充', direct: '直接生成' }

const valid = computed(() => cases.value.filter((c) => !['duplicate', 'invalid'].includes(c.data.status)))
const countOf = (rid, t) => valid.value.filter((c) => c.data.type === t && c.data.requirement_ids.includes(rid)).length
const cellClass = (row, t) => {
  const has = countOf(row.requirement_id, t) > 0
  const exp = row.expected_types.includes(t)
  return has ? (exp ? 'ok' : 'extra') : exp ? 'miss' : ''
}
const needSupplement = computed(() => cov.value && (cov.value.uncovered_requirements.length || cov.value.partial_requirements.length))
const statRows = computed(() => !stats.value ? [] : [
  ...Object.entries(stats.value.stages).map(([k, v]) => ({ stage: STAGES[k] || k, ...v })),
  { stage: '合计', ...stats.value.total },
])

const gaugeOption = computed(() => ({
  series: [
    { type: 'gauge', center: ['50%', '58%'], radius: '92%', startAngle: 210, endAngle: -30, progress: { show: true, width: 14 },
      axisLine: { lineStyle: { width: 14 } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false },
      pointer: { show: false }, title: { offsetCenter: [0, '30%'], fontSize: 13 },
      detail: { valueAnimation: true, formatter: '{value}%', offsetCenter: [0, '-5%'], fontSize: 26, fontWeight: 700, color: '#1f4e79' },
      data: [{ value: cov.value.coverage_rate, name: '需求条目覆盖率', itemStyle: { color: '#1f6fb2' } }] },
    { type: 'gauge', center: ['50%', '58%'], radius: '62%', startAngle: 210, endAngle: -30, progress: { show: true, width: 8 },
      axisLine: { lineStyle: { width: 8 } }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false },
      pointer: { show: false }, title: { offsetCenter: [0, '95%'], fontSize: 12 },
      detail: { formatter: '{value}%', offsetCenter: [0, '72%'], fontSize: 14, color: '#14b8a6' },
      data: [{ value: cov.value.type_coverage_rate, name: '场景类型覆盖率', itemStyle: { color: '#14b8a6' } }] },
  ],
}))
const pieOption = computed(() => ({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0 },
  series: [{ type: 'pie', radius: ['42%', '70%'], center: ['50%', '45%'], itemStyle: { borderColor: '#fff', borderWidth: 2 },
    label: { formatter: '{b}\n{c}' },
    data: SCENARIO_TYPES.map((t) => ({ name: t.label, value: cov.value.type_distribution[t.value] || 0, itemStyle: { color: t.color } })) }],
}))
const sourceOption = computed(() => {
  const entries = Object.entries(cov.value.source_distribution)
  return {
    tooltip: {},
    grid: { left: 80, right: 20, top: 10, bottom: 30 },
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: { type: 'category', data: entries.map(([k]) => SOURCE[k] || k) },
    series: [{ type: 'bar', data: entries.map(([, v]) => v), itemStyle: { color: '#1f6fb2', borderRadius: [0, 4, 4, 0] }, label: { show: true, position: 'right' } }],
  }
})

async function load() {
  loading.value = true
  try {
    ;[cov.value, cases.value, stats.value] = await Promise.all([
      api.coverage(props.project.id), api.cases(props.project.id), api.llmStats(props.project.id)])
  } finally {
    loading.value = false
  }
}

async function supplement() {
  await runJob(() => api.supplement(props.project.id), {
    title: '覆盖反馈补充',
    onDone: async () => { await load(); emit('refresh') },
  })
}

onMounted(load)
</script>

<style scoped>
.stats-grid { grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
.stats-grid .card { margin: 0; }
.value.ok { color: #16a34a; }
.value.warn { color: #d97706; }
.value.danger { color: #dc2626; }
.row { margin-top: 16px; }
.row .el-col { margin-bottom: 16px; }
.cell { display: inline-block; min-width: 36px; padding: 2px 6px; border-radius: 4px; font-weight: 600; }
.cell.ok { background: #dcfce7; color: #166534; }
.cell.miss { background: #fee2e2; color: #b91c1c; }
.cell.extra { background: #e0f2fe; color: #075985; }
.legend { font-size: 12px; display: inline-flex; align-items: center; gap: 4px; color: #6b7280; }
.legend .cell { min-width: 14px; height: 14px; padding: 0; }
.small { font-size: 12px; }
.note { margin: 10px 0 0; }
</style>
