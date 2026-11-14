<template>
  <el-container class="layout">
    <el-header class="header">
      <router-link to="/" class="logo">
        <img src="/favicon.svg" alt="" />
        <span>ReqTestAI</span>
        <small>需求理解与测试用例生成</small>
      </router-link>
      <div class="nav">
        <router-link to="/" class="nav-link" :class="{ active: route.name === 'projects' || route.path.startsWith('/projects') }">
          <el-icon><Folder /></el-icon>项目
        </router-link>
        <router-link to="/settings" class="nav-link" :class="{ active: route.name === 'settings' }">
          <el-icon><Setting /></el-icon>设置
        </router-link>
        <el-tooltip :content="health.llm_configured ? '已配置 LLM 网关' : '未配置 MODEL_BASE_URL / MODEL_API_KEY'">
          <el-tag :type="health.llm_configured ? 'success' : 'danger'" effect="dark" round class="model-tag">
            {{ health.model || '未连接' }}
          </el-tag>
        </el-tooltip>
      </div>
    </el-header>
    <el-main class="main">
      <router-view />
    </el-main>
    <JobDialog />
  </el-container>
</template>

<script setup>
import { onMounted, provide, reactive } from 'vue'
import { useRoute } from 'vue-router'
import { api } from './api'
import JobDialog from './components/JobDialog.vue'

const route = useRoute()
const health = reactive({ llm_configured: false, model: '' })
const refreshHealth = async () => Object.assign(health, await api.health().catch(() => ({})))
provide('refreshHealth', refreshHealth)
onMounted(refreshHealth)
</script>

<style scoped>
.layout { min-height: 100%; }
.header {
  position: sticky; top: 0; z-index: 20;
  display: flex; align-items: center; justify-content: space-between;
  background: var(--brand); color: #fff; height: 56px; padding: 0 24px;
}
.logo { display: flex; align-items: center; gap: 10px; color: #fff; text-decoration: none; }
.logo img { width: 28px; height: 28px; border-radius: 6px; background: #fff2; }
.logo span { font-size: 18px; font-weight: 700; letter-spacing: .5px; }
.logo small { opacity: .75; font-size: 12px; }
.nav { display: flex; align-items: center; gap: 6px; }
.nav-link { white-space: nowrap; display: flex; align-items: center; gap: 4px; color: #dbe7f3; text-decoration: none; padding: 6px 12px; border-radius: 6px; font-size: 14px; }
.nav-link:hover, .nav-link.active { background: #ffffff1f; color: #fff; }
.model-tag { margin-left: 8px; }
.main { padding: 0; }
@media (max-width: 700px) { .logo small, .model-tag { display: none; } .header { padding: 0 12px; } }
</style>
