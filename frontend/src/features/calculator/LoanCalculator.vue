<template>
    <div class="calc">
        <div class="calc__form">
            <div class="calc__field">
                <div class="calc__label-row">
                    <span>Сумма кредита</span>
                    <b>
                        <NumberFlow :value="amount" locales="ru-RU"
                            :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                    </b>
                </div>
                <input v-model.number="amount" type="range" min="100000" max="30000000" step="10000" />
                <div class="calc__limits"><span>100 тыс. ₽</span><span>30 млн ₽</span></div>
            </div>

            <div class="calc__field">
                <div class="calc__label-row">
                    <span>Срок кредитования</span>
                    <b>
                        <NumberFlow :value="term" locales="ru-RU" suffix=" мес." />
                    </b>
                </div>
                <input v-model.number="term" type="range" min="3" max="60" step="1" />
                <div class="calc__limits"><span>3 мес.</span><span>60 мес.</span></div>
            </div>

            <div class="calc__field">
                <div class="calc__label-row">
                    <span>Процентная ставка</span>
                    <b>
                        <NumberFlow :value="rate / 100" locales="ru-RU"
                            :format="{ style: 'percent', maximumFractionDigits: 1 }" />
                    </b>
                </div>
                <input v-model.number="rate" type="range" min="15" max="35" step="0.1" />
                <div class="calc__limits"><span>15%</span><span>35%</span></div>
            </div>

            <div class="calc__field">
                <div class="calc__label-row"><span>Тип платежа</span></div>
                <div class="calc__seg">
                    <button type="button" :class="{ 'calc__seg-btn--active': paymentType === 'ann' }"
                        class="calc__seg-btn" @click="paymentType = 'ann'">
                        Аннуитетный
                    </button>
                    <button type="button" :class="{ 'calc__seg-btn--active': paymentType === 'diff' }"
                        class="calc__seg-btn" @click="paymentType = 'diff'">
                        Дифференцированный
                    </button>
                </div>
            </div>
        </div>

        <div class="calc__result">
            <div class="calc__result-label">
                {{ paymentType === 'ann' ? 'Ежемесячный платёж' : 'Первый платёж (далее снижается)' }}
            </div>
            <div class="calc__result-amount">
                <NumberFlow :value="result.firstPayment" locales="ru-RU"
                    :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
            </div>

            <div class="calc__meter">
                <i :style="{ width: `${Math.min(100, paymentLoad)}%`, background: loadColor }" aria-hidden="true" />
            </div>
            <p v-if="avgProfit > 0" class="calc__load">{{ loadText }}</p>

            <dl class="calc__rows">
                <div>
                    <dt>Переплата</dt>
                    <dd>
                        <NumberFlow :value="result.overpayment" locales="ru-RU"
                            :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                    </dd>
                </div>
                <div>
                    <dt>Всего к возврату</dt>
                    <dd>
                        <NumberFlow :value="result.total" locales="ru-RU"
                            :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                    </dd>
                </div>
                <div v-if="avgProfit > 0">
                    <dt>Нагрузка на прибыль</dt>
                    <dd :style="{ color: loadColor }">
                        <template v-if="paymentLoad > 500">> 500%</template>
                        <template v-else>
                            <NumberFlow :value="Math.round(paymentLoad)" suffix="%" />
                        </template>
                    </dd>
                </div>
            </dl>

            <button type="button" class="btn btn--primary btn--block" @click="onApply">
                Перенести в ассистент
            </button>
        </div>
    </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import NumberFlow from '@number-flow/vue'
import { calculatePayment } from '@/lib/calculations'
import type { PaymentType } from '@/types/company'

interface Props {
    avgProfit?: number
    defaultAmount?: number
    defaultTerm?: number
    defaultRate?: number
}

const props = withDefaults(defineProps<Props>(), {
    avgProfit: 0,
    defaultAmount: 1_500_000,
    defaultTerm: 24,
    defaultRate: 18.5,
})

const emit = defineEmits<{
    apply: [payload: { amount: number; term: number; rate: number; type: PaymentType; payment: number; total: number; overpayment: number }]
    update: [payload: { amount: number; term: number; rate: number; monthlyPayment: number }]
}>()

