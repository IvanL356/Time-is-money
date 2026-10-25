import { ref } from 'vue'
import { defineStore } from 'pinia'
import axios from 'axios'

const API_BASE = import.meta.env.VITE_API_URL || '/api'
const USE_MOCK_FALLBACK = true

export const useApplicationStore = defineStore('application', () => {
    const currentApplication = ref<any | null>(null)
    const etag = ref<string | null>(null)
    const loading = ref(false)
    const error = ref<string | null>(null)

    const managerQueue = ref([
        { id: 'mock-1', number: 'K-2026-1111', company_name: 'ООО «Вектор Логистик»', amount: 6000000, status: 'manual_review', status_title: 'У менеджера', risk: 'C', review_reason: 'Пограничный риск' },
        { id: 'mock-2', number: 'K-2026-2222', company_name: 'ООО «Мотор Сервис»', amount: 9000000, status: 'pre_approved_with_changes', status_title: 'Одобрена на других условиях', risk: 'B', review_reason: 'Запрос пересмотра' },
        { id: 'mock-3', number: 'K-2026-3333', company_name: 'ИП Соколова', amount: 2000000, status: 'rejected', status_title: 'Отказ', risk: 'E', review_reason: 'Стоп-факторы' },
    ])

    const savedMock = sessionStorage.getItem('mock-application')
    if (savedMock) currentApplication.value = JSON.parse(savedMock)

    function saveMock() {
        if (currentApplication.value?.id?.startsWith('mock-')) {
            sessionStorage.setItem('mock-application', JSON.stringify(currentApplication.value))
        }
    }

    async function createApplication(companyRef: string, payload: any) {
        loading.value = true
        try {
            const { data } = await axios.post(`${API_BASE}/companies/${companyRef}/applications`, payload)
            currentApplication.value = data
            return data
        } catch (err: any) {
            if (err.response?.status === 404 && USE_MOCK_FALLBACK) {
                const mockApp = generateMockApplication(payload)
                currentApplication.value = mockApp
                saveMock()
                return mockApp
            }
            error.value = 'Не удалось создать заявку'
            throw err
        } finally { loading.value = false }
    }

    async function fetchApplication(id: string) {
        if (id.startsWith('mock-') && currentApplication.value?.id === id) return

        loading.value = true
        try {
            if (id.startsWith('mock-')) {
                if (!currentApplication.value || currentApplication.value.id !== id) {
                    currentApplication.value = generateManagerMockApplication(id)
                }
                return
            }

            const response = await axios.get(`${API_BASE}/applications/${id}`)
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (!id.startsWith('mock-')) error.value = 'Не удалось загрузить заявку'
        } finally { loading.value = false }
    }

    async function submitApplication(id: string) {
        loading.value = true
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await axios.post(`${API_BASE}/applications/${id}/submit`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (id.startsWith('mock-') && USE_MOCK_FALLBACK) {
                await new Promise(r => setTimeout(r, 800))
                if (currentApplication.value) {
                    currentApplication.value.status = {
                        code: 'pre_approved', title: 'Предварительно одобрена',
                        description: 'Банк одобрил вашу заявку. Ознакомьтесь с условиями.',
                        next_step: 'Примите предложение банка.', stage: 'decision', stage_title: 'Решение', waiting_for: 'client', is_final: false
                    }
                    currentApplication.value.progress = [
                        { stage: 'application', title: 'Заявка', state: 'done' },
                        { stage: 'review', title: 'Проверка', state: 'done' },
                        { stage: 'decision', title: 'Решение', state: 'current' },
                        { stage: 'paperwork', title: 'Оформление', state: 'todo' },
                        { stage: 'finished', title: 'Итог', state: 'todo' }
                    ]
                    currentApplication.value.actions = ['accept_offer', 'cancel']
                    currentApplication.value.decision = {
                        outcome: 'approved', outcome_title: 'Одобрено', origin: 'auto', origin_title: 'Автоматически', decided_at: new Date().toISOString(),
                        offer: {
                            product: { slug: currentApplication.value.product.slug, name: currentApplication.value.product.name },
                            amount: currentApplication.value.amount, term_months: currentApplication.value.term_months,
                            rate: 19.5, monthly_payment: 46400, valid_until: new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString(), changes: []
                        },
                        reasons: [{ code: 'good', text: 'Хорошая кредитная история' }], hints: [], risk: null
                    }
                    saveMock()
                }
            }
        } finally { loading.value = false }
    }

    async function acceptOffer(id: string) {
        loading.value = true
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await axios.post(`${API_BASE}/applications/${id}/accept`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (id.startsWith('mock-') && USE_MOCK_FALLBACK) {
                await new Promise(r => setTimeout(r, 800))
                if (currentApplication.value) {
                    currentApplication.value.status = {
                        code: 'documents_ready', title: 'Документы готовы',
                        description: 'Кредитный договор и график платежей сформированы.',
                        next_step: 'Ознакомьтесь и подпишите документы.', stage: 'paperwork', stage_title: 'Оформление', waiting_for: 'client', is_final: false
                    }
                    currentApplication.value.progress = [
                        { stage: 'application', title: 'Заявка', state: 'done' },
                        { stage: 'review', title: 'Проверка', state: 'done' },
                        { stage: 'decision', title: 'Решение', state: 'done' },
                        { stage: 'paperwork', title: 'Оформление', state: 'current' },
                        { stage: 'finished', title: 'Итог', state: 'todo' }
                    ]
                    currentApplication.value.actions = ['sign']
                    currentApplication.value.documents = [
                        { id: 'doc-1', title: 'Кредитный договор', kind: 'loan_agreement', origin: 'bank', sha256: 'mock-hash-1' },
                        { id: 'doc-2', title: 'График платежей', kind: 'payment_schedule', origin: 'bank', sha256: 'mock-hash-2' }
                    ]
                    saveMock()
                }
            }
        } finally { loading.value = false }
    }

    async function signDocuments(id: string) {
        loading.value = true
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await axios.post(`${API_BASE}/applications/${id}/sign`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (id.startsWith('mock-') && USE_MOCK_FALLBACK) {
                await new Promise(r => setTimeout(r, 800))
                if (currentApplication.value) {
                    currentApplication.value.status = {
                        code: 'disbursed', title: 'Кредит выдан',
                        description: 'Деньги зачислены на ваш расчётный счёт.',
                        next_step: 'Кредит выдан. Следите за графиком платежей.', stage: 'finished', stage_title: 'Итог', waiting_for: 'system', is_final: true
                    }
                    currentApplication.value.progress = [
                        { stage: 'application', title: 'Заявка', state: 'done' },
                        { stage: 'review', title: 'Проверка', state: 'done' },
                        { stage: 'decision', title: 'Решение', state: 'done' },
                        { stage: 'paperwork', title: 'Оформление', state: 'done' },
                        { stage: 'finished', title: 'Итог', state: 'done' }
                    ]
                    currentApplication.value.actions = []
                    saveMock()
                }
            }
        } finally { loading.value = false }
    }

    async function takeApplication(id: string) {
        loading.value = true
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await axios.post(`${API_BASE}/bank/applications/${id}/take`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (id.startsWith('mock-') && USE_MOCK_FALLBACK) {
                await new Promise(r => setTimeout(r, 600))
                if (currentApplication.value) {
                    currentApplication.value.status = {
                        code: 'manual_review', title: 'В работе', description: 'Вы взяли заявку в работу.', next_step: 'Изучите данные и примите решение.', stage: 'review', stage_title: 'Проверка', waiting_for: 'bank', is_final: false
                    }
                    currentApplication.value.actions = ['approve', 'approve_with_changes', 'reject', 'request_info']
                }
            } else {
                error.value = 'Ошибка при взятии заявки'
            }
        } finally {
            loading.value = false
        }
    }

    async function makeDecision(id: string, decisionData: any) {
        loading.value = true
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await axios.post(`${API_BASE}/bank/applications/${id}/decision`, decisionData, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (id.startsWith('mock-') && USE_MOCK_FALLBACK) {
                await new Promise(r => setTimeout(r, 800))
                if (currentApplication.value) {
                    currentApplication.value.status = {
                        code: decisionData.outcome === 'reject' ? 'rejected' : 'pre_approved',
                        title: decisionData.outcome === 'reject' ? 'Отказ' : 'Одобрено менеджером',
                        description: decisionData.comment,
                        next_step: 'Клиент увидит решение.',
                        stage: 'decision', stage_title: 'Решение', waiting_for: 'client', is_final: false
                    }
                    currentApplication.value.actions = []

                    currentApplication.value.progress = [
                        { stage: 'application', title: 'Заявка', state: 'done' },
                        { stage: 'review', title: 'Проверка', state: 'done' },
                        { stage: 'decision', title: 'Решение', state: 'done' },
                        { stage: 'paperwork', title: 'Оформление', state: decisionData.outcome === 'reject' ? 'skipped' : 'current' },
                        { stage: 'finished', title: 'Итог', state: 'todo' }
                    ]
                }
            } else {
                error.value = 'Ошибка при сохранении решения'
            }
        } finally {
            loading.value = false
        }
    }

    async function deleteDocument(appId: string, docId: string) {
        try {
            await axios.delete(`${API_BASE}/applications/${appId}/documents/${docId}`)
            if (currentApplication.value) {
                currentApplication.value.documents = currentApplication.value.documents.filter((d: any) => d.id !== docId)
            }
        } catch (err) {
            if (appId.startsWith('mock-')) {
                if (currentApplication.value) {
                    currentApplication.value.documents = currentApplication.value.documents.filter((d: any) => d.id !== docId)
                }
            }
        }
    }

    return { currentApplication, managerQueue, etag, loading, error, createApplication, fetchApplication, submitApplication, acceptOffer, signDocuments, takeApplication, makeDecision, deleteDocument }
})

