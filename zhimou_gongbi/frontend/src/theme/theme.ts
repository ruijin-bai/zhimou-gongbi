import { createTheme } from '@mui/material/styles'

/**
 * MUI 主题配置 — 明亮工程台账风格（生产级 B 端）
 * 背景 #F4F6F9 / 表面 #FFFFFF / 钢蓝 #1565A0 / 施工橙 #E07B39
 */
const theme = createTheme({
  palette: {
    mode: 'light',
    primary: {
      main: '#1565A0',
      light: '#3D83BD',
      dark: '#0F4E7A',
      contrastText: '#FFFFFF',
    },
    secondary: {
      main: '#E07B39',
      light: '#E9965C',
      dark: '#B85E22',
      contrastText: '#FFFFFF',
    },
    background: {
      default: '#F4F6F9',
      paper: '#FFFFFF',
    },
    success: {
      main: '#2E7D5B',
    },
    warning: {
      main: '#E0A100',
    },
    error: {
      main: '#C0392B',
    },
    info: {
      main: '#1565A0',
    },
    text: {
      primary: '#1F2933',
      secondary: '#5A6675',
    },
    divider: '#E2E8F0',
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
    body2: { fontSize: '0.75rem' },
    button: { textTransform: 'none', fontWeight: 600 },
  },
  shape: {
    borderRadius: 8,
  },
  components: {
    MuiButton: {
      styleOverrides: {
        root: {
          borderRadius: 8,
          padding: '8px 16px',
          boxShadow: 'none',
          '&:hover': { boxShadow: 'none' },
        },
        containedPrimary: {
          backgroundColor: '#1565A0',
          '&:hover': { backgroundColor: '#0F4E7A' },
        },
        containedSecondary: {
          backgroundColor: '#E07B39',
          '&:hover': { backgroundColor: '#B85E22' },
        },
      },
    },
    MuiCard: {
      styleOverrides: {
        root: {
          backgroundColor: '#FFFFFF',
          border: '1px solid #E2E8F0',
          borderRadius: 10,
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
          borderColor: '#E2E8F0',
          color: '#1F2933',
        },
        head: {
          fontWeight: 600,
          color: '#5A6675',
          backgroundColor: '#F4F6F9',
        },
      },
    },
    MuiChip: {
      styleOverrides: {
        root: {
          borderRadius: 6,
        },
      },
    },
    MuiDrawer: {
      styleOverrides: {
        paper: {
          backgroundColor: '#FFFFFF',
          borderRight: '1px solid #E2E8F0',
        },
      },
    },
    MuiDialog: {
      styleOverrides: {
        paper: {
          backgroundColor: '#FFFFFF',
        },
      },
    },
    MuiTooltip: {
      styleOverrides: {
        tooltip: {
          backgroundColor: '#1F2933',
          color: '#FFFFFF',
          border: '1px solid #1F2933',
        },
      },
    },
    MuiAppBar: {
      styleOverrides: {
        root: {
          backgroundColor: '#FFFFFF',
          borderBottom: '1px solid #E2E8F0',
          color: '#1F2933',
        },
      },
    },
    MuiOutlinedInput: {
      styleOverrides: {
        root: {
          backgroundColor: '#FFFFFF',
        },
      },
    },
    MuiTableHead: {
      styleOverrides: {
        root: {
          backgroundColor: '#F4F6F9',
        },
      },
    },
  },
})

export default theme
