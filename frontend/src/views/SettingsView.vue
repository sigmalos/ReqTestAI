<template>
  <div class="page narrow">
    <div class="page-title"><h2>模型与运行设置</h2></div>
    <div class="card">
      <el-form label-width="150px" v-loading="loading">
        <el-form-item label="当前模型">
          <el-select v-model="form.model" filterable allow-create class="full" placeholder="选择或输入模型名称">
            <el-option-group label="Flash / 轻量模型（推荐用于测试）">
              <el-option v-for="m in flashModels" :key="m" :label="m" :value="m" />
            </el-option-group>
            <el-option-group label="其他模型">
              <el-option v-for="m in otherModels" :key="m" :label="m" :value="m" />
            </el-option-group>
          </el-select>
          <div class="muted">通过 OpenAI 兼容协议调用，网关地址与密钥在项目根目录 .env 中配置。</div>
        </el-form-item>
        <el-form-item label="深度思考">
          <el-switch v-model="form.thinking" />
          <span class="muted ml">关闭可显著降低 token 消耗与延迟（结构化抽取任务推荐关闭）</span>
        </el-form-item>
        <el-form-item label="反馈修正次数 k">
          <el-input-number v-model="form.max_repair_attempts" :min="0" :max="5" />
          <span class="muted ml">结构化输出校验失败时，将错误回填给模型重新生成的最大次数</span>
        </el-form-item>
        <el-form-item label="覆盖反馈轮数">
          <el-input-number v-model="form.coverage_max_rounds" :min="0" :max="5" />
          <span class="muted ml">针对未覆盖 / 部分覆盖需求补充测试的最大迭代轮数</span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="save">保存设置</el-button>
        </el-form-item>
      </el-form>
    </div>
  </div>
</template>

<script setup>
import { computed, inject, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const refreshHealth = inject('refreshHealth')
const form = reactive({ model: '', thinking: false, max_repair_attempts: 2, coverage_max_rounds: 2 })
const models = ref([])
const loading = ref(true)
const flashModels = computed(() => models.value.filter((m) => /flash|air|turbo|lite|mini/i.test(m)))
const otherModels = computed(() => models.value.filter((m) => !flashModels.value.includes(m)))

onMounted(async () => {
  try {
    Object.assign(form, await api.settings())
    models.value = await api.models().catch(() => [])
  } finally {
    loading.value = false
  }
})

async function save() {
  Object.assign(form, await api.saveSettings(form))
  ElMessage.success('设置已保存')
  refreshHealth?.()
}
</script>

<style scoped>
.narrow { max-width: 900px; }
.full { width: 100%; max-width: 420px; }
.ml { margin-left: 10px; }
</style>