const amount = ref(props.defaultAmount)
const term = ref(props.defaultTerm)
const rate = ref(props.defaultRate)
const paymentType = ref<PaymentType>('ann')

const result = computed(() => calculatePayment(amount.value, term.value, rate.value, paymentType.value))

const paymentLoad = computed(() => {
    if (props.avgProfit <= 0) return 0
    return (result.value.firstPayment / props.avgProfit) * 100
})

const loadColor = computed(() => {
    if (paymentLoad.value > 50) return 'var(--color-negative)'
    if (paymentLoad.value > 30) return 'var(--color-warn)'
    return 'var(--color-positive)'
})

const loadText = computed(() => {
    if (paymentLoad.value > 50) return 'Платёж забирает больше половины прибыли — высокий риск.'
    if (paymentLoad.value > 30) return 'Допустимая нагрузка, но без большого запаса.'
    return 'Комфортная нагрузка на прибыль.'
})

watch([amount, term, rate], () => {
    emit('update', {
        amount: amount.value,
        term: term.value,
        rate: rate.value,
        monthlyPayment: result.value.firstPayment
    })
}, { immediate: true })

function onApply(): void {
    emit('apply', {
        amount: amount.value,
        term: term.value,
        rate: rate.value,
        type: paymentType.value,
        payment: result.value.firstPayment,
        total: result.value.total,
        overpayment: result.value.overpayment,
    })
}

function applyPreset(preset: { amount: number; term: number; rate: number }): void {
    amount.value = preset.amount
    term.value = preset.term
    rate.value = preset.rate
}

defineExpose({ applyPreset })
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.calc {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 24px;

    @include media-md {
        grid-template-columns: 1fr;
    }
}

.calc__form {
    display: flex;
    flex-direction: column;
    gap: 18px;
}

.calc__field {
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.calc__label-row {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    font-size: 12px;
    color: var(--color-ink-soft);

    b {
        font-size: 14px;
        color: var(--color-ink);
        font-weight: 500;
    }
}

.calc__limits {
    display: flex;
    justify-content: space-between;
    font-size: 10.5px;
    color: var(--color-ink-soft);
}

.calc__seg {
    display: flex;
    background: var(--color-bg-muted);
    border-radius: var(--radius-sm);
    padding: 3px;
}

.calc__seg-btn {
    flex: 1;
    padding: 9px 6px;
    font-size: 11px;
    color: var(--color-ink-soft);
    border-radius: 6px;
    transition: background $transition-base, color $transition-base;

    &--active {
        background: var(--color-bg-surface);
        color: var(--color-ink);
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
    }
}

.calc__result {
    padding: 20px;
    background: var(--color-bg-muted);
    border-radius: var(--radius-md);
    display: flex;
    flex-direction: column;
}

.calc__result-label {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.calc__result-amount {
    font-size: 30px;
    font-weight: 700;
    letter-spacing: -0.5px;
    margin-top: 4px;
    font-variant-numeric: tabular-nums;
}

.calc__meter {
    height: 4px;
    background: var(--color-line);
    border-radius: 4px;
    overflow: hidden;
    margin: 14px 0 8px;

    i {
        display: block;
        height: 100%;
        transition: width 0.2s ease, background 0.2s ease;
    }
}

.calc__load {
    font-size: 11.5px;
    color: var(--color-ink-soft);
    margin-bottom: 12px;
}

.calc__rows {
    margin: 4px 0 16px;
    display: flex;
    flex-direction: column;

    div {
        display: flex;
        justify-content: space-between;
        gap: 12px;
        padding: 8px 0;
        border-bottom: 1px solid var(--color-line);
        font-size: 12px;

        &:last-child {
            border-bottom: 0;
        }
    }

    dt {
        color: var(--color-ink-soft);
    }

    dd {
        margin: 0;
        font-weight: 500;
        font-variant-numeric: tabular-nums;
    }
}

.calc__result .btn {
    margin-top: auto;
}
</style>