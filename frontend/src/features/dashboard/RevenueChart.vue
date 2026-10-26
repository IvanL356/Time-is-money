<template>
    <div class="chart">
        <Bar :data="chartData" :options="chartOptions" />
    </div>
</template>

<script setup lang="ts">
import { shallowRef, watch } from 'vue'
import { Bar } from 'vue-chartjs'
import type { ChartData, ChartOptions } from 'chart.js'
import {
    BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Title, Tooltip,
} from 'chart.js'
import { formatCompact, formatRub } from '@/lib/format'

ChartJS.register(CategoryScale, LinearScale, BarElement, Title, Tooltip, Legend)

interface Props {
    revenue: readonly number[]
    profit: readonly number[]
    labels?: readonly string[]
}

const props = defineProps<Props>()

const chartData = shallowRef<ChartData<'bar'>>({
    labels: ['1', '2', '3', '4', '5', '6'],
    datasets: [
        { label: 'Выручка', data: [0, 0, 0, 0, 0, 0], backgroundColor: '#d8dbe0', borderRadius: 6, order: 2 },
        { label: 'Прибыль', data: [0, 0, 0, 0, 0, 0], backgroundColor: '#555c66', borderRadius: 6, order: 1 },
    ],
})

watch(
    () => [props.revenue, props.profit, props.labels],
    () => {
        const revenue = props.revenue?.length ? [...props.revenue] : [0, 0, 0, 0, 0, 0]
        const profit = props.profit?.length ? [...props.profit] : [0, 0, 0, 0, 0, 0]
        const labels = props.labels?.length ? [...props.labels] : ['1', '2', '3', '4', '5', '6']

        chartData.value = {
            labels,
            datasets: [
                { label: 'Выручка', data: revenue, backgroundColor: '#d8dbe0', borderRadius: 6, barPercentage: 0.75, categoryPercentage: 0.6, order: 2 },
                { label: 'Прибыль', data: profit, backgroundColor: profit.map(p => p < 0 ? '#b91c1c' : '#555c66'), borderRadius: 6, barPercentage: 0.75, categoryPercentage: 0.6, order: 1 },
            ],
        }
    },
    { immediate: true, deep: true }
)

const chartOptions: ChartOptions<'bar'> = {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 800, easing: 'easeOutQuart' },
    interaction: { mode: 'index', intersect: false },
    plugins: {
        legend: {
            position: 'top', align: 'end',
            labels: { boxWidth: 8, boxHeight: 8, usePointStyle: true, pointStyle: 'circle', font: { size: 11 }, color: '#737378' },
        },
        tooltip: {
            backgroundColor: '#202124', padding: 10,
            titleFont: { size: 12, weight: 600 }, bodyFont: { size: 12 },
            callbacks: { label: (ctx) => `${ctx.dataset.label ?? ''}: ${ctx.parsed.y !== null ? formatRub(ctx.parsed.y) : '—'}` },
        },
    },
    scales: {
        x: { grid: { display: false }, ticks: { color: '#6b6d72', font: { size: 11, weight: 600 } } },
        y: { grid: { color: '#eef0f2' }, ticks: { color: '#85888e', font: { size: 11 }, callback: (value) => formatCompact(Number(value)) } },
    },
}
</script>

<style scoped lang="scss">
.chart {
    position: relative;
    height: 280px;

    @media (max-width: 640px) {
        height: 220px;
    }
}
</style>