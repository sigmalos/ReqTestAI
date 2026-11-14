import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'projects', component: () => import('./views/ProjectsView.vue') },
  { path: '/settings', name: 'settings', component: () => import('./views/SettingsView.vue') },
  {
    path: '/projects/:id',
    component: () => import('./views/ProjectLayout.vue'),
    props: (r) => ({ id: Number(r.params.id) }),
    children: [
      { path: '', redirect: (to) => `/projects/${to.params.id}/requirements` },
      { path: 'requirements', name: 'requirements', component: () => import('./views/RequirementView.vue') },
      { path: 'testcases', name: 'testcases', component: () => import('./views/TestCaseView.vue') },
      { path: 'coverage', name: 'coverage', component: () => import('./views/CoverageView.vue') },
      { path: 'export', name: 'export', component: () => import('./views/ExportView.vue') },
    ],
  },
]

export default createRouter({ history: createWebHistory(), routes })
