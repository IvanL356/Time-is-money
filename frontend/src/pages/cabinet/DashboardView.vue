<template>
    <section class="dashboard">
        <div v-if="!companyStore.loading && !companyStore.currentCompany" class="state-msg">
            У вас пока нет компаний.
        </div>

        <template v-else-if="companyStore.currentCompany">
            <div class="loading-bar" v-if="financesStore.loading"></div>
            <div class="dashboard__content" :class="{ 'is-loading': financesStore.loading }">
                <header class="dashboard__head">
                    <div class="dashboard__eyebrow">{{ companyStore.currentCompany.activity }}</div>
                    <h1 class="dashboard__title">Финансовая сводка</h1>
                    <p class="dashboard__sub">
                        {{ companyStore.currentCompany.name }} ·
                        {{ companyStore.currentCompany.legal_form === 'ip' ? 'ИП' : 'ООО' }} ·
                        На рынке {{ companyStore.currentCompany.business_age_months }} мес.
                    </p>
                </header>

                <TransitionGroup name="fade" tag="div" class="kpis">
                    <KpiCard key="rev" label="Выручка (средняя за 6 мес)" :value="formatRub(avgRevenue)" />
                    <KpiCard key="prof" label="Прибыль (средняя за 6 мес)" :value="formatRub(avgProfit)"
                        :tone="avgProfit < 0 ? 'negative' : 'default'" />
                    <KpiCard key="pmkm" label="ПМкМ (последний месяц)"
                        :value="financesStore.finances?.pmkm ? financesStore.finances.pmkm.toFixed(1) + '%' : '—'"
                        :tone="(financesStore.finances?.pmkm ?? 0) >= 0 ? 'positive' : 'negative'" />
                    <KpiCard key="strat" label="Стратегия по ПМкМ" :value="strategyTitle" />
                </TransitionGroup>

                <div class="grid2">
                    <div class="card">
                        <h2 class="card__title">Выручка и прибыль, ₽</h2>
                        <p class="card__sub">Соотношение по месяцам</p>
                        <RevenueChart :revenue="revenueData" :profit="profitData" :labels="monthLabels" />
                    </div>

                    <div class="card">
                        <h2 class="card__title">Прибыль месяц к месяцу</h2>
                        <p class="card__sub">ПМкМ — изменение чистой прибыли</p>
                        <MonthlyChangesTable v-if="analysisMock" :analysis="analysisMock" />
                        <div v-else class="state-msg" style="padding: 20px 0;">Ожидание данных...</div>
                    </div>
                </div>
                <div class="card card--wide" v-if="analysisFull">
                    <div class="card__head">
                        <div>
                            <h2 class="card__title">Регрессионный прогноз прибыли</h2>
                            <p class="card__sub">
                                Линейная регрессия по фактическим данным и прогноз на 6 месяцев при сохранении текущей
                                динамики
                            </p>
                        </div>
                    </div>
                    <ForecastChart :analysis="analysisFull" />
                    <div class="forecast-stats">
                        <div>
                            <div class="forecast-stats__label">Уравнение тренда</div>
                            <div class="forecast-stats__value">
                                y = {{ formatCompact(analysisFull.intercept) }} + {{ formatCompact(analysisFull.slope)
                                }}·x
                            </div>
                        </div>
                        <div>
                            <div class="forecast-stats__label">Точность модели (R²)</div>
                            <div class="forecast-stats__value">
                                {{ analysisFull.rSquared.toFixed(2).replace('.', ',') }}
                            </div>
                        </div>
                        <div>
                            <div class="forecast-stats__label">Прогноз на сентябрь</div>
                            <div class="forecast-stats__value"
                                :class="{ 'forecast-stats__value--negative': analysisFull.forecast[5].y < 0 }">
                                {{ formatRub(analysisFull.forecast[5].y) }}
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </template>
    </section>
</template>

<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import type { ProfileAnalysis } from '@/types/company'
import { useCompanyStore } from '@/stores/company'
import { useFinancesStore } from '@/stores/finances'
import { formatRub, formatCompact } from '@/lib/format'
import { analyzeProfile } from '@/lib/calculations'
import KpiCard from '@/features/dashboard/KpiCard.vue'
import RevenueChart from '@/features/dashboard/RevenueChart.vue'
import MonthlyChangesTable from '@/features/dashboard/MonthlyChangesTable.vue'
import ForecastChart from '@/features/dashboard/ForecastChart.vue'

const companyStore = useCompanyStore()
const financesStore = useFinancesStore()

onMounted(async () => {
    await companyStore.fetchCompanies()
})

watch(
    () => companyStore.currentCompany?.id,
    (newId) => {
        if (newId) {
            financesStore.fetchFinances(companyStore.currentCompany!.slug)
        }
    },
    { immediate: true }
)

const revenueData = computed(() => financesStore.finances?.months.map(m => m.revenue) || [])
const profitData = computed(() => financesStore.finances?.months.map(m => m.profit) || [])
const monthLabels = computed(() => financesStore.finances?.months.map(m => new Date(m.month).toLocaleString('ru-RU', { month: 'short' })) || [])

