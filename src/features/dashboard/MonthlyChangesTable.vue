<template>
    <table class="mom-table">
        <thead>
            <tr>
                <th>
                    Месяц
                </th>
                <th>
                    Выручка
                </th>
                <th>
                    Прибыль
                </th>
                <th>
                    ПМкМ
                </th>
            </tr>
        </thead>
        <tbody>
            <tr v-for="(change, i) in analysis.monthlyChanges" :key="i">
                <td>
                    {{ HISTORY_MONTHS[i] }}
                </td>
                <td>
                    {{ formatCompact(analysis.revenue[i]) }}
                </td>
                <td :class="{ 'mom-table__neg': analysis.profit[i] < 0 }">
                    {{ formatCompact(analysis.profit[i]) }}
                </td>
                <td>
                    <span class="pill" :class="statusClass(change)">
                        <i class="fa-solid" :class="statusIcon(change)" aria-hidden="true" />
                        {{ formatPercent(change) }}
                    </span>
                </td>
            </tr>
            <tr class="mom-table__total">
                <td>
                    Среднее
                </td>
                <td>
                    {{ formatCompact(analysis.averageRevenue) }}
                </td>
                <td>
                    {{ formatCompact(analysis.averageProfit) }}
                </td>
                <td>
                    <span class="pill" :class="analysis.averageMonthlyChange >= 0 ? 'pill--positive' : 'pill--negative'">
                        {{ formatPercent(analysis.averageMonthlyChange) }}
                    </span>
                </td>
            </tr>
        </tbody>
    </table>
</template>

<script setup lang="ts">
import { HISTORY_MONTHS } from '@/data/profiles'
import { formatCompact, formatPercent } from '@/lib/format'
import type { ProfileAnalysis } from '@/types/company'

defineProps<{ analysis: ProfileAnalysis }>()

function statusClass(change: number): string {
    if (change > 0.05) return 'pill--positive'
    if (change < -0.05) return 'pill--negative'
    return 'pill--neutral'
}

function statusIcon(change: number): string {
    if (change > 0.05) return 'fa-arrow-up'
    if (change < -0.05) return 'fa-arrow-down'
    return 'fa-minus'
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.mom-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
    font-variant-numeric: tabular-nums;

    th {
        text-align: left;
        font-size: 11px;
        font-weight: 400;
        color: var(--color-ink-soft);
        padding: 0 0 12px;
        border-bottom: 1px solid var(--color-line);
    }

    td {
        padding: 11px 0;
        border-bottom: 1px solid var(--color-line);
    }

    th:not(:first-child),
    td:not(:first-child) {
        text-align: right;
    }

    tbody tr:last-child td {
        border-bottom: 0;
    }

    &__neg {
        color: var(--color-negative);
    }

    &__total td {
        font-weight: 700;
        padding-top: 14px;
        font-size: 11px;
    }
}

.pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    font-weight: 500;

    &--positive {
        color: var(--color-positive);
    }

    &--negative {
        color: var(--color-negative);
    }

    &--neutral {
        color: var(--color-ink-soft);
    }

    i {
        font-size: 8px;
    }
}
</style>