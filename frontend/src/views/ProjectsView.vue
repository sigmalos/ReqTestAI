<template>
  <div class="page">
    <div class="page-title">
      <div>
        <h2>项目管理</h2>
        <div class="muted">自然语言需求 → 结构化需求模型 → 质量检查 → 测试场景 → 测试用例 → 覆盖分析 → 测试补充</div>
      </div>
      <el-button type="primary" icon="Plus" @click="openCreate">新建项目</el-button>
    </div>

    <el-empty v-if="!loading && !projects.length" description="还没有项目，新建一个或导入示例需求开始吧">
      <el-button type="primary" @click="openCreate">新建项目</el-button>
    </el-empty>

    <div v-else v-loading="loading" class="grid project-grid">
      <div v-for="p in projects" :key="p.id" class="card project-card" @click="$router.push(`/projects/${p.id}`)">
        <div class="card-title">
          <span class="name">{{ p.name }}</span>
          <el-tag :type="PROJECT_STATUS[p.status]?.tag" size="small">{{ PROJECT_STATUS[p.status]?.label }}</el-tag>
        </div>
        <p class="muted desc">{{ p.description || p.raw_text.slice(0, 80) || '（暂无需求文本）' }}</p>
        <div class="stats">
          <span><b>{{ p.stats.requirements }}</b> 需求</span>
          <span><b>{{ p.stats.open_issues }}</b> 待处理问题</span>
          <span><b>{{ p.stats.test_cases }}</b> 测试用例</span>
        </div>
        <div class="foot">
          <span class="muted">更新于 {{ fmt(p.updated_at) }}</span>
          <el-popconfirm title="确定删除该项目及其全部数据？" @confirm.stop="remove(p)" @click.stop>
            <template #reference>
              <el-button link type="danger" icon="Delete" @click.stop />
            </template>
          </el-popconfirm>
        </div>
      </div>
    </div>

    <el-dialog v-model="dialog" title="新建项目" width="720px" align-center>
      <el-tabs v-model="mode">
        <el-tab-pane label="直接输入" name="text">
          <el-form label-position="top">
            <el-form-item label="项目名称" required>
              <el-input v-model="form.name" placeholder="例如：图书借阅系统" />
            </el-form-item>
            <el-form-item label="项目描述">
              <el-input v-model="form.description" placeholder="可选" />
            </el-form-item>
            <el-form-item label="自然语言需求">
              <el-input v-model="form.raw_text" type="textarea" :rows="9"
                        placeholder="图书借阅系统：&#10;1. 用户可以借阅图书。&#10;2. 每个用户最多借阅 5 本图书。" />
            </el-form-item>
          </el-form>
        </el-tab-pane>
        <el-tab-pane label="上传文档" name="upload">
          <el-form label-position="top">
            <el-form-item label="项目名称（留空则使用文件名）">
              <el-input v-model="form.name" />
            </el-form-item>
            <el-upload drag :auto-upload="false" :limit="1" accept=".txt,.md,.markdown" :on-change="(f) => (file = f.raw)"
                       :on-remove="() => (file = null)">
              <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
              <div class="el-upload__text">拖拽 TXT / Markdown 需求文档到此处，或<em>点击选择</em></div>
            </el-upload>
          </el-form>
        </el-tab-pane>
        <el-tab-pane label="示例需求" name="sample">
          <el-radio-group v-model="sampleKey" class="samples">
            <el-radio v-for="s in samples" :key="s.key" :value="s.key" border class="sample">
              <div class="sample-name">{{ s.name }}</div>
              <div class="muted">{{ s.focus }}</div>
            </el-radio>
          </el-radio-group>
          <pre v-if="currentSample" class="raw-text sample-text">{{ currentSample.text }}</pre>
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { PROJECT_STATUS } from '../utils/labels'

const router = useRouter()
const projects = ref([])
const loading = ref(true)
const dialog = ref(false)
const mode = ref('text')
const form = reactive({ name: '', description: '', raw_text: '' })
const file = ref(null)
const samples = ref([])
const sampleKey = ref('')
const saving = ref(false)
const currentSample = computed(() => samples.value.find((s) => s.key === sampleKey.value))

const fmt = (t) => new Date(t).toLocaleString('zh-CN', { hour12: false })

async function load() {
  loading.value = true
  projects.value = await api.projects().finally(() => (loading.value = false))
}

async function openCreate() {
  Object.assign(form, { name: '', description: '', raw_text: '' })
  file.value = null
  dialog.value = true
  if (!samples.value.length) {
    samples.value = await api.samples()
    sampleKey.value = samples.value[0]?.key || ''
  }
}

async function submit() {
  saving.value = true
  try {
    let p
    if (mode.value === 'text') {
      if (!form.name.trim()) return ElMessage.warning('请填写项目名称')
      p = await api.createProject(form)
    } else if (mode.value === 'upload') {
      if (!file.value) return ElMessage.warning('请选择需求文档')
      const fd = new FormData()
      fd.append('file', file.value)
      fd.append('name', form.name)
      p = await api.uploadProject(fd)
    } else {
      if (!sampleKey.value) return ElMessage.warning('请选择示例')
      p = await api.importSample(sampleKey.value)
    }
    dialog.value = false
    router.push(`/projects/${p.id}/requirements`)
  } finally {
    saving.value = false
  }
}

async function remove(p) {
  await api.deleteProject(p.id)
  ElMessage.success('已删除')
  load()
}

onMounted(load)
</script>

<style scoped>
.project-grid { grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
.project-card { cursor: pointer; transition: box-shadow .15s, transform .15s; display: flex; flex-direction: column; }
.project-card:hover { box-shadow: 0 6px 18px rgba(15, 23, 42, .1); transform: translateY(-2px); }
.project-card .name { font-size: 16px; }
.desc { min-height: 40px; margin: 0 0 12px; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.stats { display: flex; gap: 16px; font-size: 13px; color: #4b5563; }
.stats b { color: var(--brand); font-size: 16px; }
.foot { display: flex; justify-content: space-between; align-items: center; margin-top: 12px; }
.samples { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 8px; width: 100%; }
.sample { height: auto; padding: 8px 12px; margin: 0 !important; align-items: flex-start; }
.sample-name { font-weight: 600; }
.sample-text { background: #f8fafc; border-radius: 8px; padding: 12px; max-height: 240px; overflow: auto; font-size: 13px; }
</style>
