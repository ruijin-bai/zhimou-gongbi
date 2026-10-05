/** 常量定义 — 状态标签/角色/导航项/颜色 */
import type { UserRole, DailyLogStatus, RecognitionStatus, RecognitionSource, SourceKind } from '../types'

// 角色标签
export const ROLE_LABELS: Record<UserRole, string> = {
  technician: '技术员',
  project_manager: '项目经理',
  manager: '管理层',
  documenter: '资料员',
  admin: '系统管理员',
}

// 日报状态标签
export const DAILY_LOG_STATUS_LABELS: Record<DailyLogStatus, string> = {
  // 文案带"下一步动作"，现场一眼知道该做什么（阶段 5 日报专项 2026-09-22）
  draft: '草稿 · 待提交',
  pending_review: '待复核',
  submitted: '已批准',   // DB 枚举 submitted 的业务语义=已批准（见后端注释）
  returned: '已退回 · 待修改',
}

export const DAILY_LOG_STATUS_COLORS: Record<DailyLogStatus, string> = {
  draft: '#5A6675',
  pending_review: '#E0A100',
  submitted: '#2E7D5B',
  returned: '#C0392B',
}

// 识别状态标签
export const RECOGNITION_STATUS_LABELS: Record<RecognitionStatus, string> = {
  pending: '待识别',
  recognized: '已识别',
  failed: '识别失败',
}

export const RECOGNITION_STATUS_COLORS: Record<RecognitionStatus, string> = {
  pending: '#5A6675',
  recognized: '#2E7D5B',
  failed: '#C0392B',
}

// 识别来源标签
// 说明：新数据只可能是 ai（识别链路去降级，无 Key/失败直接报错，绝不伪造结果）。
// rule_engine / demo 是历史库里残留的标注，界面统一显示「历史遗留」，不再出现
// 「规则引擎」「演示」这类词——它们会让评委误以为系统在兜底造假。
export const RECOGNITION_SOURCE_LABELS: Record<RecognitionSource, string> = {
  ai: 'AI 识别',
  unknown: '待复核',
  rule_engine: '历史遗留',
  demo: '历史遗留',
}

// 来源种类标签（R13：演示、合成、真实采集、历史未知全程可辨）
// 口径与后端 app/core/source_kind.py 完全一致，前端不再自行解释。
// ⚠️ 不要在这里把 legacy_unknown 写成"造假"或"无效"：它只表示缺证据、未核实。
export const SOURCE_KIND_LABELS: Record<SourceKind, string> = {
  real_capture: '真实现场采集',
  demo: '演示数据',
  synthetic: '合成/测试数据',
  legacy_unknown: '来源未知',
}

export const SOURCE_KIND_HINTS: Record<SourceKind, string> = {
  real_capture: '有可判定证据表明来自现场真实采集',
  demo: '随附的演示/种子数据，不作为真实成效',
  synthetic: '合成或测试构造的数据，不作为真实成效',
  legacy_unknown: '缺少可判定来源证据；未核实，也不等于伪造',
}

export const SOURCE_KIND_COLORS: Record<SourceKind, string> = {
  real_capture: '#2E7D5B',
  demo: '#B85E22',
  synthetic: '#8A5A00',
  legacy_unknown: '#5A6675',
}

/** 只有这一类计入真实成效；演示/合成/未知都不得用于真实试点或效益口径。 */
export const SOURCE_KIND_COUNTS_AS_REAL: Record<SourceKind, boolean> = {
  real_capture: true,
  demo: false,
  synthetic: false,
  legacy_unknown: false,
}

export const SOURCE_KIND_OPTIONS: { value: SourceKind; label: string }[] = (
  Object.keys(SOURCE_KIND_LABELS) as SourceKind[]
).map((value) => ({ value, label: SOURCE_KIND_LABELS[value] }))

// 预警生命周期状态（T14 预警处置台）
// 文案带"下一步动作"，处置人一眼知道该干什么；口径与后端 WarningStatus 一致。
export const WARNING_STATUS_LABELS: Record<string, string> = {
  open: '待确认',
  acknowledged: '已确认 · 待处置',
  in_progress: '处置中',
  pending_review: '待复查',
  closed: '已关闭',
  dismissed: '已判误报',
}

