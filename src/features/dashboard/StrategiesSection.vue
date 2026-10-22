<template>
    <section class="strategies">
        <div class="strategies__grid">
            <button v-for="(strategy, id) in STRATEGIES" :key="id" type="button" class="strategy"
                :class="{ 'strategy--active': selected === id }" @click="onSelect(id)">
                <span v-if="analysis.recommendedStrategy === id" class="strategy__rec">
                    По ПМкМ
                </span>
                <h3 class="strategy__title">
                    {{ strategy.title }}
                </h3>
                <p class="strategy__desc">
                    {{ strategy.desc }}
                </p>
            </button>
        </div>
    </section>
</template>

<script setup lang="ts">
import { STRATEGIES } from '@/data/profiles'
import type { ProfileAnalysis, StrategyId } from '@/types/company'

interface Props {
    analysis: ProfileAnalysis
    selected: StrategyId
}

defineProps<Props>()

const emit = defineEmits<{
    select: [id: StrategyId]
}>()

function onSelect(id: StrategyId): void {
    emit('select', id)
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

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
    padding: 18px;
    color: var(--color-ink);
    transition:
        border-color 0.18s ease,
        background-color 0.18s ease,
        transform 0.18s ease;

    &:hover {
        border-color: var(--color-ink-soft);
        background: var(--color-bg-muted);
    }

    &--active {
        border-color: var(--color-accent);
        background: var(--color-bg-surface);
        box-shadow: 0 0 0 1px var(--color-accent);

        &:hover {
            border-color: var(--color-accent);
            background: var(--color-bg-surface);
        }
    }
}

.strategy__title {
    font-size: 15px;
    padding-right: 55px;
    color: var(--color-ink);
}

.strategy__desc {
    margin-top: 8px;
    font-size: 12px;
    line-height: 1.55;
    color: var(--color-ink-soft);
}

.strategy__rec {
    position: absolute;
    top: 19px;
    right: 14px;
    font-size: 10px;
    color: var(--color-ink-soft);
}

@media (prefers-reduced-motion: reduce) {
    .strategy {
        transition: none;
    }
}
</style>