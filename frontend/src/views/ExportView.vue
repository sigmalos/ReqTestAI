<template>
  <div>
    <div class="grid formats">
      <div v-for="f in FORMATS" :key="f.key" class="card format" @click="download(f.key)">
        <el-icon :size="30" :color="f.color"><component :is="f.icon" /></el-icon>
        <div>
          <div class="fname">{{ f.name }}</div>
          <div class="muted">{{ f.desc }}</div>
        </div>
        <el-button type="primary" plain :loading="busy === f.key" icon="Download">导出</el-button>
      </div>
    </div>
    <div class="card preview">
      <div class="card-title">
        <span>报告预览（Markdown）</span>
        <el-button size="small" icon="Refresh" @click="loadPreview">刷新</el-button>
      </div>
      <div v-loading="loading" class="md-body" v-html="html" />
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { marked } from 'marked'
import { ElMessage } from 'element-plus'
import { api, saveBlob } from '../api'

const props = defineProps({ project: Object })
const FORMATS = [
  { key: 'md', name: 'Markdown 报告', desc: '覆盖率、结构化需求、问题、用例与追踪矩阵', icon: 'Document', color: '#1f6fb2' },
  { key: 'xlsx', name: 'Excel 工作簿', desc: '需求 / 问题 / 用例 / 覆盖分析四个工作表', icon: 'Grid', color: '#16a34a' },
  { key: 'csv', name: 'CSV 测试用例', desc: '便于导入测试管理平台', icon: 'Tickets', color: '#d97706' },
  { key: 'json', name: 'JSON 模型制品', desc: '完整的结构化需求模型与测试制品', icon: 'Files', color: '#8b5cf6' },
]
const busy = ref('')
const html = ref('')
const loading = ref(false)

async function download(fmt) {
  busy.value = fmt
  try {
    const { blob, filename } = await api.exportReport(props.project.id, fmt)
    saveBlob(blob, filename)
    ElMessage.success(`已导出 ${filename}`)
  } finally {
    busy.value = ''
  }
}

async function loadPreview() {
  loading.value = true
  try {
    const { blob } = await api.exportReport(props.project.id, 'md')
    // 报告内容来自本系统，渲染前去掉原始 HTML 标签（保留表格内换行）
    const text = (await blob.text()).replace(/<(?!br>)[^>]*>/g, '')
    html.value = marked.parse(text)
  } finally {
    loading.value = false
  }
}

onMounted(loadPreview)
</script>

<style scoped>
.formats { grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.format { display: flex; align-items: center; gap: 14px; cursor: pointer; margin: 0 !important; }
.format > div { flex: 1; }
.fname { font-weight: 600; margin-bottom: 4px; }
.preview { margin-top: 16px; }
.md-body { max-height: 70vh; overflow: auto; }
</style>