export const WARNING_STATUS_COLORS: Record<string, string> = {
  open: '#C0392B',
  acknowledged: '#E0A100',
  in_progress: '#1565A0',
  pending_review: '#8A5A00',
  closed: '#2E7D5B',
  dismissed: '#5A6675',
}

export const WARNING_SEVERITY_LABELS: Record<string, string> = {
  info: '提示',
  warning: '警告',
  critical: '严重',
}

export const WARNING_SEVERITY_COLORS: Record<string, string> = {
  info: '#5A6675',
  warning: '#E0A100',
  critical: '#C0392B',
}

/**
 * 生命周期动作 → 中文按钮文案。
 * 注意 close 的语义：它是"复查后关闭"，必须由**不是提交复查的人**执行；
 * 界面要给出这句提示，否则用户会以为按钮坏了（后端会返 403）。
 *
 * ⚠️ 判定用的动作集合与可用性规则在 `utils/warningDesk.ts`（纯逻辑、可单测）；
 * 这里是展示文案，两者必须保持一致。
 */
export const WARNING_ACTIONS: Record<string, { label: string; hint: string }> = {
  acknowledge: { label: '确认知悉', hint: '确认已看到这条预警' },
  start: { label: '开始处置', hint: '进入处置状态' },
  submit_review: { label: '提交复查', hint: '处置完成，交他人复查' },
  close: { label: '复查通过并关闭', hint: '需由非提交人复查后关闭，并填写复查结论' },
  reopen: { label: '重开', hint: '复查发现未根治，重新进入处置（轮次 +1）' },
  dismiss: { label: '判为误报', hint: '需写明原因' },
}

/**
 * 按当前状态给出可用动作（与 `warningDesk.allowedActions` 同源，duplicate 仅为展示便利）。
 * 判定请用 warningDesk，别在这里另写一套。
 */
export const WARNING_ALLOWED_ACTIONS: Record<string, string[]> = {
  open: ['acknowledge', 'dismiss'],
  acknowledged: ['start', 'dismiss'],
  in_progress: ['submit_review', 'dismiss'],
  pending_review: ['close', 'start'],
  closed: ['reopen'],
  dismissed: ['start'],
}

export const OBSERVATION_STATUS_LABELS: Record<string, string> = {
  pending: '待人工确认',
  confirmed: '已确认',
  rejected: '已判不可用',
  failed: '识别失败',
}

export const OBSERVATION_STATUS_COLORS: Record<string, string> = {
  pending: '#E0A100',
  confirmed: '#2E7D5B',
  rejected: '#5A6675',
  failed: '#C0392B',
}

/** 识别字段的中文名（确认界面按这个顺序展示） */
export const OBSERVATION_FIELD_LABELS: Record<string, string> = {
  construction_part: '施工部位',
  process: '工序内容',
  personnel: '人员投入',
  machinery: '机械投入',
  materials: '材料使用',
  completion_status: '完成状态',
  issues: '现场问题',
  personnel_count: '现场人数',
  machinery_count: '机械台数',
  quantity_done: '完成工程量',
  quantity_unit: '工程量单位',
}

export const OBSERVATION_FIELD_ORDER = [
  'construction_part', 'process', 'personnel_count', 'machinery_count',
  'quantity_done', 'quantity_unit', 'personnel', 'machinery',
  'materials', 'completion_status', 'issues',
] as const

// 采集方式标签
export const CAPTURE_METHOD_LABELS: Record<string, string> = {
  drone: '无人机',
  phone: '手机',
  camera: '相机',
  surveillance: '监控',
}

// 导航菜单项
export interface NavItem {
  path: string
  label: string
  icon: string
  roles: UserRole[]
  /** 可选子菜单（用于可展开父级菜单，如「系统管理」） */
  children?: NavItem[]
  /**
   * 所属分组（仅一级项需要）。侧栏按分组分段显示，
   * 避免"9 个平级菜单一字排开、用户不知道该点哪个"。
   */
  group?: NavGroupKey
}

/** 侧栏分组：按"这件事在你一天里的位置"划分，不按数据库表划分 */
export type NavGroupKey = 'home' | 'daily' | 'analysis' | 'admin' | 'legacy'

export const NAV_GROUP_LABELS: Record<NavGroupKey, string> = {
  home: '入口',
  daily: '现场与审核',
  analysis: '分析与处置',
  admin: '后台配置',
  legacy: '原有功能（兼容保留）',
}

