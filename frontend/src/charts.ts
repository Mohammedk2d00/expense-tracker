import { ArcElement, BarElement, CategoryScale, Chart, Legend, LinearScale, Tooltip } from 'chart.js'
import { reducedMotion } from './components/ui.tsx'

// Chart.js only bundles the parts that are registered; defaults match the dark theme.
Chart.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend)
Chart.defaults.color = '#8a938d'
Chart.defaults.borderColor = '#252a26'
Chart.defaults.font.family = getComputedStyle(document.documentElement).fontFamily

export const motion = !reducedMotion()

// donut: segments sweep round and grow out from the centre
export const donutAnimation = motion
  ? { animateRotate: true, animateScale: true, duration: 1100, easing: 'easeOutQuart' as const }
  : false

// bars: rise from the axis one after another, income just before spent
export const barAnimation = motion
  ? {
      duration: 800,
      easing: 'easeOutQuart' as const,
      delay: (ctx: { type: string; mode: string; dataIndex: number; datasetIndex: number }) =>
        ctx.type === 'data' && ctx.mode === 'default' ? 300 + ctx.dataIndex * 90 + ctx.datasetIndex * 45 : 0,
    }
  : false
