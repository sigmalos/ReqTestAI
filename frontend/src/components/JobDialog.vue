<template>
  <el-dialog v-model="jobState.visible" :title="job?.title || '任务'" width="560px" :close-on-click-modal="false"
             :show-close="done" align-center>
    <template v-if="job">
      <el-progress :percentage="Math.round(job.progress)" :status="status" :stroke-width="14" text-inside />
      <p class="msg">{{ job.message || '排队中…' }}</p>
      <el-alert v-if="job.status === 'failed'" type="error" :title="job.error" :closable="false" show-icon />
      <el-collapse class="logs">
        <el-collapse-item title="运行日志" name="logs">
          <pre class="mono">{{ job.logs.join('\n') }}</pre>
        </el-collapse-item>
      </el-collapse>
      <p class="muted">LLM 调用通常需要数十秒至数分钟，关闭窗口不会中断任务。</p>
    </template>
    <template #footer>
      <el-button @click="jobState.visible = false">{{ done ? '关闭' : '后台运行' }}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed } from 'vue'
import { jobState } from '../composables/useJob'

const job = computed(() => jobState.job)
const done = computed(() => ['succeeded', 'failed'].includes(job.value?.status))
const status = computed(() => (job.value?.status === 'failed' ? 'exception' : job.value?.status === 'succeeded' ? 'success' : ''))
</script>

<style scoped>
.msg { margin: 14px 0 8px; font-size: 14px; }
.logs { margin-top: 8px; }
.logs pre { max-height: 220px; overflow: auto; font-size: 12px; margin: 0; white-space: pre-wrap; }
</style>
