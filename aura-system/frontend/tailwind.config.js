/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'monospace'],
      },
      colors: {
        ivory: {
          50: '#F8FCEF',
          100: '#F1F9E0',
          200: '#E6F3C9',
          300: '#D8EBAD',
          400: '#C3DD88',
          500: '#A5C25F',
        },
        terracotta: {
          50: '#F6FBEA',
          100: '#E9F5CC',
          200: '#D3EA9C',
          300: '#B8DB68',
          400: '#9BC944',
          500: '#7DB33A',
          600: '#5E9930',
          700: '#3F7F2B',
          800: '#326A24',
          900: '#27551D',
        },
        navy: {
          50: '#F3F8EC',
          100: '#E0EBD0',
          200: '#C2D6A8',
          300: '#9FBD80',
          400: '#7DA25C',
          500: '#5E8742',
          600: '#4A6F35',
          700: '#38572B',
          800: '#1F3A25',
          900: '#17301E',
          950: '#0E1D13',
        }
      }
    },
  },
  plugins: [],
};
