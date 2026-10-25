<template>
    <section class="app-view" v-if="app.currentApplication">
        <header class="app-header">
            <div class="app-header__top">
                <div>
                    <div class="app-header__number">Заявка №{{ app.currentApplication.number }}</div>
                    <h1 class="app-header__title">{{ app.currentApplication.product?.name || 'Кредит' }}</h1>
                    <p class="app-header__sub">
                        {{ app.currentApplication.company_name }} ·
                        {{ formatRub(app.currentApplication.amount) }} на {{ app.currentApplication.term_months }} мес.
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

        <div class="app-layout">
            <TransitionGroup name="card-list" tag="div" class="app-main">

                <div class="card status-card" :key="'status-' + app.currentApplication.status.code">
                    <h2 class="card__title">{{ app.currentApplication.status.title }}</h2>
                    <p class="status-desc">{{ app.currentApplication.status.description }}</p>
                    <p class="status-next"><strong>Что делать:</strong> {{ app.currentApplication.status.next_step }}
                    </p>
                </div>

                <div v-if="app.currentApplication.decision && app.currentApplication.decision.offer"
                    class="card offer-card" key="offer">
                    <h2 class="card__title">Предложение банка</h2>
                    <div class="offer-grid">
                        <div>
                            <span>Сумма</span>
                            <b>
                                <NumberFlow :value="app.currentApplication.decision.offer.amount"
                                    :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                            </b>
                        </div>
                        <div>
                            <span>Срок</span>
                            <b>
                                <NumberFlow :value="app.currentApplication.decision.offer.term_months" suffix=" мес." />
                            </b>
                        </div>
                        <div>
                            <span>Ставка</span>
                            <b>
                                <NumberFlow :value="app.currentApplication.decision.offer.rate"
                                    :format="{ style: 'percent', maximumFractionDigits: 1 }" />
                            </b>
                        </div>
                        <div>
                            <span>Платёж</span>
                            <b>
                                <NumberFlow :value="app.currentApplication.decision.offer.monthly_payment"
                                    :format="{ style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }" />
                            </b>
                        </div>
                    </div>
                    <p class="offer-valid">Действует до: {{
                        formatDate(app.currentApplication.decision.offer.valid_until) }}</p>
                </div>

                <div v-if="canUploadDocuments" class="card" key="upload">
                    <h2 class="card__title">Прикрепить документы</h2>
                    <p class="card__sub">Загрузите отчётность или другие документы.</p>

                    <FileUpload ref="fileUploadRef" @update:files="onFilesUpdate" />

                    <button class="btn btn--primary btn--block" style="margin-top: 16px;"
                        :disabled="uploadedFiles.length === 0 || uploading" @click="uploadFiles">
                        {{ uploading ? 'Загрузка...' : 'Загрузить' }}
                    </button>
                </div>

                <div v-if="app.currentApplication.documents && app.currentApplication.documents.length > 0" class="card"
                    key="documents">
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

                <div class="actions" v-if="app.currentApplication.actions.length > 0" key="actions">
                    <button v-for="action in app.currentApplication.actions" :key="action" class="btn btn--primary"
                        :disabled="app.loading" @click="handleAction(action)">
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
                        <li><span>Создана</span> <b>{{ formatDate(app.currentApplication.created_at) }}</b></li>
                    </ul>
                </div>
            </div>
        </div>
    </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useApplicationStore } from '@/stores/application'
import { formatRub } from '@/lib/format'
import NumberFlow from '@number-flow/vue'
import FileUpload from '@/features/application/FileUpload.vue'
import { usePageMeta } from '@/seo/usePageMeta'

const route = useRoute()
const app = useApplicationStore()

usePageMeta({
    title: 'Карточка заявки',
    description: 'Статус кредитной заявки, условия банка и документы.',
    path: `/cabinet/applications/${route.params.id}`,
    noindex: true,
})

onMounted(() => {
    const id = route.params.id as string
    app.fetchApplication(id)
})

const canUploadDocuments = computed(() => {
    const code = app.currentApplication?.status.code
    return code === 'draft' || code === 'needs_info'
})

const fileUploadRef = ref<any>(null)
const uploadedFiles = ref<File[]>([])
const uploading = ref(false)

function onFilesUpdate(files: File[]) {
    uploadedFiles.value = files
}

async function uploadFiles() {
    if (!uploadedFiles.value.length || !app.currentApplication) return
    uploading.value = true

    try {
        await new Promise(r => setTimeout(r, 1000))

        if (app.currentApplication.id.startsWith('mock-')) {
            uploadedFiles.value.forEach((f, i) => {
                app.currentApplication?.documents.push({
                    id: `upload-${Date.now()}-${i}`,
                    title: f.name,
                    kind: 'other',
                    origin: 'client',
                    sha256: 'mock-hash',
                })
            })
        }

        uploadedFiles.value = []
        if (fileUploadRef.value) {
            fileUploadRef.value.files = []
        }
    } finally {
        uploading.value = false
    }
}

async function removeDocument(docId: string) {
    if (!app.currentApplication) return
    if (confirm('Удалить документ?')) {
        await app.deleteDocument(app.currentApplication.id, docId)
    }
}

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

async function handleAction(action: string) {
    const id = route.params.id as string
    if (action === 'submit') await app.submitApplication(id)
    else if (action === 'accept_offer') await app.acceptOffer(id)
    else if (action === 'sign') await app.signDocuments(id)
    else if (action === 'cancel') {
        if (confirm('Отозвать заявку?')) alert('В разработке')
    }
}

function getActionTitle(action: string): string {
    const titles: Record<string, string> = {
        submit: 'Отправить в банк', cancel: 'Отозвать заявку',
        accept_offer: 'Принять предложение', sign: 'Подписать документы'
    }
    return titles[action] || action
}

function formatDate(iso: string | null) {
    if (!iso) return '—'
    return new Date(iso).toLocaleDateString('ru-RU')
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

.card-list-enter-from {
    opacity: 0;
    transform: translateY(20px) scale(0.98);
}

.card-list-move {
    transition: transform 0.5s cubic-bezier(0.25, 1, 0.5, 1);
}
</style>