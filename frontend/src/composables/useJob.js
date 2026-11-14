import { reactive } from 'vue'
import { ElMessage, ElNotification } from 'element-plus'
import { api } from '../api'

/** 全局任务状态：提交后台任务并轮询进度。 */
export const jobState = reactive({ job: null, visible: false })

export async function runJob(submit, { title = '任务', onDone } = {}) {
  let job
  try {
    job = await submit()
  } catch {
    return null
  }
  jobState.job = { ...job, title }
  jobState.visible = true
  return new Promise((resolve) => {
    const timer = setInterval(async () => {
      try {
        const j = await api.job(job.id)
        jobState.job = { ...j, title }
        if (j.status === 'succeeded' || j.status === 'failed') {
          clearInterval(timer)
          if (j.status === 'succeeded') {
            ElNotification({ title: `${title}完成`, message: j.message || '', type: 'success' })
            setTimeout(() => (jobState.visible = false), 800)
            await onDone?.(j)
          } else {
            ElMessage.error(`${title}失败：${j.error}`)
          }
          resolve(j)
        }
      } catch (e) {
        clearInterval(timer)
        resolve(null)
      }
    }, 1200)
  })
}
