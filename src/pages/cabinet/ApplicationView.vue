<template>
    <section class="app-view" v-if="app.currentApplication">
        <header class="app-header">
            <div class="app-header__top">
                <div>
                    <div class="app-header__number">Заявка №{{ app.currentApplication.number }}</div>
                    <h1 class="app-header__title">{{ app.currentApplication.product?.name || 'Кредит' }}</h1>
                    <p class="app-header__sub">
                        {{ app.currentApplication.company_name }} ·
                        <NumberFlow :value="app.currentApplication.amount" locales="ru-RU"
                            :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                        на
                        {{ app.currentApplication.term_months }} мес.
                    </p>
                </div>
                <Transition name="fade" mode="out-in">
                    <div :key="app.currentApplication.status.code" class="app-header__status"
                        :class="`status--${app.currentApplication.status.code}`">
                        {{ app.currentApplication.status.title }}
                    </div>
                </Transition>
            </div>
        </header>

        <div class="progress-bar" v-if="app.currentApplication.progress">
            <div class="progress-bar__line"></div>
            <div class="progress-bar__fill" :style="{ width: `calc((100% - 52px) * ${progressRatio})` }"></div>

            <div v-for="(stage, index) in app.currentApplication.progress" :key="stage.stage" class="progress-step"
                :class="`is-${stage.state}`">
                <div class="progress-step__dot"></div>
                <div class="progress-step__label">{{ stage.title }}</div>
            </div>
        </div>

        <div v-if="app.currentApplication.info_request" class="card info-card" key="info">
            <h2 class="card__title">Банк просит уточнить</h2>
            <p class="info-comment">{{ app.currentApplication.info_request.comment }}</p>
            <ul class="info-list">
                <li v-for="item in app.currentApplication.info_request.items" :key="item.code">
                    <i class="fa-solid fa-circle-exclamation" /> {{ item.message }}
                </li>
            </ul>
            <p class="info-deadline">Срок ответа: {{ formatDateTime(app.currentApplication.info_request.deadline) }}</p>
        </div>

        <div class="app-layout">
            <TransitionGroup name="card-list" tag="div" class="app-main">

                <div v-if="app.error" class="alert alert--error" key="error">
                    <p>{{ app.error }}</p>
                    <button class="btn btn--sm" @click="app.clearError">Закрыть</button>
                </div>

                <div class="card status-card" :key="'status-' + app.currentApplication.status.code">
                    <h2 class="card__title">
                        {{ app.currentApplication.status.title }}
                        <i v-if="app.currentApplication.status.code === 'waiting_external'"
                            class="fa-solid fa-circle-notch fa-spin status-spinner" />
                    </h2>
                    <p class="status-desc">{{ app.currentApplication.status.description }}</p>
                    <p class="status-next"><strong>Что делать:</strong> {{ app.currentApplication.status.next_step }}
                    </p>
                </div>

                <div v-if="app.currentApplication.decision" class="card decision-card" key="decision">
                    <h2 class="card__title">Решение банка: {{ app.currentApplication.decision.outcome_title }}</h2>
                    <p class="decision-origin">Принято: {{ app.currentApplication.decision.origin_title }}</p>
                    <p v-if="app.currentApplication.decision.comment" class="decision-comment">
                        «{{ app.currentApplication.decision.comment }}»
                    </p>

                    <div v-if="app.currentApplication.decision.offer" class="offer-grid" style="margin-top: 16px;">
                        <div><span>Сумма</span><b>{{ formatRub(app.currentApplication.decision.offer.amount) }}</b>
                        </div>
                        <div><span>Срок</span><b>{{ app.currentApplication.decision.offer.term_months }} мес.</b></div>
                        <div><span>Ставка</span><b>{{ app.currentApplication.decision.offer.rate }}%</b></div>
                        <div><span>Платёж</span><b>{{ formatRub(app.currentApplication.decision.offer.monthly_payment)
                        }}</b></div>
                    </div>

                    <div v-if="app.currentApplication.decision.offer?.changes?.length" class="offer-changes">
                        <h3>Что изменилось:</h3>
                        <ul>
                            <li v-for="change in app.currentApplication.decision.offer.changes" :key="change">
                                {{ change }}
                            </li>
                        </ul>
                    </div>

                    <div v-if="app.currentApplication.decision.reasons?.length" class="decision-reasons">
                        <h3>Причины:</h3>
                        <ul>
                            <li v-for="r in app.currentApplication.decision.reasons" :key="r.code">{{ r.text }}</li>
                        </ul>
                    </div>

                    <div v-if="app.currentApplication.decision.risk" class="risk-section">
                        <div class="risk-header">
                            <h3>Оценка риска: {{ app.currentApplication.decision.risk.score }} баллов (Класс {{
                                app.currentApplication.decision.risk.grade }})</h3>
                            <span v-if="app.currentApplication.decision.risk.is_partial" class="badge badge--warn">По
                                неполным данным</span>
                        </div>
                        <div class="risk-factors">
                            <div v-for="f in app.currentApplication.decision.risk.factors" :key="f.code"
                                class="risk-factor">
                                <div class="rf-head">
                                    <span>{{ f.title }}</span>
                                    <b
                                        :class="f.impact === 'positive' ? 'text-pos' : f.impact === 'negative' ? 'text-neg' : ''">
                                        {{ f.points > 0 ? '+' : '' }}{{ f.points }}
                                    </b>
                                </div>
                                <div class="rf-desc">{{ f.value_text }} — {{ f.explanation }}</div>
                                <div v-if="f.hint" class="rf-hint"><i class="fa-solid fa-lightbulb" /> {{ f.hint }}
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <div v-if="app.currentApplication.info_request" class="card info-card" key="info">
                    <h2 class="card__title">Банк просит уточнить</h2>
                    <p class="info-comment">{{ app.currentApplication.info_request.comment }}</p>
                    <ul class="info-list">
                        <li v-for="item in app.currentApplication.info_request.items" :key="item.code">
                            <i class="fa-solid fa-circle-exclamation" /> {{ item.message }}
                        </li>
                    </ul>
                </div>

                <div v-if="canUploadDocuments" class="card" key="upload">
                    <h2 class="card__title">Прикрепить документы</h2>
                    <FileUpload ref="fileUploadRef" @update:files="onFilesUpdate" />
                    <button class="btn btn--primary btn--block" style="margin-top: 16px;"
                        :disabled="uploadedFiles.length === 0 || uploading" @click="uploadFiles">
                        {{ uploading ? 'Загрузка...' : 'Загрузить' }}
                    </button>
                </div>

                <div v-if="app.currentApplication.documents?.length" class="card" key="documents">
                    <h2 class="card__title">Загруженные документы</h2>
                    <ul class="docs-list">
                        <li v-for="doc in app.currentApplication.documents" :key="doc.id">
                            <i class="fa-solid fa-file-lines"></i>
                            <div class="doc-info">
                                <span class="doc-title">{{ doc.title }}</span>
                                <span class="doc-origin">{{ doc.origin === 'bank' ? 'От банка' : 'Загружено вами'
                                }}</span>
                            </div>
                            <button v-if="doc.origin !== 'bank'" class="btn btn--sm doc-delete"
                                @click="removeDocument(doc.id)">
                                <i class="fa-solid fa-trash-can"></i>
                            </button>
                            <button v-else class="btn btn--sm">Открыть</button>
                        </li>
                    </ul>
                </div>

                <div class="actions" v-if="filteredActions.length > 0" key="actions">
                    <button v-for="action in filteredActions" :key="action" class="btn btn--primary"
                        :disabled="actionLoading" @click="handleAction(action)">
                        {{ getActionTitle(action) }}
                    </button>
                </div>

            </TransitionGroup>

            <div class="app-sidebar">
                <div class="card">
                    <h2 class="card__title">Детали заявки</h2>
                    <ul class="details-list">
                        <li><span>Цель</span> <b>{{ app.currentApplication.purpose_title }}</b></li>
                        <li><span>Залог</span> <b>{{ app.currentApplication.has_collateral ? 'Да' : 'Нет' }}</b></li>
                        <li><span>Создана</span> <b>{{ formatDateTime(app.currentApplication.created_at) }}</b></li>
                    </ul>
                </div>
            </div>
        </div>
    </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useApplicationStore } from '@/stores/application'
