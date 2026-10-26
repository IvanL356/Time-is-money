<template>
    <section class="products-view">
        <header class="products-view__head">
            <div class="products-view__eyebrow">Подбор кредита</div>
            <h1 class="products-view__title">Кредитные продукты</h1>
            <p class="products-view__sub">
                Укажите параметры, и мы подберем продукты на основе вашей финансовой отчетности.
            </p>
        </header>

        <div class="products-view__layout">
            <div class="products-view__main" :class="{ 'is-switching': financesStore.loading }">

                <StrategiesSection v-if="analysisMock" :analysis="analysisMock" :selected="effectiveStrategy"
                    @select="cabinetStore.setStrategy" @undecided="onUndecided" />

                <div class="card">
                    <h2 class="card__title">Параметры подбора</h2>
                    <form @submit.prevent="onSubmit" class="form">
                        <div class="form__grid">
                            <label class="form__field">
                                <span>Сумма кредита (₽)</span>
                                <input v-model.number="form.amount" type="number" min="100000" step="100000" required />
                            </label>
                            <label class="form__field">
                                <span>Срок (мес.)</span>
                                <input v-model.number="form.term_months" type="number" min="3" max="60" required />
                            </label>
                            <label class="form__field">
                                <span>Цель кредита</span>
                                <select v-model="form.purpose">
                                    <option value="working_capital">Оборотные средства</option>
                                    <option value="equipment">Оборудование</option>
                                    <option value="real_estate">Недвижимость</option>
                                    <option value="expansion">Развитие бизнеса</option>
                                    <option value="refinancing">Рефинансирование</option>
                                </select>
                            </label>
                        </div>

                        <button type="submit" class="btn btn--primary btn--block" :disabled="recs.loading">
                            {{ recs.loading ? 'Подбираем...' : 'Подобрать кредит' }}
                        </button>
                        <p v-if="recs.error" class="form__error">{{ recs.error }}</p>
                    </form>
                </div>

                <div class="card" v-if="recs.result && analysisMock">
                    <h2 class="card__title">Предодобренные кредиты</h2>
                    <p class="card__sub">Условия рассчитаны по вашей финансовой отчётности</p>

                    <div class="offers-wrapper" :class="{ 'is-loading': recs.loading }">
                        <OffersGrid :offers="mappedOffers" :analysis="analysisMock"
                            :selected-strategy="effectiveStrategy" :recommended-id="recommendedProductId"
                            @calc="onOfferCalc" @apply="onOfferApply" />
                    </div>
                </div>
                <div v-else-if="!recs.loading && recs.result && recs.result.items.length === 0" class="card">
                    <p class="state-msg">К сожалению, по вашим параметрам ничего не найдено.</p>
                </div>

                <div ref="calcRef" class="card">
                    <h2 class="card__title">Кредитный калькулятор</h2>
                    <p class="card__sub">Подберите параметры и обсудите их с ассистентом</p>
                    <LoanCalculator ref="calculatorComponent" :avg-profit="analysisMock?.averageProfit || 0"
                        :default-amount="form.amount" :default-term="form.term_months"
                        :default-rate="mappedOffers[0]?.rate || 18.5" @apply="onCalcApply" @update="onCalcUpdate" />
                </div>

                <div v-if="analysisMock" class="charts-section">
                    <CreditProfileRadar :amount="calcState.amount" :term="calcState.term" :rate="calcState.rate"
                        :monthly-payment="calcState.monthlyPayment" :avg-profit="analysisMock.averageProfit"
                        :avg-revenue="analysisMock.averageRevenue" />
                    <CreditTornado :amount="calcState.amount" :term="calcState.term"
                        :monthly-payment="calcState.monthlyPayment" :avg-profit="analysisMock.averageProfit"
                        :avg-revenue="analysisMock.averageRevenue" />
                </div>
            </div>

            <ChatWindow ref="chatRef" class="products-view__chat" title="ИИ-помощник Виктор"
                placeholder="Спросите про кредит, стратегию, прогноз..."
                context-text="Данные компании из кабинета не отправляются автоматически."
                :chips="['Помоги выбрать стратегию', 'Объясни стратегию']" :company-id="companyStore.currentCompany?.id"
                :greeting="greeting" @change-conditions="onChatChangeConditions"
                @submit-application="onChatSubmitApplication" />
        </div>
    </section>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useCompanyStore } from '@/stores/company'
