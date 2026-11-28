import { ArcElement, BarElement, CategoryScale, Chart, Legend, LinearScale, Tooltip } from 'chart.js'

// Chart.js only bundles the parts that are registered; defaults match the dark theme.
Chart.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend)
Chart.defaults.color = '#8a938d'
Chart.defaults.borderColor = '#252a26'
Chart.defaults.font.family = getComputedStyle(document.documentElement).fontFamily