import { formatRub, formatDateTime } from '@/lib/format'
import NumberFlow from '@number-flow/vue'
import FileUpload from '@/features/application/FileUpload.vue'
import { usePageMeta } from '@/seo/usePageMeta'

const route = useRoute()
const app = useApplicationStore()
const applicationId = route.params.id as string

usePageMeta({
    title: 'Карточка заявки',
    description: 'Статус кредитной заявки, условия банка и документы.',
    path: `/cabinet/applications/${applicationId}`,
    noindex: true,
})

const filteredActions = computed(() => {
    return app.currentApplication?.actions?.filter((a: string) => !['edit', 'upload_document'].includes(a)) || []
})

const actionLoading = ref(false)

const progressRatio = computed(() => {
    const progress = app.currentApplication?.progress
    if (!progress || progress.length === 0) return 0
    const currentIndex = progress.findIndex((p: any) => p.state === 'current')
    const isFinished = progress.every((p: any) => p.state === 'done')

    if (isFinished) return 1
    if (currentIndex === -1) return 0

    const totalSteps = progress.length - 1
    return currentIndex / totalSteps
})

let pollInterval: ReturnType<typeof setInterval> | null = null
const pollingStatuses = ['submitted', 'validation', 'enrichment', 'waiting_external', 'scoring', 'decision']

