import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rolldownOptions: { output: { codeSplitting: { groups: [
      { name: 'chart-math', test: /node_modules[\\/](d3-[^\\/]+|victory-vendor|decimal\.js-light)[\\/]/ },
      { name: 'charts', test: /node_modules[\\/]recharts[\\/]/ },
      { name: 'react', test: /node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/ },
    ] } } },
  },
})