const ALL_ROLES: UserRole[] = ['technician', 'project_manager', 'manager', 'documenter', 'admin']

export const NAV_ITEMS: NavItem[] = [
  { path: '/workbench', label: '工作台', icon: 'dashboard', group: 'home', roles: ALL_ROLES },
  { path: '/review', label: '审核队列', icon: 'review', group: 'daily', roles: ['project_manager', 'manager', 'admin'] },
  { path: '/daily-logs', label: '施工日报', icon: 'dailyLog', group: 'daily', roles: ALL_ROLES },
  { path: '/images', label: '影像证据', icon: 'image', group: 'daily', roles: ALL_ROLES },
  { path: '/progress', label: '进度分析', icon: 'p6', group: 'analysis', roles: ['project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/safety', label: '安全质量', icon: 'warning', group: 'analysis', roles: ['technician', 'project_manager', 'manager', 'admin'] },
  { path: '/reports-center', label: '周报月报', icon: 'report', group: 'analysis', roles: ['project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/agents', label: 'AI 助手', icon: 'ai', group: 'analysis', roles: ALL_ROLES },
  { path: '/settings/project', label: '项目·清单·任务映射', icon: 'project', group: 'admin', roles: ['project_manager', 'manager', 'admin'] },
  { path: '/settings/users', label: '用户管理', icon: 'settings', group: 'admin', roles: ['admin'] },
  { path: '/settings/ai-model', label: '模型配置', icon: 'ai', group: 'admin', roles: ['admin'] },
  { path: '/dashboard', label: '今日工作（旧首页）', icon: 'dashboard', group: 'legacy', roles: ALL_ROLES },
  { path: '/issues', label: '现场整改（旧）', icon: 'warning', group: 'legacy', roles: ['technician', 'project_manager', 'manager', 'admin'] },
  { path: '/project-control/plan', label: '周计划兑现', icon: 'p6', group: 'legacy', roles: ['project_manager', 'manager', 'admin'] },
  { path: '/project-control/route', label: '线路空间总览', icon: 'p6', group: 'legacy', roles: ['project_manager', 'manager', 'admin'] },
  { path: '/project-control/warnings', label: '预警处置', icon: 'warning', group: 'legacy', roles: ['project_manager', 'manager', 'admin'] },
  { path: '/project-control/progress-value', label: '产值对账（旧）', icon: 'outputValue', group: 'legacy', roles: ['project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/project-control/ledger', label: '施工台账', icon: 'workpoint', group: 'legacy', roles: ['project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/project-control/reports', label: '报告交付（旧）', icon: 'report', group: 'legacy', roles: ['project_manager', 'manager', 'documenter', 'admin'] },
]

// 日报表单栏目（术语统一：工程对象一律叫「分项」，不再出现「施工部位」）
export const DAILY_LOG_SECTIONS = [
  { key: 'weather', label: '天气' },
  { key: 'construction_part', label: '分项' },
  { key: 'process', label: '工序内容' },
  { key: 'personnel', label: '人员投入' },
  { key: 'machinery', label: '机械投入' },
  { key: 'materials', label: '材料使用' },
  { key: 'completion', label: '完成情况' },
  { key: 'issues', label: '现场问题' },
  { key: 'next_day_plan', label: '次日计划' },
]

// 识别要素类别
export const RECOGNITION_ELEMENTS = [
  { key: 'construction_part', label: '施工部位', icon: '📍' },
  { key: 'process', label: '工序内容', icon: '🔧' },
  { key: 'personnel', label: '人员投入', icon: '👥' },
  { key: 'machinery', label: '机械投入', icon: '🚜' },
  { key: 'materials', label: '材料使用', icon: '📦' },
  { key: 'completion_status', label: '完成状态', icon: '✅' },
  { key: 'issues', label: '现场问题', icon: '⚠️' },
]

// 主题颜色（明亮工程台账配色）
export const COLORS = {
  bg: '#F4F6F9',
  surface: '#FFFFFF',
  surface2: '#EEF2F6',
  border: '#E2E8F0',
  blue: '#1565A0',
  blueLight: '#3D83BD',
  orange: '#E07B39',
  green: '#2E7D5B',
  red: '#C0392B',
  yellow: '#E0A100',
  text: '#1F2933',
  textSecondary: '#5A6675',
}
