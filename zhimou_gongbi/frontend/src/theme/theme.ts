import { createTheme } from '@mui/material/styles'
import { paletteColors, colors, radius, tableDensity } from './tokens'

/**
 * MUI 主题配置 — 明亮工程台账风格（生产级 B 端）
 * ⚠️ 阶段 4：全部样式值从 theme/tokens.ts 派生（Design Token 单一来源），本文件不再裸写 hex。
 */
const theme = createTheme({
  palette: {
    mode: 'light',
    ...paletteColors,
  },
  typography: {
    fontFamily: [
      '-apple-system', 'BlinkMacSystemFont', 'Segoe UI',
      'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei',
      'Helvetica Neue', 'Arial', 'sans-serif',
    ].join(','),
    h1: { fontSize: '2rem', fontWeight: 700 },
    h2: { fontSize: '1.5rem', fontWeight: 700 },
    h3: { fontSize: '1.25rem', fontWeight: 600 },
    h4: { fontSize: '1.125rem', fontWeight: 600 },
    h5: { fontSize: '1rem', fontWeight: 600 },
    h6: { fontSize: '0.875rem', fontWeight: 600 },
    body1: { fontSize: '0.875rem' },
    body2: { fontSize: '0.8125rem', lineHeight: 1.7 },
    caption: { fontSize: '0.75rem', lineHeight: 1.6 },
    button: { textTransform: 'none', fontWeight: 600 },
  },
  shape: {
    borderRadius: radius.lg,
  },
  components: {
    MuiButton: {
      styleOverrides: {
        root: {
          borderRadius: radius.lg,
          padding: '8px 16px',
          boxShadow: 'none',
          '&:hover': { boxShadow: 'none' },
        },
        containedPrimary: {
          backgroundColor: colors.primary,
          '&:hover': { backgroundColor: colors.primaryDark },
        },
        containedSecondary: {
          backgroundColor: colors.secondary,
          '&:hover': { backgroundColor: colors.secondaryDark },
        },
      },
    },
    MuiPaper: {
      styleOverrides: { root: { backgroundImage: 'none' }, outlined: { borderColor: colors.border, boxShadow: 'none' } },
    },
    MuiDialogTitle: { styleOverrides: { root: { fontSize: '1.125rem', fontWeight: 700, padding: '20px 24px', borderBottom: `1px solid ${colors.border}` } } },
    MuiDialogContent: { styleOverrides: { root: { paddingTop: '20px !important' } } },
    MuiDialogActions: { styleOverrides: { root: { padding: '12px 24px', borderTop: `1px solid ${colors.border}` } } },
    MuiTabs: { styleOverrides: { root: { minHeight: 42 } } },
    MuiTab: { styleOverrides: { root: { minHeight: 42, fontSize: 13, padding: '10px 16px' } } },
    MuiCard: {
      styleOverrides: {
        root: {
          backgroundColor: colors.surface,
          border: `1px solid ${colors.border}`,
          borderRadius: radius.card,
        },
      },
    },
    MuiTextField: {
      defaultProps: {
        size: 'small',
      },
    },
    MuiTableCell: {
      styleOverrides: {
        root: {
          borderColor: tableDensity.borderColor,
          color: colors.textPrimary,
          padding: tableDensity.rowPaddingY,
        },
        head: {
          fontWeight: tableDensity.headFontWeight,
          color: colors.textSecondary,
          backgroundColor: tableDensity.headBg,
        },
      },
    },
    MuiChip: {
      styleOverrides: {
        root: {
          borderRadius: radius.md,
        },
      },
    },
    MuiDrawer: {
      styleOverrides: {
        paper: {
          backgroundColor: colors.surface,
          borderRight: `1px solid ${colors.border}`,
        },
      },
    },
    MuiDialog: {
      styleOverrides: {
        paper: {
          backgroundColor: colors.surface,
          borderRadius: radius.dialog,
        },
      },
    },
    MuiTooltip: {
      styleOverrides: {
        tooltip: {
          backgroundColor: colors.textPrimary,
          color: colors.surface,
          border: `1px solid ${colors.textPrimary}`,
        },
      },
    },
    MuiAppBar: {
      styleOverrides: {
        root: {
          backgroundColor: colors.surface,
          borderBottom: `1px solid ${colors.border}`,
          color: colors.textPrimary,
        },
      },
    },
    MuiOutlinedInput: {
      styleOverrides: {
        root: {
          backgroundColor: colors.surface,
        },
      },
    },
    MuiTableHead: {
      styleOverrides: {
        root: {
          backgroundColor: tableDensity.headBg,
        },
      },
    },
  },
})

export default theme
