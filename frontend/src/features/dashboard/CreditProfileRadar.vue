<template>
    <div class="radar-card">
        <div class="radar-card__head">
            <div>
                <h2 class="radar-card__title">Профиль условий кредита</h2>
                <p class="radar-card__sub">Синхронизировано с калькулятором · 100 = лучшее значение</p>
            </div>
        </div>

        <div class="radar-card__layout">
            <div class="radar-total">
                <div class="radar-total__score-wrap">
                    <NumberFlow :value="totalScore" class="radar-total__score" />
                    <span class="radar-total__max">/100</span>
                </div>
                <div class="radar-total__status">{{ statusText }}</div>
                <div class="radar-total__warning">
                    <i class="fa-solid fa-triangle-exclamation" />
                    Слабое место: <b>{{ weakestAxis.name }}</b>
                </div>
            </div>

            <div class="radar-chart-wrap">
                <Radar :data="chartData" :options="chartOptions" />
            </div>

            <div class="radar-axes">
                <div v-for="axis in axes" :key="axis.name" class="radar-axis">
                    <div class="radar-axis__head">
                        <span><i :class="`fa-solid ${axis.icon}`" /> {{ axis.name }}</span>
                        <b>{{ axis.value }}</b>
                    </div>
                    <div class="radar-axis__bar">
                        <i :style="{ width: `${axis.value}%` }" :class="{ 'is-danger': axis.value < 40 }" />
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Radar } from 'vue-chartjs'
import { Chart as ChartJS, RadialLinearScale, PointElement, LineElement, Filler, Tooltip, Legend } from 'chart.js'
import NumberFlow from '@number-flow/vue'

ChartJS.register(RadialLinearScale, PointElement, LineElement, Filler, Tooltip, Legend)

interface Props {
    amount: number
    term: number
    rate: number
    monthlyPayment: number
    avgProfit: number
    avgRevenue: number
}

const props = defineProps<Props>()

const axes = computed(() => {
    const comfort = props.avgProfit > 0 ? Math.max(0, Math.min(100, 100 - (props.monthlyPayment / props.avgProfit) * 100)) : 0
    const price = Math.max(0, Math.min(100, 100 - ((props.rate - 15) / (35 - 15)) * 100))
    const overpayTotal = props.monthlyPayment * props.term - props.amount
    const overpayPct = (overpayTotal / props.amount) * 100
    const overpayControl = Math.max(0, Math.min(100, 100 - overpayPct))
    const debtFreedom = Math.max(0, Math.min(100, 100 - ((props.term - 3) / (60 - 3)) * 100))
    const scale = props.avgRevenue > 0 ? Math.max(0, Math.min(100, (props.amount / props.avgRevenue) * 100)) : 0

    return [
        { name: 'Комфорт платежа', value: Math.round(comfort), icon: 'fa-wallet' },
        { name: 'Ценовая выгода', value: Math.round(price), icon: 'fa-tag' },
        { name: 'Контроль переплаты', value: Math.round(overpayControl), icon: 'fa-percent' },
        { name: 'Свобода от долга', value: Math.round(debtFreedom), icon: 'fa-calendar-days' },
        { name: 'Масштаб', value: Math.round(scale), icon: 'fa-chart-simple' },
    ]
})

const totalScore = computed(() => Math.round(axes.value.reduce((s, a) => s + a.value, 0) / axes.value.length))
const statusText = computed(() => totalScore.value >= 45 ? 'Сбалансированные условия' : 'Высокая нагрузка')
const weakestAxis = computed(() => [...axes.value].sort((a, b) => a.value - b.value)[0])

const chartData = computed(() => ({
    labels: axes.value.map(a => a.name),
    datasets: [{
        data: axes.value.map(a => a.value),
        backgroundColor: 'rgba(239, 49, 36, 0.08)',
        borderColor: 'rgba(239, 49, 36, 0.6)',
        pointBackgroundColor: '#ef3124',
        pointBorderColor: '#fff',
        pointBorderWidth: 1.5,
        pointRadius: 3,
        pointHoverRadius: 5,
        borderWidth: 1.5,
    }]
}))

const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 800, easing: 'easeOutQuart' as const },
    scales: {
        r: {
            min: 0,
            max: 100,
            ticks: { display: false, stepSize: 20 },
            grid: { color: 'rgba(0,0,0,0.05)' },
            angleLines: { color: 'rgba(0,0,0,0.05)' },
            pointLabels: { display: false }
        }
    },
    plugins: {
        legend: { display: false },
        tooltip: {
            enabled: true,
            backgroundColor: '#202124',
            titleFont: { size: 13, weight: 'bold' as const },
            bodyFont: { size: 12 },
            padding: 10,
            displayColors: false,
            callbacks: {
                title: (context: any) => context[0].label,
                label: (context: any) => `Оценка: ${context.parsed.r} из 100`
            }
        }
    }
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.radar-card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
}

.radar-card__head {
    margin-bottom: 24px;
}

.radar-card__title {
    font-size: 18px;
    margin-bottom: 4px;
}

.radar-card__sub {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.radar-card__layout {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 24px;
    align-items: center;

    @include media-lg {
        grid-template-columns: 1fr;
        justify-items: center;
        gap: 32px;
    }
}

.radar-total {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    padding: 24px 16px;
    background: var(--color-bg-muted);
    border-radius: var(--radius-md);
    width: 100%;
    grid-column: 1 / -1;
}

.radar-total__score-wrap {
    display: flex;
    align-items: baseline;
    gap: 4px;
}

.radar-total__score {
    font-size: 48px;
    font-weight: 800;
    line-height: 1;
    letter-spacing: -2px;
    display: flex;
}

.radar-total__max {
    font-size: 16px;
    font-weight: 600;
    color: var(--color-ink-soft);
}

.radar-total__status {
    font-size: 13px;
    font-weight: 600;
    margin-top: 8px;
    color: var(--color-ink);
}

.radar-total__warning {
    margin-top: 16px;
    font-size: 11px;
    color: var(--color-warn);
    background: var(--color-warn-soft);
    padding: 8px 12px;
    border-radius: var(--radius-sm);
    display: flex;
    align-items: center;
    gap: 6px;
    line-height: 1.3;
}

.radar-chart-wrap {
    position: relative;
    height: 260px;
    width: 100%;
    max-width: 320px;
}

.radar-axes {
    display: flex;
    flex-direction: column;
    gap: 16px;
    width: 100%;
}

.radar-axis__head {
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    margin-bottom: 6px;
    font-weight: 500;
    color: var(--color-ink-soft);

    i {
        margin-right: 4px;
        opacity: 0.7;
    }

    b {
        color: var(--color-ink);
    }
}

.radar-axis__bar {
    height: 4px;
    background: var(--color-line);
    border-radius: 2px;
    overflow: hidden;

    i {
        display: block;
        height: 100%;
        background: var(--color-ink);
        border-radius: 2px;
        transition: width 0.6s cubic-bezier(0.4, 0, 0.2, 1);

        &.is-danger {
            background: var(--color-negative);
        }
    }
}
</style>