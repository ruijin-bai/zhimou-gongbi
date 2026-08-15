/** 常量定义 — 状态标签/角色/导航项/颜色 */
import type { UserRole, DailyLogStatus, RecognitionStatus, RecognitionSource } from '../types'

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
  draft: '草稿',
  pending_review: '待复核',
  submitted: '已提交',
  returned: '已退回',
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
export const RECOGNITION_SOURCE_LABELS: Record<RecognitionSource, string> = {
  ai: '系统识别',
  rule_engine: '规则引擎',
}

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
}

export const NAV_ITEMS: NavItem[] = [
  { path: '/dashboard', label: '项目看板', icon: 'dashboard', roles: ['technician', 'project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/images', label: '影像中心', icon: 'image', roles: ['technician', 'project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/daily-logs', label: '日报管理', icon: 'dailyLog', roles: ['technician', 'project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/reports', label: '周报月报', icon: 'report', roles: ['technician', 'project_manager', 'manager', 'documenter', 'admin'] },
  { path: '/workpoints', label: '分部分项', icon: 'workpoint', roles: ['technician', 'project_manager', 'manager', 'admin'] },
  { path: '/output-value', label: '产值统计', icon: 'outputValue', roles: ['technician', 'project_manager', 'manager', 'admin'] },
  { path: '/issues', label: '现场问题', icon: 'warning', roles: ['technician', 'project_manager', 'manager', 'admin'] },
  {
    path: '/settings',
    label: '系统管理',
    icon: 'settings',
    roles: ['admin'],
    children: [
      { path: '/settings/users', label: '用户管理', icon: 'settings', roles: ['admin'] },
      { path: '/settings/projects', label: '项目管理', icon: 'project', roles: ['admin'] },
      { path: '/settings/templates', label: '日报模板', icon: 'report', roles: ['admin'] },
      { path: '/settings/ai-model', label: '模型配置', icon: 'ai', roles: ['admin'] },
    ],
  },
]

// 日报表单栏目
export const DAILY_LOG_SECTIONS = [
  { key: 'weather', label: '天气' },
  { key: 'construction_part', label: '施工部位' },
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