function startPolling() {
    if (pollInterval) return
    pollInterval = setInterval(() => {
        const status = app.currentApplication?.status.code
        if (status && pollingStatuses.includes(status)) {
            app.fetchApplication(applicationId, true)
        } else {
            stopPolling()
        }
    }, 5000)
}

function stopPolling() {
    if (pollInterval) {
        clearInterval(pollInterval)
        pollInterval = null
    }
}

onMounted(() => {
    app.fetchApplication(applicationId)
    startPolling()
})

onUnmounted(() => stopPolling())

const fileUploadRef = ref<any>(null)
const uploadedFiles = ref<File[]>([])
const uploading = ref(false)

const canUploadDocuments = computed(() => {
    const code = app.currentApplication?.status.code
    return code === 'draft' || code === 'needs_info'
})

function onFilesUpdate(files: File[]) {
    uploadedFiles.value = files
}

async function uploadFiles() {
    if (!uploadedFiles.value.length) return
    uploading.value = true
    try {
        await app.uploadDocument(applicationId, uploadedFiles.value[0], 'financial_statement')
        uploadedFiles.value = []
        if (fileUploadRef.value) fileUploadRef.value.files = []
    } finally {
        uploading.value = false
    }
}

async function removeDocument(docId: string) {
    if (confirm('Удалить документ?')) {
        await app.deleteDocument(applicationId, docId)
    }
}

async function handleAction(action: string) {
    actionLoading.value = true
    try {
        if (action === 'submit') await app.submitApplication(applicationId)
        else if (action === 'accept_offer') await app.acceptOffer(applicationId)
        else if (action === 'sign') await app.signDocuments(applicationId)
        else if (action === 'resubmit') await app.resubmitApplication(applicationId)
        else if (action === 'escalate') {
            const comment = prompt('Что не устроило в предложении? (Необязательно)')
            await app.escalateApplication(applicationId, comment || undefined)
        }
        else if (action === 'cancel') {
            if (confirm('Вы уверены, что хотите отозвать заявку?')) {
                await app.cancelApplication(applicationId, 'Отозвана клиентом')
            }
        }
    } finally {
        actionLoading.value = false
    }
}

