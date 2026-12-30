import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        canvas: '#0B0E14',
        surface: '#12161F',
        elevated: '#181E2A',
        border: '#222938',
        finance: {
          DEFAULT: '#10B981',
          light: '#34D399',
          dim: '#065F46',
        },
        ai: {
          DEFAULT: '#8B5CF6',
          indigo: '#6366F1',
          light: '#A78BFA',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
    },
  },
  plugins: [],
};

export default config;