import { useCabinetStore } from '@/stores/cabinet'
import { useRecommendationsStore } from '@/stores/recommendations'
import { useFinancesStore } from '@/stores/finances'
import { STRATEGY_TO_PRODUCT } from '@/data/products'
import { useChatStore } from '@/stores/chat'
import { formatRub, pluralizeMonths } from '@/lib/format'
import { useRouter } from 'vue-router'
import { useApplicationStore } from '@/stores/application'
import { usePageMeta } from '@/seo/usePageMeta'
import type { CreditOffer, ProfileAnalysis } from '@/types/company'
import OffersGrid from '@/features/dashboard/OffersGrid.vue'
import LoanCalculator from '@/features/calculator/LoanCalculator.vue'
import ChatWindow from '@/features/chat/ChatWindow.vue'
import StrategiesSection from '@/features/dashboard/StrategiesSection.vue'
import CreditProfileRadar from '@/features/dashboard/CreditProfileRadar.vue'
import CreditTornado from '@/features/dashboard/CreditTornado.vue'

usePageMeta({
    title: 'Подбор кредита',
    description: 'Онлайн-подбор кредитных продуктов для малого и микробизнеса с расчетом платежей и шансов одобрения.',
    path: '/cabinet/products',
})

const companyStore = useCompanyStore()
const cabinetStore = useCabinetStore()
const { effectiveStrategy } = storeToRefs(cabinetStore)

const recs = useRecommendationsStore()
const financesStore = useFinancesStore()
const chat = useChatStore()
const router = useRouter()
const appStore = useApplicationStore()

const chatRef = ref<InstanceType<typeof ChatWindow> | null>(null)
const calcRef = ref<HTMLElement | null>(null)
const calculatorComponent = ref<InstanceType<typeof LoanCalculator> | null>(null)

const recommendedProductId = computed(() => STRATEGY_TO_PRODUCT[effectiveStrategy.value])

function onCalcUpdate(payload: any) {
    calcState.amount = payload.amount
    calcState.term = payload.term
    calcState.rate = payload.rate
    calcState.monthlyPayment = payload.monthlyPayment
}

const form = reactive({
    amount: 1500000,
    term_months: 24,
    purpose: 'working_capital',
    has_collateral: false,
})

const calcState = reactive({
    amount: form.amount,
    term: form.term_months,
    rate: 18.5,
    monthlyPayment: 0,
})

const greeting = 'Помогу разобраться с кредитом. Расскажите, на что нужны средства — подскажу подходящий продукт.'
const quickQuestions = ['Нужны деньги на закупку товара', 'Хочу купить оборудование', 'Нужно закрыть кассовый разрыв']

const analysisMock = computed<ProfileAnalysis | null>(() => {
    const f = financesStore.finances
    if (!f || !f.months.length) return null
    const revenue = f.months.map(m => m.revenue)
    const profit = f.months.map(m => m.profit)
    const totalRevenue = revenue.reduce((s, v) => s + v, 0)
    const totalProfit = profit.reduce((s, v) => s + v, 0)
    return {
        revenue, profit,
        averageRevenue: totalRevenue / revenue.length,
        averageProfit: totalProfit / profit.length,
    } as unknown as ProfileAnalysis
})

const mappedOffers = computed<CreditOffer[]>(() => {
    if (!recs.result) return []

    const reqAmount = recs.result.request.amount
    const reqTerm = recs.result.request.term_months

    return recs.result.items.map((item) => {
        let icon = 'fa-building'
        let tags: string[] = []

        if (item.product.slug === 'working' || item.product.slug === 'working-capital') {
            icon = 'fa-arrows-rotate'
            tags = ['plus']
        } else if (item.product.slug === 'express') {
            icon = 'fa-bolt'
            tags = ['balance']
        } else if (item.product.slug === 'lgot' || item.product.slug === 'invest') {
            icon = 'fa-chart-line'
            tags = ['growth']
        } else if (item.product.slug === 'leasing') {
            icon = 'fa-gears'
            tags = ['growth']
        }

        return {
            id: item.product.slug,
            name: item.product.name,
            icon,
            rate: item.estimated_rate,
            term: reqTerm,
            revenueMultiple: 0,
            paymentCapacityShare: 0,
            tags,
            desc: item.product.description,
            amount: reqAmount,
            pay: item.monthly_payment,
            reasons: item.reasons
        } as CreditOffer & { reasons: string[] }
    })
})

async function onSubmit() {
    if (!companyStore.currentCompany) return
    await recs.fetchRecommendations(
        companyStore.currentCompany.id,
        form.amount,
        form.term_months,
        form.purpose,
        form.has_collateral
    )
}