function getActionTitle(action: string): string {
    const titles: Record<string, string> = {
        submit: 'Отправить в банк',
        cancel: 'Отозвать заявку',
        accept_offer: 'Принять предложение',
        sign: 'Подписать документы',
        resubmit: 'Отправить снова',
        escalate: 'Попросить пересмотр'
    }
    return titles[action] || action
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.app-view {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 24px;
}

.app-header {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
}

.app-header__top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
}

.app-header__number {
    font-size: 12px;
    color: var(--color-ink-soft);
    margin-bottom: 4px;
}

.app-header__title {
    font-size: 24px;
    margin-bottom: 8px;
}

.app-header__sub {
    font-size: 14px;
    color: var(--color-ink-soft);
}

.app-header__status {
    padding: 8px 16px;
    border-radius: 20px;
    font-weight: 600;
    font-size: 13px;
    background: var(--color-bg-muted);
    transition: all 0.3s ease;
}

.status--draft {
    color: var(--color-ink-soft);
}

.status--pre_approved {
    color: #1f9d55;
    background: #e8f5e9;
}

.status--documents_ready {
    color: #0d47a1;
    background: #e3f2fd;
}

.progress-bar {
    position: relative;
    display: flex;
    justify-content: space-between;
    padding: 0 20px;
    margin: 10px 0;
}

.progress-bar__line {
    position: absolute;
    top: 6px;
    left: 26px;
    right: 26px;
    height: 2px;
    background: var(--color-line);
    z-index: 1;
}

.progress-bar__fill {
    position: absolute;
    top: 6px;
    left: 26px;
    height: 2px;
    background: var(--color-accent);
    z-index: 2;
    transition: width 0.8s cubic-bezier(0.4, 0, 0.2, 1);
}

.progress-step {
    position: relative;
    z-index: 3;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
}

.progress-step__dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: var(--color-bg-surface);
    border: 2px solid var(--color-line);
    transition: all 0.3s ease;
}

.progress-step__label {
    font-size: 11px;
    color: var(--color-ink-soft);
    text-align: center;
    transition: color 0.3s ease;
}

.progress-step.is-done .progress-step__dot {
    background: var(--color-accent);
    border-color: var(--color-accent);
}

.progress-step.is-current .progress-step__dot {
    border-color: var(--color-accent);
    background: var(--color-bg-surface);
    box-shadow: 0 0 0 3px var(--color-accent-soft);
}

.progress-step.is-current .progress-step__label {
    color: var(--color-ink);
    font-weight: 600;
}

.app-layout {
    display: grid;
    grid-template-columns: 1fr 340px;
    gap: 24px;
    align-items: start;

    @include media-md {
        grid-template-columns: 1fr;
    }
}

