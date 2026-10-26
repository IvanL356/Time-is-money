<template>
    <div class="kpi">
        <div class="kpi__label">{{ label }}</div>
        <div class="kpi__value" :class="valueClass">
            <NumberFlow :value="numericValue" :format="formatOptions" :suffix="suffix" :trend="1" />
        </div>
        <div v-if="note" class="kpi__note">{{ note }}</div>
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import NumberFlow from '@number-flow/vue'

interface Props {
    label: string
    value: string
    note?: string
    tone?: 'default' | 'positive' | 'negative' | 'warn'
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'default',
})

const valueClass = computed(() => `kpi__value--${props.tone}`)

const numericValue = computed(() => {
    const clean = props.value.replace(/[^\d.-]/g, '')
    const num = parseFloat(clean)
    return isNaN(num) ? 0 : num
})

const formatOptions = computed(() => {
    if (props.value.includes('₽')) {
        return {
            style: 'currency' as const,
            currency: 'RUB',
            maximumFractionDigits: 0,
        }
    }
    if (props.value.includes('%')) {
        return {
            style: 'percent' as const,
            maximumFractionDigits: 1,
        }
    }
    return {
        useGrouping: true,
        maximumFractionDigits: 1,
    }
})

const suffix = computed(() => {
    return ''
})
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.kpi {
    display: flex;
    flex-direction: column;
    padding: 0 24px;

    @include media-md {
        padding: 0 18px;
    }

    @include media-sm {
        padding: 20px 16px;
    }
}

.kpi__label {
    font-size: 12px;
    color: var(--color-ink-soft);
    min-height: 18px;
}

.kpi__value {
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.7px;
    line-height: 1.2;
    margin-top: 12px;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;

    &--positive {
        color: var(--color-positive);
    }

    &--negative {
        color: var(--color-negative);
    }

    &--warn {
        color: var(--color-warn);
    }

    @include media-sm {
        font-size: 22px;
    }
}

.kpi__note {
    font-size: 11px;
    color: var(--color-ink-soft);
    margin-top: 8px;
}
</style>