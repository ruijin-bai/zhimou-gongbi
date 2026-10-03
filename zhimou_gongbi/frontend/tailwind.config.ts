import type { Config } from 'tailwindcss'

const config: Config = {
  content: [
    './index.html',
    './src/**/*.{js,ts,jsx,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        // 明亮工程台账主题
        'zh-bg': '#F4F6F9',
        'zh-surface': '#FFFFFF',
        'zh-surface-2': '#EEF2F6',
        'zh-border': '#E2E8F0',
        'zh-blue': '#1565A0',
        'zh-blue-light': '#3D83BD',
        'zh-orange': '#E07B39',
        'zh-orange-light': '#E9965C',
        'zh-green': '#2E7D5B',
        'zh-red': '#C0392B',
        'zh-yellow': '#E0A100',
        'zh-text': '#1F2933',
        'zh-text-secondary': '#5A6675',
      },
      animation: {
        'fade-in': 'fade-in 0.3s ease-out',
        'slide-up': 'slide-up 0.3s ease-out',
      },
      keyframes: {
        'fade-in': {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        'slide-up': {
          '0%': { transform: 'translateY(20px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
      },
    },
  },
  plugins: [],
}

export default config
