export const SCENARIO_TYPES = [
  { value: 'normal', label: '正常', color: '#3b82f6' },
  { value: 'boundary', label: '边界', color: '#f59e0b' },
  { value: 'exception', label: '异常', color: '#ef4444' },
  { value: 'business_rule', label: '业务规则', color: '#8b5cf6' },
  { value: 'combination', label: '组合', color: '#14b8a6' },
]
export const typeLabel = (t) => SCENARIO_TYPES.find((x) => x.value === t)?.label ?? t
export const typeColor = (t) => SCENARIO_TYPES.find((x) => x.value === t)?.color ?? '#909399'

export const REQ_TYPES = {
  functional: '功能需求', business_rule: '业务规则', constraint: '约束', non_functional: '非功能需求',
}
export const ISSUE_TYPES = {
  incompleteness: { label: '完整性', tag: 'danger' },
  ambiguity: { label: '明确性', tag: 'warning' },
  inconsistency: { label: '一致性', tag: 'danger' },
  untestability: { label: '可测试性', tag: 'info' },
}
export const CERTAINTY = {
  explicit: { label: '原文明确', tag: 'success' },
  inferred: { label: '模型推断', tag: 'warning' },
  to_confirm: { label: '待确认', tag: 'danger' },
  confirmed: { label: '已确认', tag: 'success' },
}
export const PRIORITY = { high: { label: '高', tag: 'danger' }, medium: { label: '中', tag: 'warning' }, low: { label: '低', tag: 'info' } }
export const CASE_STATUS = {
  active: { label: '有效', tag: 'success' },
  duplicate: { label: '重复', tag: 'info' },
  needs_review: { label: '待复核', tag: 'warning' },
  invalid: { label: '无效', tag: 'danger' },
}
export const CONFIRM_STATUS = {
  unconfirmed: { label: '未确认', tag: 'info' },
  confirmed: { label: '已确认', tag: 'success' },
  modified: { label: '已修改', tag: 'warning' },
  rejected: { label: '已排除', tag: 'danger' },
}
export const ISSUE_STATUS = {
  open: { label: '待处理', tag: 'danger' },
  answered: { label: '已答复', tag: 'success' },
  resolved: { label: '已解决', tag: 'success' },
  ignored: { label: '已忽略', tag: 'info' },
}
export const SOURCE = { generated: '首轮生成', review: '一致性补充', supplement: '覆盖补充', direct: '直接生成', manual: '手工' }
export const COVERAGE_STATUS = {
  full: { label: '完全覆盖', tag: 'success' },
  partial: { label: '部分覆盖', tag: 'warning' },
  uncovered: { label: '未覆盖', tag: 'danger' },
}
export const PROJECT_STATUS = {
  created: { label: '待分析', tag: 'info' },
  analyzed: { label: '已分析', tag: 'warning' },
  generated: { label: '已生成用例', tag: 'success' },
}
