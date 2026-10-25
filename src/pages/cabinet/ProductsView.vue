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
            <div class="products-view__main">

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
                            <label class="form__checkbox">
                                <input v-model="form.has_collateral" type="checkbox" />
                                <span>Есть залог</span>
                            </label>
                        </div>

                        <button type="submit" class="btn btn--primary btn--block" :disabled="recs.loading">
                            {{ recs.loading ? 'Подбираем...' : 'Подобрать кредит' }}
                        </button>
                        <p v-if="recs.error" class="form__error">{{ recs.error }}</p>
                    </form>
                </div>

                <div class="card" v-if="mappedOffers.length > 0 && analysisMock">
                    <h2 class="card__title">Предодобренные кредиты</h2>
                    <p class="card__sub">Условия рассчитаны по вашей финансовой отчётности</p>
                    <OffersGrid :offers="mappedOffers" :analysis="analysisMock" :selected-strategy="'balance'"
                        :recommended-id="mappedOffers[0]?.id" @calc="onOfferCalc" @apply="onOfferApply" />
                </div>
                <div v-else-if="!recs.loading && recs.result && recs.result.items.length === 0" class="card">
                    <p class="state-msg">К сожалению, по вашим параметрам ничего не найдено.</p>
                </div>

                <div ref="calcRef" class="card">
                    <h2 class="card__title">Кредитный калькулятор</h2>
                    <p class="card__sub">Подберите параметры и обсудите их с ассистентом</p>
                    <LoanCalculator ref="calculatorComponent" :avg-profit="analysisMock?.averageProfit || 0"
                        :default-amount="form.amount" :default-term="form.term_months"
                        :default-rate="mappedOffers[0]?.rate || 18.5" @apply="onCalcApply" />
                </div>
            </div>

            <ChatWindow ref="chatRef" class="products-view__chat" title="ИИ-помощник"
                placeholder="На что нужны средства?"
                context-text="Данные компании из кабинета не отправляются автоматически." :chips="quickQuestions"
                :company-id="companyStore.currentCompany?.id" :greeting="greeting" />
        </div>
    </section>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useCompanyStore } from '@/stores/company'
import { useRecommendationsStore } from '@/stores/recommendations'
import { useFinancesStore } from '@/stores/finances'
import { useChatStore } from '@/stores/chat'
import { formatRub, pluralizeMonths } from '@/lib/format'
import type { CreditOffer, ProfileAnalysis } from '@/types/company'
import { useRouter } from 'vue-router'
import { useApplicationStore } from '@/stores/application'
import OffersGrid from '@/features/dashboard/OffersGrid.vue'
import LoanCalculator from '@/features/calculator/LoanCalculator.vue'
import ChatWindow from '@/features/chat/ChatWindow.vue'
import { usePageMeta } from '@/seo/usePageMeta'

usePageMeta({
    title: 'Подбор кредита',
    description: 'Онлайн-подбор кредитных продуктов для малого и микробизнеса с расчетом платежей и шансов одобрения.',
    path: '/cabinet/products',
})

const companyStore = useCompanyStore()
const recs = useRecommendationsStore()
const financesStore = useFinancesStore()
const chat = useChatStore()
const router = useRouter()
const appStore = useApplicationStore()

const chatRef = ref<InstanceType<typeof ChatWindow> | null>(null)
const calcRef = ref<HTMLElement | null>(null)
const calculatorComponent = ref<InstanceType<typeof LoanCalculator> | null>(null)

const form = reactive({
    amount: 1500000,
    term_months: 24,
    purpose: 'working_capital',
    has_collateral: false,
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
    return recs.result.items.map((item) => ({
        id: item.product.slug,
        name: item.product.name,
        icon: 'fa-building',
        rate: item.estimated_rate,
        term: form.term_months,
        revenueMultiple: 0,
        paymentCapacityShare: 0,
        tags: ['balance'],
        desc: item.product.description,
        amount: form.amount,
        pay: item.monthly_payment,
    }))
})

async function onSubmit() {
    if (!companyStore.currentCompany) return
    await recs.fetchRecommendations(
        companyStore.currentCompany.slug,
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

async function onOfferApply(offer: CreditOffer) {
    if (!companyStore.currentCompany) return

    try {
        const newApp = await appStore.createApplication(companyStore.currentCompany.slug, {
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

onMounted(async () => {
    if (companyStore.companies.length === 0) {
        await companyStore.fetchCompanies()
    }
    if (companyStore.currentCompany) {
        await financesStore.fetchFinances(companyStore.currentCompany.slug)
    }
})

watch(
    () => companyStore.currentCompany?.id,
    (newId) => {
        if (newId && companyStore.currentCompany) {
            financesStore.fetchFinances(companyStore.currentCompany.slug)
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

.form__checkbox {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    cursor: pointer;
    margin-top: 8px;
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
</style>