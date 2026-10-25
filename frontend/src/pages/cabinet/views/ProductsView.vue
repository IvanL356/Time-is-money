<template>
    <section class="products-view">
        <header class="products-view__head">
            <h1 class="products-view__title">Кредитные продукты</h1>
            <p class="products-view__lead">
                Предложения подобраны по финансовым показателям «{{ profile.name }}». Нагрузка каждого
                платежа рассчитывается относительно средней месячной прибыли.
            </p>
        </header>

        <StrategiesSection :analysis="analysis" :selected="effectiveStrategy" class="products-view__strategies"
            @select="store.setStrategy" />

        <div class="products-view__layout">
            <div class="products-view__main">
                <div class="card">
                    <h2 class="card__title">Предодобренные кредиты</h2>
                    <p class="card__sub">
                        Условия рассчитаны по вашей финансовой отчётности. Оформление — через ассистента.
                    </p>
                    <OffersGrid :offers="offers" :analysis="analysis" :selected-strategy="effectiveStrategy"
                        :recommended-id="recommendedProductId" @calc="onOfferCalc" @apply="onOfferApply" />
                </div>

                <div ref="calcRef" class="card">
                    <h2 class="card__title">Кредитный калькулятор</h2>
                    <p class="card__sub">Подберите параметры и обсудите их с ассистентом</p>
                    <LoanCalculator ref="calculatorComponent" :avg-profit="analysis.averageProfit"
                        :default-amount="defaultCalculator.amount" :default-term="defaultCalculator.term"
                        :default-rate="defaultCalculator.rate" @apply="onCalcApply" />
                </div>
            </div>

            <ChatWindow ref="chatRef" class="products-view__chat" title="ИИ-помощник"
                placeholder="На что нужны средства?"
                context-text="Данные компании из кабинета не отправляются автоматически." :chips="quickQuestions"
                :company-id="profile.id" :greeting="greeting" />
        </div>
    </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useCabinetStore } from '@/stores/cabinet'
import { useChatStore } from '@/stores/chat'
import { RECOMMENDED_PRODUCTS } from '@/data/products'
import { formatRub, pluralizeMonths } from '@/lib/format'
import type { CreditOffer } from '@/types/company'
import StrategiesSection from '@/features/dashboard/StrategiesSection.vue'
import OffersGrid from '@/features/dashboard/OffersGrid.vue'
import LoanCalculator from '@/features/calculator/LoanCalculator.vue'
import ChatWindow from '@/features/chat/ChatWindow.vue'
import { usePageMeta } from '@/seo/usePageMeta'
import { useJsonLd } from '@/seo/useJsonLd'
import { breadcrumbSchema, loanProductSchema } from '@/seo/schemas'

usePageMeta({
    title: 'Кредитные продукты и калькулятор',
    description:
        'Предодобренные кредитные предложения для малого бизнеса: оборотный кредит, овердрафт, льготный МСП. Калькулятор аннуитетного и дифференцированного платежа.',
    path: '/cabinet/products',
})

useJsonLd(
    breadcrumbSchema([
        { name: 'Главная', path: '/' },
        { name: 'Деловой кабинет', path: '/cabinet/dashboard' },
        { name: 'Кредитные продукты', path: '/cabinet/products' },
    ]),
    'breadcrumbs',
)

useJsonLd(
    loanProductSchema({
        name: 'Кредитные продукты для малого бизнеса',
        description:
            'Оборотный, инвестиционный, льготный, экспресс-кредиты и овердрафт с предварительным решением.',
        minRate: 13.5,
        maxTermMonths: 48,
        maxAmount: 8_000_000,
    }),
    'loan',
)

const store = useCabinetStore()
const chat = useChatStore()
const { profile, analysis, offers, effectiveStrategy } = storeToRefs(store)

const chatRef = ref<InstanceType<typeof ChatWindow> | null>(null)
const calcRef = ref<HTMLElement | null>(null)
const calculatorComponent = ref<InstanceType<typeof LoanCalculator> | null>(null)

const greeting =
    'Помогу разобраться с кредитом. Расскажите, на что нужны средства — подскажу подходящий продукт.'

const quickQuestions = [
    'Нужны деньги на закупку товара',
    'Хочу купить оборудование',
    'Нужно закрыть кассовый разрыв',
    'Хочу рефинансировать кредит',
]

const recommendedProductId = computed(
    () => RECOMMENDED_PRODUCTS[effectiveStrategy.value],
)

const defaultCalculator = computed(() => {
    const recommended = offers.value.find((o) => o.id === recommendedProductId.value)
    return {
        amount: recommended?.amount ?? 1_500_000,
        term: recommended?.term ?? 24,
        rate: recommended?.rate ?? 18.5,
    }
})

function onOfferCalc(offer: CreditOffer): void {
    calculatorComponent.value?.applyPreset({
        amount: offer.amount,
        term: offer.term,
        rate: offer.rate,
    })
    calcRef.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function onOfferApply(offer: CreditOffer): void {
    const text = `Хочу оформить «${offer.name}» на ${formatRub(offer.amount)} на ${pluralizeMonths(offer.term)} под ${offer.rate.toFixed(1).replace('.', ',')}%`
    void chatRef.value?.sendMessage(text)
    void chat.send(text)
}

function onCalcApply(payload: { amount: number; term: number; rate: number; payment: number }): void {
    const text = `Рассчитал кредит: ${formatRub(payload.amount)} на ${pluralizeMonths(payload.term)} под ${payload.rate.toFixed(1).replace('.', ',')}%, платёж ${formatRub(payload.payment)}. Что скажешь?`
    void chatRef.value?.sendMessage(text)
    void chat.send(text)
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.products-view {
    display: flex;
    flex-direction: column;
    gap: 24px;
}

.products-view__head {
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.products-view__title {
    font-size: 32px;

    @include media-sm {
        font-size: 26px;
    }
}

.products-view__lead {
    font-size: 14px;
    color: $color-ink-soft;
    max-width: 720px;
}

.products-view__layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 380px;
    gap: 24px;
    align-items: start;

    @include media-lg {
        grid-template-columns: 1fr;

        .products-view__chat {
            position: relative;
            top: 0;
            order: 2;
        }
    }
}

.products-view__main {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.products-view__chat {
    position: sticky;
    top: 88px;

    @include media-lg {
        position: relative;
        top: 0;
    }
}

.card {
    background: $color-bg-surface;
    border: 1px solid $color-line;
    border-radius: $radius-lg;
    padding: 24px;

    @include media-sm {
        padding: 20px;
    }
}

.card__title {
    font-size: 18px;
    margin-bottom: 6px;
}

.card__sub {
    font-size: 12px;
    color: $color-ink-soft;
    line-height: 1.5;
    margin-bottom: 20px;
}

.products-view__strategies {
    margin-top: 0;
}
</style>