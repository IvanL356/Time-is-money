<template>
    <div class="tornado-card">
        <div class="tornado-card__head">
            <h2 class="tornado-card__title">Эффект от кредита</h2>
            <p class="tornado-card__sub">Как изменится финансовое положение бизнеса</p>
        </div>

        <div class="tornado-grid">
            <div class="tornado-metric">
                <span>Прибыль сейчас</span>
                <b>{{ formatRub(avgProfit) }}</b>
            </div>
            <div class="tornado-metric">
                <span>Новый платёж</span>
                <b>{{ formatRub(monthlyPayment) }}</b>
            </div>
            <div class="tornado-metric tornado-metric--accent">
                <span>Прирост прибыли</span>
                <b class="text-pos">+{{ formatRub(effect) }}</b>
            </div>
            <div class="tornado-metric">
                <span>Остаток после платежа</span>
                <b :class="freeCash < 0 ? 'text-neg' : ''">{{ formatRub(freeCash) }}</b>
            </div>
        </div>

        <div class="tornado-table">
            <div class="tornado-row tornado-row--head">
                <span>Показатель</span>
                <span>Было</span>
                <span>Стало</span>
            </div>

            <div v-for="row in rows" :key="row.name" class="tornado-row">
                <div class="tornado-row__name">
                    {{ row.name }}
                    <small>{{ row.desc }}</small>
                </div>
                <div class="tornado-row__before">{{ row.before }}</div>
                <div class="tornado-row__after">
                    <span class="tornado-row__val">{{ row.after }}</span>
                    <div class="tornado-bar-wrap">
                        <div class="tornado-bar" :style="{ width: row.barWidth + '%', background: row.color }" />
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { formatRub } from '@/lib/format'

interface Props { amount: number; term: number; monthlyPayment: number; avgProfit: number; avgRevenue: number; }
const props = defineProps<Props>()

const deltaP = computed(() => props.amount * 0.035)
const effect = computed(() => deltaP.value)
const freeCash = computed(() => props.avgProfit + deltaP.value - props.monthlyPayment)

const rows = computed(() => {
    const revenueNew = props.avgRevenue + deltaP.value
    const dscrAfter = (props.avgProfit + deltaP.value) / props.monthlyPayment
    const cashPerDay = (props.monthlyPayment - props.amount / props.term) / 30

    return [
        {
            name: 'Выручка',
            desc: 'С учётом прироста прибыли',
            before: formatRub(props.avgRevenue),
            after: formatRub(revenueNew),
            color: 'var(--color-positive-soft)',
            barWidth: 100
        },
        {
            name: 'Свободные средства',
            desc: 'Прибыль - платёж + эффект',
            before: formatRub(props.avgProfit),
            after: formatRub(freeCash.value),
            color: freeCash.value < 0 ? 'var(--color-negative-soft)' : 'var(--color-positive-soft)',
            barWidth: Math.max(10, Math.min(100, (freeCash.value / Math.abs(props.avgProfit || 1)) * 100))
        },
        {
            name: 'Запас прочности',
            desc: 'DSCR (норма > 1.3)',
            before: '—',
            after: dscrAfter.toFixed(2),
            color: dscrAfter >= 1.3 ? 'var(--color-positive-soft)' : dscrAfter >= 1 ? 'var(--color-warn-soft)' : 'var(--color-negative-soft)',
            barWidth: Math.max(10, Math.min(100, (dscrAfter / 2) * 100))
        },
        {
            name: 'Стоимость денег',
            desc: 'Переплата в день',
            before: '0 ₽',
            after: formatRub(cashPerDay),
            color: 'var(--color-bg-muted)',
            barWidth: 40
        },
    ]
})
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.tornado-card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
}

.tornado-card__head {
    margin-bottom: 20px;
}

.tornado-card__title {
    font-size: 18px;
    margin-bottom: 4px;
}

.tornado-card__sub {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.tornado-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
    margin-bottom: 32px;

    @include media-md {
        grid-template-columns: 1fr 1fr;
    }
}

.tornado-metric {
    padding: 16px;
    background: var(--color-bg-muted);
    border-radius: var(--radius-md);
    display: flex;
    flex-direction: column;
    gap: 6px;

    span {
        font-size: 11px;
        color: var(--color-ink-soft);
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }

    b {
        font-size: 18px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }

    &--accent {
        background: var(--color-positive-soft);

        span {
            color: var(--color-positive);
        }

        b {
            color: var(--color-positive);
        }
    }
}

.text-pos {
    color: var(--color-positive);
}

.text-neg {
    color: var(--color-negative);
}

.tornado-table {
    display: flex;
    flex-direction: column;
}

.tornado-row {
    display: grid;
    grid-template-columns: 200px 1fr 1.5fr;
    gap: 16px;
    padding: 16px 0;
    border-bottom: 1px solid var(--color-line);
    align-items: center;
    font-size: 13px;
    transition: background 0.2s ease;

    &:hover {
        background: var(--color-bg-muted);
        border-radius: var(--radius-sm);
    }

    @include media-md {
        grid-template-columns: 1fr;
        gap: 8px;
        padding: 16px;
        border: 1px solid var(--color-line);
        border-radius: var(--radius-md);
        margin-bottom: 12px;

        &--head {
            display: none;
        }
    }

    &--head {
        font-size: 11px;
        color: var(--color-ink-soft);
        font-weight: 600;
        text-transform: uppercase;
        border-bottom: 1px solid var(--color-ink);
        padding: 8px 0;

        &:hover {
            background: transparent;
        }
    }
}

.tornado-row__name {
    font-weight: 600;
    display: flex;
    flex-direction: column;

    small {
        font-size: 11px;
        color: var(--color-ink-soft);
        font-weight: 400;
        margin-top: 2px;
    }
}

.tornado-row__before {
    color: var(--color-ink-soft);
    font-weight: 500;
}

.tornado-row__after {
    display: flex;
    align-items: center;
    gap: 16px;
    font-weight: 700;
}

.tornado-row__val {
    min-width: 80px;
}

.tornado-bar-wrap {
    flex: 1;
    height: 24px;
    background: var(--color-bg-muted);
    border-radius: 6px;
    overflow: hidden;
}

.tornado-bar {
    height: 100%;
    border-radius: 6px;
    transition: width 0.6s cubic-bezier(0.4, 0, 0.2, 1), background 0.3s ease;
}

@include media-md {
    .tornado-row__name {
        font-size: 14px;
        border-bottom: 1px dashed var(--color-line);
        padding-bottom: 8px;
        margin-bottom: 4px;
    }

    .tornado-row__before {
        display: flex;
        justify-content: space-between;
        font-size: 12px;

        &::before {
            content: 'Было:';
            color: var(--color-ink-soft);
            font-weight: 400;
        }
    }

    .tornado-row__after {
        display: flex;
        justify-content: space-between;
        align-items: center;

        &::before {
            content: 'Стало:';
            color: var(--color-ink-soft);
            font-weight: 400;
            font-size: 12px;
            margin-right: auto;
        }
    }

    .tornado-bar-wrap {
        display: none;
    }
}
</style>