function generateMockApplication(payload: any) {
    const id = 'mock-' + Math.random().toString(36).substring(2, 10)
    return {
        id, number: `K-${new Date().getFullYear()}-${Math.floor(Math.random() * 9000 + 1000)}`,
        company_name: 'ООО «Тестовая компания»',
        status: { code: 'draft', title: 'Черновик', description: 'Заявка создана. Проверьте данные.', next_step: 'Отправьте в банк.', stage: 'application', stage_title: 'Заявка', waiting_for: 'client', is_final: false },
        product: { slug: payload.product_slug, name: 'Оборотный кредит' },
        amount: payload.amount, term_months: payload.term_months, purpose: payload.purpose, purpose_title: 'Пополнение оборотных средств', has_collateral: payload.has_collateral,
        created_at: new Date().toISOString(), progress: [
            { stage: 'application', title: 'Заявка', state: 'current' }, { stage: 'review', title: 'Проверка', state: 'todo' },
            { stage: 'decision', title: 'Решение', state: 'todo' }, { stage: 'paperwork', title: 'Оформление', state: 'todo' }, { stage: 'finished', title: 'Итог', state: 'todo' }
        ], actions: ['submit', 'cancel'], checklist: { ready: true, issues: [] },
        decision: null, documents: []
    }
}

