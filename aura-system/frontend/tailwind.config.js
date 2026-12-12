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
        sans: ['"Public Sans"', 'system-ui', 'sans-serif'],
        serif: ['"Newsreader"', '"Source Serif 4"', 'Georgia', 'serif'],
        mono: ['"IBM Plex Mono"', 'monospace'],
      },
      colors: {
        ivory: {
          50: '#F6FAF8',
          100: '#EBF4F1',
          200: '#DCEBE5',
          300: '#CFE2DA',
          400: '#B5D3C7',
          500: '#8FB5A5',
        },
        terracotta: {
          50: '#EBF4F1',
          100: '#D6EAE2',
          200: '#B0D5C6',
          300: '#86C0AA',
          400: '#63B294',
          500: '#3F9A7C',
          600: '#1E7B5E',
          700: '#17684F',
          800: '#125440',
          900: '#0F3F32',
        },
        navy: {
          50: '#EEF5F2',
          100: '#D8E8E1',
          200: '#B7D2C7',
          300: '#8FB5A5',
          400: '#5F9482',
          500: '#3F7766',
          600: '#2D5F50',
          700: '#1F4A3D',
          800: '#0F3F32',
          900: '#0B2F26',
          950: '#071E19',
        }
      }
    },
  },
  plugins: [],
};
