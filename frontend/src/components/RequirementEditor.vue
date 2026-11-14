<template>
  <el-dialog :model-value="modelValue" :title="isNew ? '新增需求' : `编辑需求 ${draft.id}`" width="860px" top="4vh"
             @update:model-value="$emit('update:modelValue', $event)">
    <el-form label-width="88px" class="editor">
      <el-row :gutter="12">
        <el-col :span="12"><el-form-item label="标题"><el-input v-model="draft.title" /></el-form-item></el-col>
        <el-col :span="6">
          <el-form-item label="类型">
            <el-select v-model="draft.type">
              <el-option v-for="(l, v) in REQ_TYPES" :key="v" :label="l" :value="v" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="6">
          <el-form-item label="优先级">
            <el-select v-model="draft.priority">
              <el-option v-for="(p, v) in PRIORITY" :key="v" :label="p.label" :value="v" />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>
      <el-form-item label="描述" required><el-input v-model="draft.description" type="textarea" autosize /></el-form-item>
      <el-form-item label="原文来源"><el-input v-model="draft.source_text" type="textarea" autosize /></el-form-item>

      <el-form-item v-for="f in ITEM_FIELDS" :key="f.key" :label="f.label">
        <div class="items">
          <div v-for="(it, i) in draft[f.key]" :key="i" class="item-row">
            <el-input v-model="it.content" size="small" />
            <el-select v-model="it.certainty" size="small" class="cert">
              <el-option v-for="c in ['explicit', 'inferred', 'to_confirm']" :key="c" :label="CERTAINTY[c].label" :value="c" />
            </el-select>
            <el-button size="small" link type="danger" icon="Delete" @click="draft[f.key].splice(i, 1)" />
          </div>
          <el-button size="small" link type="primary" icon="Plus"
                     @click="draft[f.key].push({ content: '', certainty: 'explicit' })">添加</el-button>
        </div>
      </el-form-item>

      <el-form-item label="输入参数">
        <div class="items">
          <div v-for="(it, i) in draft.inputs" :key="i" class="item-row input-row">
            <el-input v-model="it.name" size="small" placeholder="参数名" />
            <el-select v-model="it.data_type" size="small" class="dtype">
              <el-option v-for="t in DATA_TYPES" :key="t" :label="t" :value="t" />
            </el-select>
            <el-input-number v-model="it.min_value" size="small" placeholder="最小值" :controls="false" />
            <el-input-number v-model="it.max_value" size="small" placeholder="最大值" :controls="false" />
            <el-input v-model="it.allowedText" size="small" placeholder="枚举值，逗号分隔" />
            <el-button size="small" link type="danger" icon="Delete" @click="draft.inputs.splice(i, 1)" />
          </div>
          <el-button size="small" link type="primary" icon="Plus"
                     @click="draft.inputs.push({ name: '', data_type: 'string', min_value: null, max_value: null, allowedText: '' })">
            添加</el-button>
        </div>
      </el-form-item>
      <el-form-item label="依赖需求">
        <el-select v-model="draft.depends_on" multiple filterable allow-create placeholder="如 REQ-001">
          <el-option v-for="r in requirementIds" :key="r" :label="r" :value="r" />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <span class="muted hint">修改需求后，已关联的测试用例会被标记为“待复核”。</span>
      <el-button @click="$emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { CERTAINTY, PRIORITY, REQ_TYPES } from '../utils/labels'

const props = defineProps({ modelValue: Boolean, requirement: Object, requirementIds: Array, saving: Boolean })
const emit = defineEmits(['update:modelValue', 'save'])

const ITEM_FIELDS = [
  { key: 'preconditions', label: '前置条件' },
  { key: 'business_rules', label: '业务规则' },
  { key: 'constraints', label: '约束条件' },
  { key: 'expected_behavior', label: '预期行为' },
  { key: 'error_handling', label: '异常处理' },
]
const DATA_TYPES = ['string', 'integer', 'number', 'boolean', 'date', 'datetime', 'enum', 'other']

const blank = () => ({
  id: '', title: '', type: 'functional', description: '', priority: 'medium', source_text: '', depends_on: [],
  preconditions: [], business_rules: [], constraints: [], expected_behavior: [], error_handling: [], inputs: [],
})
const draft = ref(blank())
const isNew = computed(() => !props.requirement)

watch(() => props.modelValue, (open) => {
  if (!open) return
  const src = JSON.parse(JSON.stringify(props.requirement || blank()))
  src.inputs = (src.inputs || []).map((x) => ({ ...x, allowedText: (x.allowed_values || []).join(',') }))
  draft.value = { ...blank(), ...src }
})

function save() {
  if (!draft.value.description.trim()) return ElMessage.warning('需求描述不能为空')
  const data = JSON.parse(JSON.stringify(draft.value))
  for (const f of ITEM_FIELDS) data[f.key] = data[f.key].filter((x) => x.content.trim())
  data.inputs = data.inputs.filter((x) => x.name.trim()).map(({ allowedText, ...x }) => ({
    ...x, allowed_values: (allowedText || '').split(/[,，]/).map((s) => s.trim()).filter(Boolean),
  }))
  emit('save', data)
}
</script>

<style scoped>
.editor { max-height: 70vh; overflow: auto; padding-right: 8px; }
.items { width: 100%; }
.item-row { display: flex; gap: 6px; margin-bottom: 6px; align-items: center; }
.cert { width: 120px; flex: none; }
.dtype { width: 110px; flex: none; }
.input-row :deep(.el-input-number) { width: 100px; flex: none; }
.hint { margin-right: auto; float: left; line-height: 32px; }
</style>
