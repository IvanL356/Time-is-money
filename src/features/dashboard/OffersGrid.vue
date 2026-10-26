<template>
    <div class="offers-grid">
        <article v-for="offer in offers" :key="offer.id" class="offer"
            :class="{ 'offer--recommended': recommendedId === offer.id }">
            <div class="offer__head">
                <div class="offer__icon"><i :class="`fa-solid ${offer.icon}`" /></div>
                <div>
                    <h3 class="offer__name">{{ offer.name }}</h3>
                    <p class="offer__desc">{{ offer.desc }}</p>
                </div>
            </div>

            <div class="offer__badges">
                <span v-if="recommendedId === offer.id" class="badge badge--dark">Рекомендуем</span>
                <span v-if="offer.tags.includes(selectedStrategy)" class="badge badge--positive">Под стратегию</span>
            </div>

            <ul v-if="offer.reasons && offer.reasons.length" class="offer__reasons">
                <li v-for="reason in offer.reasons.slice(0, 3)" :key="reason">
                    <i class="fa-solid fa-check" /> {{ reason }}
                </li>
            </ul>

            <div class="offer__amount-wrap">
                <div class="offer__amount-label">Сумма до</div>
                <div class="offer__amount">
                    <NumberFlow :value="offer.amount" locales="ru-RU"
                        :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                </div>
            </div>

            <dl class="offer__rows">
                <div>
                    <dt>Ставка</dt>
                    <dd>
                        <NumberFlow :value="offer.rate / 100" locales="ru-RU"
                            :format="{ style: 'percent', maximumFractionDigits: 1 }" />
                    </dd>
                </div>
                <div>
                    <dt>Срок</dt>
                    <dd>
                        <NumberFlow :value="offer.term" locales="ru-RU" suffix=" месяцев" />
                    </dd>
                </div>
                <div>
                    <dt>Нагрузка</dt>
                    <dd :style="{ color: loadColor(offer.pay) }">{{ loadLabel(offer.pay) }}</dd>
                </div>
            </dl>

            <div class="offer__meter">
                <i :style="{ width: `${Math.min(100, loadPercent(offer.pay))}%`, background: loadColor(offer.pay) }" />
            </div>

            <div class="offer__actions">
                <button type="button" class="btn btn--sm btn--primary" @click="$emit('apply', offer)">Оформить</button>
                <button type="button" class="btn btn--sm" @click="$emit('calc', offer)">В калькулятор</button>
            </div>
        </article>
    </div>
</template>

<script setup lang="ts">
import NumberFlow from '@number-flow/vue'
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
    if (p > 500) return '> 500%'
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

.offers-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;

    @include media-md {
        grid-template-columns: 1fr;
    }
}

.offer {
    display: flex;
    flex-direction: column;
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 20px;
    background: var(--color-bg-surface);
    transition: border-color 0.2s ease;

    &--recommended {
        border-color: var(--color-accent);
        box-shadow: 0 4px 20px rgba(239, 49, 36, 0.08);
    }
}

.offer__head {
    display: flex;
    gap: 12px;
    margin-bottom: 16px;
}

.offer__icon {
    width: 40px;
    height: 40px;
    border-radius: 10px;
    background: var(--color-accent-soft);
    color: var(--color-accent);
    display: grid;
    place-items: center;
    font-size: 18px;
    flex-shrink: 0;
}

.offer__name {
    font-size: 16px;
    margin: 0 0 4px 0;
}

.offer__desc {
    font-size: 12px;
    color: var(--color-ink-soft);
    margin: 0;
}

.offer__badges {
    display: flex;
    gap: 8px;
    margin-bottom: 20px;
}

.badge {
    font-size: 10px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 4px;

    &--dark {
        background: var(--color-ink);
        color: var(--color-bg-surface);
    }

    &--positive {
        background: var(--color-positive-soft);
        color: var(--color-positive);
    }
}

.offer__amount-label {
    font-size: 12px;
    color: var(--color-ink-soft);
    margin-bottom: 4px;
}

.offer__amount {
    font-size: 28px;
    font-weight: 700;
    margin-bottom: 20px;
    font-variant-numeric: tabular-nums;
}

.offer__rows {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 0 0 12px 0;
    font-size: 13px;

    div {
        display: flex;
        justify-content: space-between;
    }

    dt {
        color: var(--color-ink-soft);
    }

    dd {
        margin: 0;
        font-weight: 600;
    }
}

.offer__meter {
    height: 4px;
    background: var(--color-line);
    border-radius: 4px;
    overflow: hidden;
    margin-bottom: 20px;

    i {
        display: block;
        height: 100%;
        border-radius: 4px;
    }
}

.offer__reasons {
    list-style: none;
    padding: 0;
    margin: auto 0 16px 0;
    font-size: 11px;
    color: var(--color-positive);

    li {
        display: flex;
        align-items: flex-start;
        gap: 6px;
        margin-bottom: 4px;
        line-height: 1.3;
    }

    i {
        font-size: 9px;
        margin-top: 3px;
    }
}

.offer__actions {
    display: flex;
    gap: 8px;

    .btn {
        flex: 1;
    }
}
</style>