.app-main {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.app-sidebar {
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

.status-desc {
    font-size: 15px;
    margin-bottom: 12px;
}

.status-next {
    font-size: 14px;
    color: var(--color-ink-soft);
}

.offer-card {
    border-color: var(--color-positive);
    background: var(--color-positive-soft);
}

.offer-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 16px;
    margin-bottom: 16px;
}

.offer-grid div {
    display: flex;
    flex-direction: column;
    gap: 4px;
}

.offer-grid span {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.offer-grid b {
    font-size: 18px;
    color: var(--color-ink);
}

.offer-valid {
    font-size: 12px;
    color: var(--color-warn);
}

.docs-list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.docs-list li {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px;
    border: 1px solid var(--color-line);
    border-radius: var(--radius-sm);
    background: var(--color-bg-surface);
}

.doc-info {
    flex: 1;
    display: flex;
    flex-direction: column;
}

.doc-title {
    font-size: 13px;
    font-weight: 500;
}

.doc-origin {
    font-size: 11px;
    color: var(--color-ink-soft);
}

.doc-delete {
    color: var(--color-negative);
    border-color: transparent;
    background: transparent;

    &:hover {
        background: var(--color-negative-soft);
    }
}

.docs-list li span {
    flex: 1;
    font-size: 14px;
}

.actions {
    display: flex;
    gap: 12px;
    margin-top: 8px;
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

.fade-enter-active,
.fade-leave-active {
    transition: opacity 0.3s ease;
}

.fade-enter-from,
.fade-leave-to {
    opacity: 0;
}

.card-list-enter-active {
    transition: all 0.5s cubic-bezier(0.25, 1, 0.5, 1);
}

.card-list-leave-active {
    transition: all 0.3s ease;
    position: absolute;
    width: 100%;
    opacity: 0;
}

.info-deadline {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.card-list-enter-from {
    opacity: 0;
    transform: translateY(20px) scale(0.98);
}

.card-list-move {
    transition: transform 0.5s cubic-bezier(0.25, 1, 0.5, 1);
}

.decision-origin {
    font-size: 12px;
    color: var(--color-ink-soft);
    margin-bottom: 12px;
}

.decision-reasons ul,
.decision-hints ul {
    margin: 8px 0 16px 20px;
    padding: 0;
    font-size: 13px;
}

.decision-hints {
    color: var(--color-warn);
}

.risk-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 16px;
}

.risk-header h3 {
    font-size: 16px;
    margin: 0;
}

.risk-factors {
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.risk-factor {
    padding-bottom: 12px;
    border-bottom: 1px solid var(--color-line);
}

.rf-head {
    display: flex;
    justify-content: space-between;
    font-size: 13px;
    font-weight: 600;
    margin-bottom: 4px;
}

.rf-desc {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.text-pos {
    color: var(--color-positive);
}

.offer-changes {
    margin-top: 16px;
    padding: 16px;
    background: var(--color-warn-soft);
    border: 1px solid var(--color-warn);
    border-radius: var(--radius-sm);
}

.offer-changes h3 {
    font-size: 14px;
    color: var(--color-warn);
    margin-bottom: 8px;
}

.offer-changes ul {
    margin: 0;
    padding-left: 20px;
    font-size: 13px;
    color: var(--color-ink);
}

.status-spinner {
    margin-left: 8px;
    color: var(--color-warn);
    font-size: 16px;
}

.decision-card {
    border-color: var(--color-accent);
}

.decision-comment {
    font-size: 15px;
    font-style: italic;
    padding: 12px;
    background: var(--color-bg-muted);
    border-radius: var(--radius-sm);
    margin-bottom: 20px;
}

.decision-reasons ul {
    margin: 8px 0 16px 20px;
    padding: 0;
    font-size: 13px;
}

.risk-section {
    margin-top: 24px;
    padding-top: 24px;
    border-top: 1px dashed var(--color-line);
}

.badge--warn {
    background: var(--color-warn-soft);
    color: var(--color-warn);
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 4px;
}

.risk-factor:last-child {
    border: none;
    padding-bottom: 0;
}

.rf-hint {
    font-size: 11px;
    color: var(--color-warn);
    margin-top: 6px;
    display: flex;
    gap: 6px;
    align-items: flex-start;
}

.text-neg {
    color: var(--color-negative);
}

.info-card {
    border-color: var(--color-warn);
    background: var(--color-warn-soft);
}

.info-comment {
    font-size: 14px;
    margin-bottom: 12px;
}

.info-list {
    padding-left: 20px;
    font-size: 13px;
    color: var(--color-warn);
    margin-bottom: 12px;
}

.alert--error {
    padding: 16px;
    border-radius: var(--radius-md);
    background: var(--color-negative-soft);
    color: var(--color-negative);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    border: 1px solid var(--color-negative);
}
</style>