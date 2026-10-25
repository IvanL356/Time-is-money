<template>
    <div class="offers">
        <article v-for="offer in offers" :key="offer.id" class="offer"
            :class="{ 'offer--fit': offer.tags.includes(selectedStrategy) }">
            <div class="offer__head">
                <div>
                    <h3 class="offer__name">
                        {{ offer.name }}
                    </h3>
                    <p class="offer__desc">
                        {{ offer.desc }}
                    </p>
                </div>
            </div>

            <div class="offer__badges">
                <span class="badge badge--positive">Предодобрено</span>
                <span v-if="offer.tags.includes(selectedStrategy)" class="badge badge--positive">
                    Под стратегию
                </span>
                <span v-if="recommendedId === offer.id" class="badge badge--dark">
                    Рекомендуем
                </span>
            </div>

            <div class="offer__amount-wrap">
                <div class="offer__amount-label">
                    {{ offer.id === 'overdraft' ? 'Лимит до' : 'Сумма до' }}
                </div>
                <div class="offer__amount">
                    {{ formatRub(offer.amount) }}
                </div>
            </div>

            <dl class="offer__rows">
                <div>
                    <dt>
                        Ставка
                    </dt>
                    <dd>
                        {{ offer.rate.toFixed(1).replace('.', ',') }}%
                    </dd>
                </div>
                <div>
                    <dt>
                        Срок
                    </dt>
                    <dd>
                        {{ pluralizeMonths(offer.term) }}
                    </dd>
                </div>
                <div>
                    <dt>
                        Платёж
                    </dt>
                    <dd>
                        {{ formatRub(offer.pay) }}
                    </dd>
                </div>
                <div>
                    <dt>
                        Нагрузка
                    </dt>
                    <dd :style="{ color: loadColor(offer.pay) }">
                        {{ loadLabel(offer.pay) }}
                    </dd>
                </div>
            </dl>

            <div class="offer__actions">
                <button type="button" class="btn btn--sm" @click="$emit('calc', offer)">
                    В калькулятор
                </button>
                <button type="button" class="btn btn--sm btn--primary" @click="$emit('apply', offer)">
                    Оформить
                </button>
            </div>
        </article>
    </div>
</template>

<script setup lang="ts">
import { formatRub, pluralizeMonths } from '@/lib/format'
import type { CreditOffer, ProfileAnalysis, StrategyId } from '@/types/company'

interface Props {
    offers: CreditOffer[]
    analysis: ProfileAnalysis
    selectedStrategy: StrategyId
    recommendedId: string
}

const props = defineProps<Props>()

defineEmits<{
    calc: [offer: CreditOffer]
    apply: [offer: CreditOffer]
}>()

function loadPercent(payment: number): number {
    if (props.analysis.averageProfit <= 0) return 999
    return (payment / props.analysis.averageProfit) * 100
}

function loadLabel(payment: number): string {
    const p = loadPercent(payment)
    if (p > 500) return '-'
    return `${Math.round(p)}%`
}

function loadColor(payment: number): string {
    const p = loadPercent(payment)
    if (p > 50) return 'var(--color-negative)'
    if (p > 30) return 'var(--color-warn)'
    return 'var(--color-positive)'
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.offers {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;

    @include media-sm {
        grid-template-columns: 1fr;
    }
}

.offer {
    display: flex;
    flex-direction: column;
    gap: 12px;
    border: 1px solid var(--color-line);
    border-radius: var(--radius-md);
    padding: 20px;
    background: var(--color-bg-surface);
    transition: background var(--transition-base);

    &--fit {
        background: var(--color-bg-muted);
    }
}

.offer__name {
    font-size: 15px;
}

.offer__desc {
    margin-top: 4px;
    font-size: 11px;
    color: var(--color-ink-soft);
}

.offer__badges {
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
}

.badge {
    font-size: 10px;
    font-weight: 500;

    &--positive {
        color: var(--color-positive);
    }

    &--dark {
        padding: 2px 8px;
        border-radius: 4px;
        background: var(--color-ink);
        color: var(--color-bg-surface); 
    }
}

.offer__amount-label {
    font-size: 11px;
    color: var(--color-ink-soft);
}

.offer__amount {
    font-size: 26px;
    font-weight: 700;
    letter-spacing: -0.5px;
    font-variant-numeric: tabular-nums;
}

.offer__rows {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px 12px;
    font-size: 12px;
    margin: 0;

    div {
        display: contents;
    }

    dt {
        color: var(--color-ink-soft);
    }

    dd {
        margin: 0;
        text-align: right;
        font-weight: 500;
    }
}

.offer__actions {
    display: flex;
    gap: 8px;
    margin-top: auto;

    .btn {
        flex: 1;
    }
}
</style>