function generateManagerMockApplication(id: string) {
    const queueData: Record<string, any> = {
        'mock-1': { number: 'K-2026-1111', company: 'ООО «Вектор Логистик»', amount: 6000000, term: 18 },
        'mock-2': { number: 'K-2026-2222', company: 'ООО «Мотор Сервис»', amount: 9000000, term: 24 },
        'mock-3': { number: 'K-2026-3333', company: 'ИП Соколова', amount: 2000000, term: 24 },
    }

    const data = queueData[id] || { number: 'K-2026-0000', company: 'Неизвестная компания', amount: 1000000, term: 12 }

    return {
        id,
        number: data.number,
        company_name: data.company,
        amount: data.amount,
        term_months: data.term,
        created_at: new Date().toISOString(),
        purpose_title: 'Пополнение оборотных средств',
        has_collateral: false,
        status: { code: 'manual_review', title: 'У менеджера', description: 'Требуется ручная проверка.', next_step: 'Изучите данные и примите решение.', stage: 'review', stage_title: 'Проверка', waiting_for: 'bank', is_final: false },
        actions: ['take'],
        progress: [
            { stage: 'application', title: 'Заявка', state: 'done' },
            { stage: 'review', title: 'Проверка', state: 'current' },
            { stage: 'decision', title: 'Решение', state: 'todo' },
            { stage: 'paperwork', title: 'Оформление', state: 'todo' },
            { stage: 'finished', title: 'Итог', state: 'todo' }
        ]
    }
}