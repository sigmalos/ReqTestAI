<template>
  <div class="page">
    <div class="page-title">
      <div>
        <el-breadcrumb separator="/">
          <el-breadcrumb-item :to="{ path: '/' }">项目</el-breadcrumb-item>
          <el-breadcrumb-item>{{ project?.name }}</el-breadcrumb-item>
        </el-breadcrumb>
        <h2 class="title">
          {{ project?.name }}
          <el-tag v-if="project" :type="PROJECT_STATUS[project.status]?.tag" size="small">
            {{ PROJECT_STATUS[project.status]?.label }}
          </el-tag>
        </h2>
      </div>
      <el-steps :active="stepIndex" finish-status="success" simple class="steps">
        <el-step title="需求分析" />
        <el-step title="测试生成" />
        <el-step title="覆盖分析" />
        <el-step title="报告导出" />
      </el-steps>
    </div>

    <el-tabs :model-value="tab" class="tabs" @tab-change="(n) => $router.push(`/projects/${id}/${n}`)">
      <el-tab-pane name="requirements">
        <template #label><el-icon><Document /></el-icon> 需求分析
          <el-badge v-if="project?.stats.open_issues" :value="project.stats.open_issues" class="badge" /></template>
      </el-tab-pane>
      <el-tab-pane name="testcases">
        <template #label><el-icon><List /></el-icon> 测试用例
          <span v-if="project?.stats.test_cases" class="count">{{ project.stats.test_cases }}</span></template>
      </el-tab-pane>
      <el-tab-pane name="coverage">
        <template #label><el-icon><PieChart /></el-icon> 覆盖率分析</template>
      </el-tab-pane>
      <el-tab-pane name="export">
        <template #label><el-icon><Download /></el-icon> 报告导出</template>
      </el-tab-pane>
    </el-tabs>

    <router-view v-if="project" v-slot="{ Component }">
      <component :is="Component" :project="project" @refresh="load" />
    </router-view>
  </div>
</template>

<script setup>
import { computed, onMounted, watch, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { PROJECT_STATUS } from '../utils/labels'

const props = defineProps({ id: Number })
const route = useRoute()
const project = ref(null)
const tab = computed(() => route.name)
const stepIndex = computed(() => ({ created: 0, analyzed: 1, generated: 3 })[project.value?.status] ?? 0)

async function load() {
  project.value = await api.project(props.id)
}
watch(() => props.id, load)
onMounted(load)
</script>

<style scoped>
.title { display: flex; align-items: center; gap: 10px; margin-top: 8px !important; }
.steps { width: 640px; max-width: 100%; }
.steps :deep(.el-step__title) { white-space: nowrap; font-size: 13px; }
.tabs :deep(.el-tabs__header) { margin-bottom: 16px; }
.badge { margin-left: 4px; }
.badge :deep(.el-badge__content) { transform: translateY(-2px); }
.count { margin-left: 4px; font-size: 12px; background: var(--brand-light); color: var(--brand); border-radius: 10px; padding: 0 7px; }
@media (max-width: 900px) { .steps { display: none; } }
</style>
