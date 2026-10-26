<template>
    <section class="strategies">
        <div class="strategies__head">
            <h2 class="strategies__title">Стратегии развития</h2>
            <button type="button" class="btn btn--sm strategies__undecided" @click="$emit('undecided')">
                <i class="fa-solid fa-circle-question" /> Не определился со стратегией
            </button>
        </div>

        <div class="strategies__grid">
            <button v-for="(strategy, id) in STRATEGIES" :key="id" type="button" class="strategy"
                :class="{ 'strategy--active': selected === id }" @click="onSelect(id)">
                <span v-if="analysis.recommendedStrategy === id" class="strategy__rec">По ПМкМ</span>
                <div class="strategy__icon">
                    <i :class="`fa-solid ${strategy.icon}`"></i>
                </div>
                <h3 class="strategy__title">{{ strategy.title }}</h3>
                <p class="strategy__desc">{{ strategy.desc }}</p>

                <div class="strategy__product-badge">
                    <i class="fa-solid fa-link" />
                    {{ getProductName(id) }}
                </div>
            </button>
        </div>
    </section>
</template>

<script setup lang="ts">
import { STRATEGIES } from '@/data/profiles'
import { PRODUCTS, STRATEGY_TO_PRODUCT } from '@/data/products'
import type { ProfileAnalysis, StrategyId } from '@/types/company'

interface Props {
    analysis: ProfileAnalysis
    selected: StrategyId
}

defineProps<Props>()

const emit = defineEmits<{
    select: [id: StrategyId]
    undecided: []
}>()

function onSelect(id: StrategyId): void {
    emit('select', id)
}

function getProductName(strategyId: StrategyId): string {
    return PRODUCTS.find(p => p.tags.includes(strategyId))?.name || ''
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.strategies__head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 16px;
    gap: 8px;
    @include media-sm {
        flex-direction: column;
        align-items: start;
    }
}

.strategies__title {
    font-size: 20px;
    margin: 0;
}

.strategies__undecided {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    color: var(--color-ink);
    border-radius: 999px;

    &:hover {
        background: var(--color-bg-muted);
    }
}

.strategies__grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;

    @include media-md {
        grid-template-columns: 1fr;
    }
}

.strategy {
    position: relative;
    text-align: left;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-md);
    padding: 20px;
    color: var(--color-ink);
    transition: all 0.18s ease;
    display: flex;
    flex-direction: column;

    &:hover {
        border-color: var(--color-ink-soft);
    }

    &--active {
        border-color: var(--color-accent);
        box-shadow: 0 0 0 1px var(--color-accent);
    }
}

.strategy__icon {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    background: var(--color-accent-soft);
    color: var(--color-accent);
    display: grid;
    place-items: center;
    margin-bottom: 12px;
    font-size: 16px;
}

.strategy__title {
    font-size: 16px;
    margin-bottom: 8px;
    padding-right: 50px;
}

.strategy__desc {
    font-size: 12px;
    color: var(--color-ink-soft);
    line-height: 1.5;
    margin-bottom: 16px;
    min-height: 54px;
    @include media-md {
        min-height: 0px;
    }
}

.strategy__rec {
    position: absolute;
    top: 20px;
    right: 16px;
    font-size: 10px;
    color: var(--color-accent);
    font-weight: 600;
}

.strategy__product-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    background: var(--color-bg-muted);
    border-radius: 999px;
    font-size: 10px;
    font-weight: 500;
    color: var(--color-ink-soft);
    margin-top: auto;
    width: fit-content;
}
</style>