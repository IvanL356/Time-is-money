<template>
    <section class="dashboard">
        <header class="dashboard__head">
            <div class="dashboard__eyebrow">{{ profile.owner }}</div>
            <h1 class="dashboard__title">Финансовая сводка</h1>
            <p class="dashboard__sub">
                {{ profile.name }} · ИНН {{ profile.inn }} · рейтинг {{ profile.rating }} · {{ sphereLabel }}
            </p>
        </header>

        <div class="kpis">
            <KpiCard label="Выручка за 6 мес" :value="formatRub(analysis.totalRevenue)" />
            <KpiCard label="Чистая прибыль" :value="formatRub(analysis.totalProfit)"
                :tone="analysis.totalProfit < 0 ? 'negative' : 'default'" />
            <KpiCard label="Средняя маржа" :value="`${analysis.margin.toFixed(1)}%`" />
            <KpiCard label="Средний ПМкМ" :value="formatPercent(analysis.averageMonthlyChange)"
                :tone="analysis.averageMonthlyChange >= 0 ? 'positive' : 'negative'"
                :note="`${analysis.decliningMonths} из 6 месяцев с падением`" />
        </div>

        <div class="grid2">
            <div class="card">
                <h2 class="card__title">Выручка и прибыль, ₽</h2>
                <p class="card__sub">Соотношение по месяцам</p>
                <RevenueChart :revenue="analysis.revenue" :profit="analysis.profit" />
            </div>

            <div class="card">
                <h2 class="card__title">Прибыль месяц к месяцу</h2>
                <p class="card__sub">ПМкМ — изменение чистой прибыли</p>
                <MonthlyChangesTable :analysis="analysis" />
            </div>
        </div>

        <div class="card card--wide">
            <div class="card__head">
                <div>
                    <h2 class="card__title">Регрессионный прогноз прибыли</h2>
                    <p class="card__sub">
                        Линейная регрессия по фактическим данным и прогноз на 6 месяцев при сохранении текущей
                        динамики
                    </p>
                </div>
            </div>
            <ForecastChart :analysis="analysis" />
            <div class="forecast-stats">
                <div>
                    <div class="forecast-stats__label">Уравнение тренда</div>
                    <div class="forecast-stats__value">
                        y = {{ formatCompact(analysis.intercept) }} + {{ formatCompact(analysis.slope) }}·x
                    </div>
                </div>
                <div>
                    <div class="forecast-stats__label">Точность модели (R²)</div>
                    <div class="forecast-stats__value">
                        {{ analysis.rSquared.toFixed(2).replace('.', ',') }}
                    </div>
                </div>
                <div>
                    <div class="forecast-stats__label">Прогноз на сентябрь</div>
                    <div class="forecast-stats__value"
                        :class="{ 'forecast-stats__value--negative': analysis.forecast[5].y < 0 }">
                        {{ formatRub(analysis.forecast[5].y) }}
                    </div>
                </div>
            </div>
        </div>
    </section>
</template>

<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { useCabinetStore } from '@/stores/cabinet'
import { formatRub, formatPercent, formatCompact } from '@/lib/format'
import KpiCard from '@/features/dashboard/KpiCard.vue'
import RevenueChart from '@/features/dashboard/RevenueChart.vue'
import ForecastChart from '@/features/dashboard/ForecastChart.vue'
import MonthlyChangesTable from '@/features/dashboard/MonthlyChangesTable.vue'
import { usePageMeta } from '@/seo/usePageMeta'
import { useJsonLd } from '@/seo/useJsonLd'
import { organizationSchema, websiteSchema, breadcrumbSchema } from '@/seo/schemas'

const store = useCabinetStore()
const { profile, analysis, sphereLabel } = storeToRefs(store)

usePageMeta({
    title: 'Финансовая сводка',
    description:
        'Аналитика выручки и прибыли по 6 месяцам, регрессионный прогноз и ПМкМ для вашего бизнеса.',
    path: '/cabinet/dashboard',
})

useJsonLd(organizationSchema(), 'org')
useJsonLd(websiteSchema(), 'website')
useJsonLd(
    breadcrumbSchema([
        { name: 'Главная', path: '/' },
        { name: 'Сводка', path: '/cabinet/dashboard' },
    ]),
    'breadcrumbs',
)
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

.card__head {
    margin-bottom: 20px;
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
</style>