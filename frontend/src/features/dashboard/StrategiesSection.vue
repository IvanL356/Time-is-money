<template>
    <section class="strategies">
        <div class="strategies__grid">
            <button v-for="(strategy, id) in STRATEGIES" :key="id" type="button" class="strategy" :class="{ 'strategy--active': selected === id }" @click="onSelect(id)">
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
    background: $color-bg-surface;
    border: 1px solid $color-line;
    border-radius: $radius-md;
    padding: 18px;
    transition:
        border-color $transition-base,
        background $transition-base;

    &:hover {
        border-color: #bfc1c5;
        background: #fafafb;
    }

    &--active {
        border-color: $color-accent;
        background: #fff;

        &:hover {
            border-color: $color-accent;
            background: #fff;
        }
    }
}

.strategy__title {
    font-size: 15px;
    padding-right: 55px;
}

.strategy__desc {
    margin-top: 8px;
    font-size: 12px;
    line-height: 1.55;
    color: $color-ink-soft;
}

.strategy__rec {
    position: absolute;
    top: 19px;
    right: 14px;
    font-size: 10px;
    color: $color-ink-soft;
}
</style>