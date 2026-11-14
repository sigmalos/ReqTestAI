import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({ baseURL: '/api', timeout: 60000 })

http.interceptors.response.use(
  (r) => r,
  (err) => {
    const detail = err.response?.data?.detail
    const msg = typeof detail === 'string' ? detail : detail ? JSON.stringify(detail) : err.message
    if (!err.config?.silent) ElMessage.error(msg || '请求失败')
    return Promise.reject(err)
  },
)

const d = (p) => p.then((r) => r.data)

export const api = {
  health: () => d(http.get('/health')),
  settings: () => d(http.get('/settings')),
  saveSettings: (body) => d(http.put('/settings', body)),
  models: () => d(http.get('/models', { timeout: 20000 })),

  samples: () => d(http.get('/samples')),
  importSample: (key) => d(http.post(`/samples/${key}/import`)),

  projects: () => d(http.get('/projects')),
  project: (id) => d(http.get(`/projects/${id}`)),
  createProject: (body) => d(http.post('/projects', body)),
  uploadProject: (form) => d(http.post('/projects/upload', form)),
  updateProject: (id, body) => d(http.put(`/projects/${id}`, body)),
  deleteProject: (id) => d(http.delete(`/projects/${id}`)),
  llmStats: (id) => d(http.get(`/projects/${id}/llm-stats`)),

  analyze: (body) => d(http.post('/requirements/analyze', body)),
  requirements: (projectId) => d(http.get('/requirements', { params: { project_id: projectId } })),
  createRequirement: (body) => d(http.post('/requirements', body)),
  updateRequirement: (id, body) => d(http.put(`/requirements/${id}`, body)),
  deleteRequirement: (id) => d(http.delete(`/requirements/${id}`)),
  issues: (projectId) => d(http.get('/requirements/issues', { params: { project_id: projectId } })),
  updateIssue: (id, body) => d(http.put(`/requirements/issues/${id}`, body)),

  generate: (body) => d(http.post('/testcases/generate', body)),
  scenarios: (projectId) => d(http.get('/scenarios', { params: { project_id: projectId } })),
  cases: (projectId) => d(http.get('/testcases', { params: { project_id: projectId } })),
  createCase: (body) => d(http.post('/testcases', body)),
  updateCase: (pk, data) => d(http.put(`/testcases/${pk}`, { data })),
  deleteCase: (pk) => d(http.delete(`/testcases/${pk}`)),

  coverage: (projectId) => d(http.get(`/coverage/${projectId}`)),
  supplement: (projectId, options) => d(http.post(`/coverage/${projectId}/supplement`, { options })),

  job: (id) => d(http.get(`/jobs/${id}`, { silent: true })),
  jobs: (projectId) => d(http.get('/jobs', { params: { project_id: projectId } })),

  async exportReport(projectId, format) {
    const r = await http.post('/reports/export', { project_id: projectId, format }, { responseType: 'blob' })
    const cd = r.headers['content-disposition'] || ''
    const m = /filename\*=UTF-8''([^;]+)/.exec(cd)
    return { blob: r.data, filename: m ? decodeURIComponent(m[1]) : `report.${format}` }
  },
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
