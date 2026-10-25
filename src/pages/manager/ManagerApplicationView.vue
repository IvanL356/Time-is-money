<template>
    <section class="manager-app" v-if="app.currentApplication">
        <header class="manager-app__head">
            <div>
                <div class="manager-app__number">Заявка №{{ app.currentApplication.number }}</div>
                <h1 class="manager-app__title">{{ app.currentApplication.company_name }}</h1>
                <p class="manager-app__sub">
                    {{ formatRub(app.currentApplication.amount) }} · {{ app.currentApplication.term_months }} мес. ·
                    <b>{{ app.currentApplication.status.title }}</b>
                </p>
            </div>
            <div class="manager-app__actions" v-if="app.currentApplication.actions.includes('take')">
                <button class="btn btn--primary" @click="takeApp">Взять в работу</button>
            </div>
            <div class="manager-app__actions" v-else-if="isAssigned">
                <button class="btn btn--primary" @click="showDecisionModal = true">Принять решение</button>
            </div>
        </header>

        <div class="manager-app__layout">
            <div class="manager-app__main">

                <div class="card" v-if="mockRisk">
                    <h2 class="card__title">Оценка риска</h2>
                    <div class="risk-grid">
                        <div class="risk-score">
                            <span class="risk-score__label">Скоринг</span>
                            <span class="risk-score__value">
                                <NumberFlow :value="mockRisk.score" locales="ru-RU" />
                            </span>
                            <span class="risk-badge" :class="`risk--${mockRisk.grade}`">{{ mockRisk.grade }}</span>
                        </div>
                        <div class="risk-factors">
                            <div v-for="f in mockRisk.factors" :key="f.code" class="risk-factor">
                                <span>{{ f.title }}</span>
                                <b :class="f.impact === 'positive' ? 'text-pos' : 'text-neg'">{{ f.value }}</b>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="card">
                    <h2 class="card__title">Детали</h2>
                    <ul class="details-list">
                        <li><span>Цель</span> <b>{{ app.currentApplication.purpose_title }}</b></li>
                        <li><span>Залог</span> <b>{{ app.currentApplication.has_collateral ? 'Да' : 'Нет' }}</b></li>
                        <li><span>Дата подачи</span> <b>{{ formatDate(app.currentApplication.created_at) }}</b></li>
                    </ul>
                </div>
            </div>

            <div class="manager-app__sidebar">
                <div class="card">
                    <h2 class="card__title">История</h2>
                    <div class="timeline">
                        <div class="timeline-item">
                            <div class="timeline-dot"></div>
                            <div class="timeline-content">
                                <p><b>Заявка создана</b></p>
                                <small>{{ formatDate(app.currentApplication.created_at) }}</small>
                            </div>
                        </div>
                        <div class="timeline-item">
                            <div class="timeline-dot"></div>
                            <div class="timeline-content">
                                <p><b>Отправлена в банк</b></p>
                                <small>Клиентом</small>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <DecisionModal v-if="showDecisionModal" :application-id="app.currentApplication.id"
            @close="showDecisionModal = false" />
    </section>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useApplicationStore } from '@/stores/application'
import { formatRub } from '@/lib/format'
import { usePageMeta } from '@/seo/usePageMeta'
import DecisionModal from '@/pages/manager/DecisionModal.vue'
import NumberFlow from '@number-flow/vue'

const route = useRoute()
const app = useApplicationStore()
const showDecisionModal = ref(false)

usePageMeta({
    title: 'Решение по заявке',
    description: 'Рабочее место менеджера для принятия решений по кредитным заявкам.',
    path: `/manager/queue/${route.params.id}`,
    noindex: true,
})

const isAssigned = computed(() => {
    return app.currentApplication?.actions?.includes('approve')
})

const mockRisk = computed(() => {
    if (!app.currentApplication || app.currentApplication.status.code === 'draft') return null
    return {
        score: 720,
        grade: 'B',
        factors: [
            { code: 'age', title: 'Возраст бизнеса', value: '64 мес.', impact: 'positive' },
            { code: 'debt', title: 'Долговая нагрузка', value: '35%', impact: 'neutral' },
            { code: 'credit', title: 'Кредитная история', value: 'Есть просрочки', impact: 'negative' }
        ]
    }
})

onMounted(() => {
    const id = route.params.id as string
    app.fetchApplication(id)
})

async function takeApp() {
    const id = route.params.id as string
    await app.takeApplication(id)
}

function formatDate(iso: string | null) {
    if (!iso) return '—'
    return new Date(iso).toLocaleDateString('ru-RU')
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.manager-app {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 24px;
}

.manager-app__head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
}

.manager-app__number {
    font-size: 12px;
    color: var(--color-ink-soft);
    margin-bottom: 4px;
}

.manager-app__title {
    font-size: 24px;
    margin-bottom: 8px;
}

.manager-app__sub {
    font-size: 14px;
    color: var(--color-ink-soft);
}

.manager-app__layout {
    display: grid;
    grid-template-columns: 1fr 340px;
    gap: 24px;
    align-items: start;

    @include media-md {
        grid-template-columns: 1fr;
    }
}

.manager-app__main {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.manager-app__sidebar {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
}

.card__title {
    font-size: 18px;
    margin-bottom: 16px;
}

.risk-grid {
    display: flex;
    gap: 24px;
    align-items: flex-start;
}

.risk-score {
    display: flex;
    flex-direction: column;
    align-items: center;
    background: var(--color-bg-muted);
    padding: 16px;
    border-radius: var(--radius-md);
    min-width: 100px;
}

.risk-score__label {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.risk-score__value {
    font-size: 32px;
    font-weight: 700;
    line-height: 1.2;
    margin: 4px 0;
}

.risk-badge {
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 14px;
}

.risk--A,
.risk--B {
    background: #e8f5e9;
    color: #1f9d55;
}

.risk--C {
    background: #fff8ec;
    color: #c28b00;
}

.risk--D,
.risk--E {
    background: #ffebee;
    color: #b91c1c;
}

.risk-factors {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.risk-factor {
    display: flex;
    justify-content: space-between;
    font-size: 13px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--color-line);
}

.risk-factor:last-child {
    border: none;
    padding-bottom: 0;
}

.text-pos {
    color: var(--color-positive);
}

.text-neg {
    color: var(--color-negative);
}

.details-list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
    font-size: 14px;
}

.details-list li {
    display: flex;
    justify-content: space-between;
    border-bottom: 1px solid var(--color-line);
    padding-bottom: 8px;
}

.details-list li:last-child {
    border: none;
}

.details-list span {
    color: var(--color-ink-soft);
}

.timeline {
    display: flex;
    flex-direction: column;
    gap: 16px;
    border-left: 2px solid var(--color-line);
    margin-left: 8px;
    padding-left: 16px;
    position: relative;
}

.timeline-item {
    position: relative;
}

.timeline-dot {
    position: absolute;
    left: -21px;
    top: 4px;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--color-accent);
    border: 2px solid var(--color-bg-surface);
}

.timeline-content p {
    font-size: 14px;
    margin: 0 0 4px 0;
}

.timeline-content small {
    color: var(--color-ink-soft);
    font-size: 12px;
}
</style>