<template>
    <div class="kpi">
        <div class="kpi__label">{{ label }}</div>
        <div class="kpi__value" :class="valueClass">
            <NumberFlow v-if="numericValue !== null" :value="numericValue" :format="formatOptions" />
            <span v-else>{{ value }}</span>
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

const valueType = computed(() => {
    if (props.value.includes('₽')) return 'currency'
    if (props.value.includes('%')) return 'percent'
    return 'text'
})

const numericValue = computed(() => {
    if (valueType.value === 'text' || props.value === '—') return null

    const clean = props.value.replace(/[^\d.-]/g, '')
    const num = parseFloat(clean)

    if (isNaN(num)) return null

    return valueType.value === 'percent' ? num / 100 : num
})

const formatOptions = computed(() => {
    if (valueType.value === 'currency') {
        return {
            style: 'currency' as const,
            currency: 'RUB',
            maximumFractionDigits: 0,
        }
    }
    if (valueType.value === 'percent') {
        return {
            style: 'percent' as const,
            maximumFractionDigits: 2,
            signDisplay: 'auto' as const,
        }
    }
    return {}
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