const analysisMock = computed<ProfileAnalysis | null>(() => {
    const f = financesStore.finances
    if (!f || !f.months || f.months.length === 0) return null
    const revenue = f.months.map(m => m.revenue)
    const profit = f.months.map(m => m.profit)
    const monthlyChanges = f.months.map(m => m.pmkm || 0)
    const totalRevenue = revenue.reduce((s, v) => s + v, 0)
    const totalProfit = profit.reduce((s, v) => s + v, 0)
    return {
        revenue, profit, monthlyChanges,
        averageMonthlyChange: monthlyChanges.reduce((s, v) => s + v, 0) / monthlyChanges.length,
        totalRevenue, totalProfit,
        averageRevenue: totalRevenue / revenue.length,
        averageProfit: totalProfit / profit.length,
        margin: (totalProfit / totalRevenue) * 100,
        decliningMonths: monthlyChanges.filter(c => c < 0).length,
        intercept: 0, slope: 0, rSquared: 0, standardError: 0, forecast: [], recommendedStrategy: 'balance'
    } as unknown as ProfileAnalysis
})

const avgRevenue = computed(() => analysisMock.value?.averageRevenue || 0)
const avgProfit = computed(() => analysisMock.value?.averageProfit || 0)
const strategyTitle = computed(() => {
    const s = financesStore.finances?.recommended_strategy
    if (s === 'profitability') return 'Выйти в плюс'
    if (s === 'growth') return 'Нарастить выручку'
    if (s === 'balance') return 'Найти баланс'
    return '—'
})

const analysisFull = computed<ProfileAnalysis | null>(() => {
    const f = financesStore.finances
    if (!f || !f.months || f.months.length < 2) return null

    const revenue = f.months.map(m => m.revenue)
    const profit = f.months.map(m => m.profit)
    const fakeProfile = {
        revenue: [revenue[0], ...revenue],
        profit: [profit[0], ...profit],
    } as any

    try {
        return analyzeProfile(fakeProfile)
    } catch (e) {
        console.error('Ошибка регрессии', e)
        return null
    }
})
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.dashboard {
    display: flex;
    flex-direction: column;
    gap: 24px;
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
}

.state-msg {
    padding: 40px;
    text-align: center;
    color: var(--color-ink-soft);
}

.dashboard__head {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.dashboard__eyebrow {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.dashboard__title {
    font-size: 32px;

    @include media-sm {
        font-size: 26px;
    }
}

.dashboard__sub {
    font-size: 13px;
    color: var(--color-ink-soft);
}

.kpis {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0;
    padding: 24px 0;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);

    >* {
        border-right: 1px solid var(--color-line);
    }

    >*:last-child {
        border-right: 0;
    }

    @include media-md {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        padding: 0;

        >* {
            border-right: 0;

            &:nth-child(-n + 2) {
                border-bottom: 1px solid var(--color-line);
            }

            &:nth-child(odd) {
                border-right: 1px solid var(--color-line);
            }
        }
    }

    @include media-sm {
        grid-template-columns: 1fr;

        >* {
            border-right: 0 !important;
            border-bottom: 1px solid var(--color-line);

            &:last-child {
                border-bottom: 0;
            }
        }
    }
}

.grid2 {
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
    gap: 24px;

    @include media-md {
        grid-template-columns: 1fr;
        gap: 16px;
    }
}

.card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;

    @include media-sm {
        padding: 20px;
    }
}

.card__title {
    font-size: 18px;
    margin-bottom: 6px;
}

.card__sub {
    font-size: 12px;
    color: var(--color-ink-soft);
    line-height: 1.5;
    margin-bottom: 16px;
}

.forecast-stats {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 16px;
    padding-top: 20px;
    margin-top: 20px;
    border-top: 1px solid var(--color-line);

    @include media-sm {
        grid-template-columns: 1fr;
    }
}

.forecast-stats__label {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.forecast-stats__value {
    margin-top: 3px;
    font-size: 16px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;

    &--negative {
        color: var(--color-negative);
    }
}

.loading-bar {
    position: absolute;
    top: 0;
    left: 0;
    height: 2px;
    background: var(--color-accent);
    width: 100%;
    animation: loading-pulse 1.5s infinite ease-in-out;
    z-index: 10;
}

@keyframes loading-pulse {
    0% {
        transform: scaleX(0);
        transform-origin: left;
    }

    50% {
        transform: scaleX(1);
        transform-origin: left;
    }

    51% {
        transform-origin: right;
    }

    100% {
        transform: scaleX(0);
        transform-origin: right;
    }
}

.dashboard__content {
    transition: opacity 0.3s ease;
    display: flex;
    flex-direction: column;
    gap: 24px;

    &.is-loading {
        opacity: 0.4;
        pointer-events: none;
    }
}

.fade-enter-active,
.fade-leave-active {
    transition: opacity 0.4s ease, transform 0.4s ease;
}

.fade-enter-from,
.fade-leave-to {
    opacity: 0;
    transform: translateY(10px);
}
</style>