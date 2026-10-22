<template>
    <div class="chart">
        <Bar :data="chartData" :options="chartOptions" />
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Bar } from 'vue-chartjs'
import type { ChartData, ChartOptions } from 'chart.js'
import {
    BarElement,
    CategoryScale,
    Chart as ChartJS,
    Legend,
    LinearScale,
    Title,
    Tooltip,
} from 'chart.js'
import { HISTORY_MONTHS } from '@/data/profiles'
import { formatCompact, formatRub } from '@/lib/format'
import { useChartTheme } from '@/lib/useChartTheme'

ChartJS.register(CategoryScale, LinearScale, BarElement, Title, Tooltip, Legend)

interface Props {
    revenue: readonly number[]
    profit: readonly number[]
}

const props = defineProps<Props>()

const { colors } = useChartTheme()

const chartData = computed<ChartData<'bar'>>(() => ({
    labels: [...HISTORY_MONTHS],
    datasets: [
        {
            label: 'Выручка',
            data: [...props.revenue],
            backgroundColor: colors.value.barRevenue,
            borderRadius: 6,
            barPercentage: 0.75,
            categoryPercentage: 0.6,
            order: 2,
        },
        {
            label: 'Прибыль',
            data: [...props.profit],
            backgroundColor: props.profit.map((p) =>
                p < 0 ? colors.value.barProfitNeg : colors.value.barProfit,
            ),
            borderRadius: 6,
            barPercentage: 0.75,
            categoryPercentage: 0.6,
            order: 1,
        },
    ],
}))

const chartOptions = computed<ChartOptions<'bar'>>(() => ({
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
                color: colors.value.textMuted,
            },
        },
        tooltip: {
            backgroundColor: colors.value.tooltipBg,
            titleColor: colors.value.tooltipText,
            bodyColor: colors.value.tooltipText,
            padding: 10,
            titleFont: { size: 12, weight: 600 },
            bodyFont: { size: 12 },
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
            ticks: { color: colors.value.text, font: { size: 11, weight: 600 } },
        },
        y: {
            grid: { color: colors.value.grid },
            ticks: {
                color: colors.value.textMuted,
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
    height: 280px;

    @media (max-width: 640px) {
        height: 220px;
    }
}
</style>