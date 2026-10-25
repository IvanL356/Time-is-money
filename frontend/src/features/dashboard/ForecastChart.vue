<template>
    <div class="chart">
        <Line :data="chartData" :options="chartOptions" />
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Line } from 'vue-chartjs'
import type { ChartData, ChartOptions } from 'chart.js'
import {
    CategoryScale,
    Chart as ChartJS,
    Filler,
    Legend,
    LinearScale,
    LineElement,
    PointElement,
    Title,
    Tooltip,
} from 'chart.js'
import { FORECAST_MONTHS, HISTORY_MONTHS } from '@/data/profiles'
import { formatCompact, formatRub } from '@/lib/format'
import type { ForecastPoint, ProfileAnalysis } from '@/types/company'

ChartJS.register(
    CategoryScale,
    LinearScale,
    PointElement,
    LineElement,
    Filler,
    Title,
    Tooltip,
    Legend,
)

interface Props {
    analysis: ProfileAnalysis
}

const props = defineProps<Props>()

const labels = computed(() => [...HISTORY_MONTHS, ...FORECAST_MONTHS])

const factData = computed<(number | null)[]>(() => {
    const actual = props.analysis.profit
    return [...actual, ...FORECAST_MONTHS.map(() => null)]
})

const forecastData = computed<(number | null)[]>(() => {
    const lastActual = props.analysis.profit[props.analysis.profit.length - 1]
    return [
        ...HISTORY_MONTHS.slice(0, -1).map(() => null),
        lastActual,
        ...props.analysis.forecast.map((p: ForecastPoint) => p.y),
    ]
})

const upperBand = computed<(number | null)[]>(() => {
    const lastActual = props.analysis.profit[props.analysis.profit.length - 1]
    return [
        ...HISTORY_MONTHS.slice(0, -1).map(() => null),
        lastActual,
        ...props.analysis.forecast.map((p) => p.y + p.band),
    ]
})

const lowerBand = computed<(number | null)[]>(() => {
    const lastActual = props.analysis.profit[props.analysis.profit.length - 1]
    return [
        ...HISTORY_MONTHS.slice(0, -1).map(() => null),
        lastActual,
        ...props.analysis.forecast.map((p) => p.y - p.band),
    ]
})

const chartData = computed<ChartData<'line'>>(() => ({
    labels: labels.value,
    datasets: [
        {
            label: 'Верхняя граница (95%)',
            data: upperBand.value,
            borderColor: 'transparent',
            backgroundColor: 'rgba(85, 92, 102, 0.08)',
            fill: '+1',
            pointRadius: 0,
            pointHoverRadius: 0,
            tension: 0.15,
        },
        {
            label: 'Нижняя граница (95%)',
            data: lowerBand.value,
            borderColor: 'transparent',
            pointRadius: 0,
            pointHoverRadius: 0,
            tension: 0.15,
        },
        {
            label: 'Факт',
            data: factData.value,
            borderColor: '#18191b',
            backgroundColor: '#18191b',
            borderWidth: 2.5,
            pointRadius: 4,
            pointHoverRadius: 6,
            pointBackgroundColor: '#fff',
            pointBorderColor: '#18191b',
            pointBorderWidth: 2.5,
            fill: false,
            tension: 0.15,
        },
        {
            label: 'Прогноз',
            data: forecastData.value,
            borderColor: '#555c66',
            backgroundColor: '#555c66',
            borderWidth: 2.5,
            borderDash: [7, 6],
            pointRadius: 4,
            pointHoverRadius: 6,
            pointBackgroundColor: '#555c66',
            fill: false,
            tension: 0.15,
        },
    ],
}))

const chartOptions = computed<ChartOptions<'line'>>(() => ({
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: 'index', intersect: false },
    plugins: {
        legend: {
            position: 'top',
            align: 'end',
            labels: {
                boxWidth: 8,
                boxHeight: 8,
                usePointStyle: true,
                pointStyle: 'circle',
                font: { size: 11 },
                color: '#737378',
                filter: (item) => !item.text.includes('граница'),
            },
        },
        tooltip: {
            backgroundColor: '#202124',
            padding: 10,
            titleFont: { size: 12, weight: 600 },
            bodyFont: { size: 12 },
            filter: (item) => !item.dataset.label?.includes('граница'),
            callbacks: {
                label: (ctx) => {
                    const v = ctx.parsed.y
                    return `${ctx.dataset.label ?? ''}: ${v !== null ? formatRub(v) : '—'}`
                },
            },
        },
    },
    scales: {
        x: {
            grid: { display: false },
            ticks: { color: '#6b6d72', font: { size: 11, weight: 600 } },
        },
        y: {
            grid: { color: '#eef0f2' },
            ticks: {
                color: '#85888e',
                font: { size: 11 },
                callback: (value) => formatCompact(Number(value)),
            },
        },
    },
}))
</script>

<style scoped lang="scss">
.chart {
    position: relative;
    height: 320px;

    @media (max-width: 640px) {
        height: 260px;
    }
}
</style>