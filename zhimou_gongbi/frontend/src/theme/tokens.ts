/**
 * tokens.ts — Design Token 单一来源（阶段 4）
 *
 * 所有语义色 / 间距 / 圆角 / 边框 / 表格密度在此定义；
 * theme.ts 由本文件派生，组件代码引用 tokens 而非裸写 hex。
 * 新代码禁止裸写 hex（守卫：新增文件由 review 把关，存量分批替换）。
 *
 * 视觉方向（白总 2026-09-20）：紧凑、清晰、表格优先、边框分区、少阴影少留白，
 * 参考 Primavera P6 / ArcGIS Pro / 成熟 ERP；禁止渐变与营销 SaaS 风。
 */

// ── 语义色 ──
export const colors = {
  // 品牌
  primary: '#1565A0',
  primaryLight: '#3D83BD',
  primaryDark: '#0F4E7A',
  secondary: '#E07B39',
  secondaryLight: '#E9965C',
  secondaryDark: '#B85E22',
  // 表面
  bg: '#F4F6F9',
  surface: '#FFFFFF',
  surfaceAlt: '#F8FAFC',
  // 文本
  textPrimary: '#1F2933',
  textSecondary: '#5A6675',
  textDisabled: '#9AA5B1',
  // 状态
  success: '#2E7D5B',
  successBg: '#EDF8F2',
  warning: '#E0A100',
  warningBg: '#FDF6E7',
  error: '#C0392B',
  errorBg: '#FDEEEC',
  info: '#1565A0',
  infoBg: '#EEF4FB',
  // 边框
  border: '#E2E8F0',
  borderStrong: '#C4CDD5',
  // 状态徽标（进度灯等业务语义）
  statusGreen: '#20834F',
  statusRed: '#C0392B',
  statusAmber: '#E0A100',
} as const

// ── 字体层级（与 theme.typography 对应）──
export const fontSize = {
  h1: '2rem',
  h2: '1.5rem',
  h3: '1.25rem',
  h4: '1.125rem',
  h5: '1rem',
  h6: '0.875rem',
  body: '0.875rem',
  small: '0.75rem',
  caption: '0.6875rem',
} as const

// ── 间距（4px 基数）──
export const spacing = {
  xs: 0.5, // 4px
  sm: 1, // 8px
  md: 2, // 16px
  lg: 3, // 24px
  xl: 4, // 32px
} as const

// ── 圆角（紧凑工程风格：小圆角）──
export const radius = {
  sm: 4,
  md: 6,
  lg: 8,
  card: 8,
  dialog: 10,
  pill: 999,
} as const

// ── 边框 ──
export const border = {
  thin: `1px solid ${colors.border}`,
  strong: `1px solid ${colors.borderStrong}`,
  leftAccent: (color: string) => `4px solid ${color}`,
} as const

// ── 表格密度（工程软件：紧凑行高）──
export const tableDensity = {
  rowPaddingY: '6px 8px',
  headBg: colors.bg,
  headFontWeight: 600,
  borderColor: colors.border,
  minHeight: 40,
} as const

/** 供 MUI palette 直接使用的对象 */
export const paletteColors = {
  primary: { main: colors.primary, light: colors.primaryLight, dark: colors.primaryDark, contrastText: '#FFFFFF' },
  secondary: { main: colors.secondary, light: colors.secondaryLight, dark: colors.secondaryDark, contrastText: '#FFFFFF' },
  background: { default: colors.bg, paper: colors.surface },
  success: { main: colors.success },
  warning: { main: colors.warning },
  error: { main: colors.error },
  info: { main: colors.info },
  text: { primary: colors.textPrimary, secondary: colors.textSecondary },
  divider: colors.border,
} as const