function onOfferCalc(offer: CreditOffer) {
    calculatorComponent.value?.applyPreset({ amount: offer.amount, term: offer.term, rate: offer.rate })
    calcRef.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function onUndecided() {
    const msg = 'Помоги выбрать стратегию'
    void chatRef.value?.sendMessage(msg)
    void chat.send(msg)
    document.querySelector('.products-view__chat')?.scrollIntoView({ behavior: 'smooth' })
}

async function onOfferApply(offer: CreditOffer) {
    if (!companyStore.currentCompany) return
    try {
        const newApp = await appStore.createApplication(companyStore.currentCompany.id, {
            product_slug: offer.id,
            amount: form.amount,
            term_months: form.term_months,
            purpose: form.purpose,
            has_collateral: form.has_collateral,
        })
        router.push({ name: 'client.application', params: { id: newApp.id } })
    } catch (e) {
    }
}

function onCalcApply(payload: { amount: number; term: number; rate: number; payment: number }) {
    const text = `Рассчитал кредит: ${formatRub(payload.amount)} на ${pluralizeMonths(payload.term)} под ${payload.rate.toFixed(1).replace('.', ',')}%, платёж ${formatRub(payload.payment)}. Что скажешь?`
    void chatRef.value?.sendMessage(text)
    void chat.send(text)
}

function onChatChangeConditions() {
    const payload = chat.payload
    if (payload && payload.extracted) {
        const ext = payload.extracted
        if (ext.amount) form.amount = Number(ext.amount)
        if (ext.term_months) form.term_months = Number(ext.term_months)

        const bestRate = mappedOffers.value[0]?.rate || 18.5

        calculatorComponent.value?.applyPreset({
            amount: form.amount,
            term: form.term_months,
            rate: bestRate
        })

        calcRef.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
}

async function onChatSubmitApplication() {
    if (!companyStore.currentCompany) return
    try {
        const text = `Отправить заявку на рассмотрение: ${form.amount} ₽ на ${form.term_months} месяцев`
        void chat.send(text)

        const newApp = await appStore.createApplication(companyStore.currentCompany.id, {
            product_slug: mappedOffers.value[0]?.id || 'working-capital',
            amount: form.amount,
            term_months: form.term_months,
            purpose: form.purpose,
            has_collateral: false,
        })
        router.push({ name: 'client.application', params: { id: newApp.id } })
    } catch (e) {
        console.error('Ошибка создания заявки', e)
    }
}

onMounted(async () => {
    if (companyStore.companies.length === 0) {
        await companyStore.fetchCompanies()
    }
    if (companyStore.currentCompany) {
        await financesStore.fetchFinances(companyStore.currentCompany.id)
    }
})

watch(
    () => companyStore.currentCompany?.id,
    (newId) => {
        if (newId && companyStore.currentCompany) {
            financesStore.fetchFinances(companyStore.currentCompany.id)
        }
    }
)
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.products-view {
    display: flex;
    flex-direction: column;
    gap: 24px;
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
}

.products-view__head {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.products-view__eyebrow {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.products-view__title {
    font-size: 32px;
    margin: 0;

    @include media-sm {
        font-size: 26px;
    }
}

.products-view__sub {
    font-size: 14px;
    color: var(--color-ink-soft);
    max-width: 640px;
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
    transition: opacity 0.3s ease;

    &.is-switching {
        opacity: 0.4;
        pointer-events: none;
        filter: grayscale(40%);
    }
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
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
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
    color: var(--color-ink-soft);
    line-height: 1.5;
    margin-bottom: 20px;
}

.form {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.form__grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;

    @include media-sm {
        grid-template-columns: 1fr;
    }
}

.form__field {
    display: flex;
    flex-direction: column;
    gap: 6px;

    span {
        font-size: 12px;
        color: var(--color-ink-soft);
    }

    input,
    select {
        padding: 10px 12px;
        border: 1px solid var(--color-line);
        border-radius: var(--radius-sm);
        background: var(--color-bg-muted);
        font-size: 14px;

        &:focus {
            outline: none;
            border-color: var(--color-accent);
        }
    }
}

.form__error {
    padding: 10px;
    background: var(--color-negative-soft);
    color: var(--color-negative);
    border-radius: var(--radius-sm);
    font-size: 13px;
}

.state-msg {
    padding: 20px;
    text-align: center;
    color: var(--color-ink-soft);
}

.offers-wrapper {
    position: relative;
    transition: opacity 0.3s ease;

    &.is-loading {
        opacity: 0.4;
        pointer-events: none;
    }
}

.charts-section {
    display: flex;
    flex-direction: column;
    gap: 16px;
}
</style>