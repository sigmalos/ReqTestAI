<template>
  <el-drawer :model-value="modelValue" :title="isNew ? '新增测试用例' : `编辑 ${draft.id}`" size="560px"
             @update:model-value="$emit('update:modelValue', $event)">
    <el-form label-position="top">
      <el-form-item label="测试名称" required><el-input v-model="draft.title" /></el-form-item>
      <el-row :gutter="10">
        <el-col :span="12">
          <el-form-item label="关联需求" required>
            <el-select v-model="draft.requirement_ids" multiple>
              <el-option v-for="r in requirements" :key="r.req_id" :label="`${r.req_id} ${r.data.title}`" :value="r.req_id" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="测试类型">
            <el-select v-model="draft.type">
              <el-option v-for="t in SCENARIO_TYPES" :key="t.value" :label="t.label" :value="t.value" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="优先级">
            <el-select v-model="draft.priority">
              <el-option v-for="(p, k) in PRIORITY" :key="k" :label="p.label" :value="k" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="确定性">
            <el-select v-model="draft.certainty">
              <el-option label="已确认" value="confirmed" />
              <el-option label="待确认" value="to_confirm" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="状态">
            <el-select v-model="draft.status">
              <el-option v-for="(s, k) in CASE_STATUS" :key="k" :label="s.label" :value="k" />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>
      <el-form-item label="前置条件（每行一条）"><el-input v-model="pre" type="textarea" autosize /></el-form-item>
      <el-form-item label="测试步骤（每行一步）" required><el-input v-model="steps" type="textarea" :autosize="{ minRows: 3 }" /></el-form-item>
      <el-form-item label="输入数据（每行 名称=取值）"><el-input v-model="data" type="textarea" autosize /></el-form-item>
      <el-form-item label="预期结果" required><el-input v-model="draft.expected_result" type="textarea" autosize /></el-form-item>
      <el-form-item label="备注"><el-input v-model="draft.notes" type="textarea" autosize /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="$emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" @click="save">保存</el-button>
    </template>
  </el-drawer>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { CASE_STATUS, PRIORITY, SCENARIO_TYPES } from '../utils/labels'

const props = defineProps({ modelValue: Boolean, testCase: Object, requirements: Array })
const emit = defineEmits(['update:modelValue', 'save'])

const blank = () => ({ id: '', title: '', requirement_ids: [], type: 'normal', priority: 'medium', certainty: 'confirmed',
  status: 'active', preconditions: [], steps: [], test_data: [], expected_result: '', notes: '' })
const draft = ref(blank())
const pre = ref('')
const steps = ref('')
const data = ref('')
const isNew = computed(() => !props.testCase)

watch(() => props.modelValue, (open) => {
  if (!open) return
  draft.value = { ...blank(), ...JSON.parse(JSON.stringify(props.testCase || {})) }
  pre.value = draft.value.preconditions.join('\n')
  steps.value = draft.value.steps.join('\n')
  data.value = draft.value.test_data.map((d) => `${d.name}=${d.value}`).join('\n')
})

const lines = (s) => s.split('\n').map((x) => x.trim()).filter(Boolean)

function save() {
  const d = { ...draft.value, preconditions: lines(pre.value), steps: lines(steps.value),
    test_data: lines(data.value).map((l) => { const [n, ...v] = l.split('='); return { name: n.trim(), value: v.join('=').trim() } }) }
  if (!d.title.trim() || !d.requirement_ids.length || !d.steps.length || !d.expected_result.trim()) {
    return ElMessage.warning('请填写名称、关联需求、测试步骤和预期结果')
  }
  emit('save', d)
}
</script>
