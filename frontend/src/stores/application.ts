import { ref } from 'vue'
import { defineStore } from 'pinia'
import { http } from '@/api/http'

export const useApplicationStore = defineStore('application', () => {
    const currentApplication = ref<any | null>(null)
    const etag = ref<string | null>(null)
    const loading = ref(false)
    const error = ref<string | null>(null)
    const managerQueue = ref<any[]>([])

    async function fetchQueue() {
        loading.value = true
        try {
            const { data } = await http.get('/bank/applications?assignee=any')
            managerQueue.value = data
        } catch (err) {
            console.error(err)
        } finally { loading.value = false }
    }

    async function createApplication(companyRef: string, payload: any) {
        loading.value = true
        error.value = null
        try {
            const { data } = await http.post(`/companies/${companyRef}/applications`, payload)
            currentApplication.value = data
            return data
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Не удалось создать заявку'
            throw err
        } finally { loading.value = false }
    }

    async function fetchApplication(id: string, silent = false) {
        if (!silent) loading.value = true
        if (!silent) error.value = null
        try {
            const response = await http.get(`/applications/${id}`)
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            if (!silent) error.value = 'Не удалось загрузить заявку'
        } finally {
            if (!silent) loading.value = false
        }
    }

    async function fetchBankApplication(id: string) {
        loading.value = true
        error.value = null
        try {
            const response = await http.get(`/bank/applications/${id}`)
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Не удалось загрузить заявку банка'
        } finally { loading.value = false }
    }

    async function submitApplication(id: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/applications/${id}/submit`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при отправке'
            throw err
        } finally { loading.value = false }
    }

    async function acceptOffer(id: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/applications/${id}/accept`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при принятии оффера'
        } finally { loading.value = false }
    }

    async function signDocuments(id: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/applications/${id}/sign`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при подписании'
        } finally { loading.value = false }
    }

    async function takeApplication(id: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/bank/applications/${id}/take`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при взятии заявки'
        } finally { loading.value = false }
    }

    async function makeDecision(id: string, decisionData: any) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/bank/applications/${id}/decision`, decisionData, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при сохранении решения'
            throw err
        } finally { loading.value = false }
    }

    async function uploadDocument(appId: string, file: File, kind: string = 'financial_statement') {
        loading.value = true
        error.value = null
        try {
            const formData = new FormData()
            formData.append('file', file)
            formData.append('kind', kind)
            const response = await http.post(`/applications/${appId}/documents`, formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            })
            if (currentApplication.value) {
                currentApplication.value.documents.push(response.data)
            }
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при загрузке файла'
            throw err
        } finally { loading.value = false }
    }

    async function resubmitApplication(id: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/applications/${id}/resubmit`, {}, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Ошибка при повторной отправке'
        } finally { loading.value = false }
    }

    async function cancelApplication(id: string, reason?: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/applications/${id}/cancel`, { reason }, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Не удалось отозвать заявку'
        } finally { loading.value = false }
    }

    async function deleteDocument(appId: string, docId: string) {
        error.value = null
        try {
            await http.delete(`/applications/${appId}/documents/${docId}`)
            if (currentApplication.value) {
                currentApplication.value.documents = currentApplication.value.documents.filter((d: any) => d.id !== docId)
            }
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Не удалось удалить документ'
        }
    }

    function clearError() {
        error.value = null
    }

    async function escalateApplication(id: string, comment?: string) {
        loading.value = true
        error.value = null
        try {
            const headers = etag.value ? { 'If-Match': etag.value } : {}
            const response = await http.post(`/applications/${id}/escalate`, { comment }, { headers })
            currentApplication.value = response.data
            etag.value = response.headers['etag'] || null
        } catch (err: any) {
            error.value = err.response?.data?.detail || 'Не удалось запросить пересмотр'
        } finally { loading.value = false }
    }

    return {
        currentApplication, managerQueue, etag, loading, error,
        createApplication, fetchApplication, fetchBankApplication, submitApplication, acceptOffer, signDocuments,
        takeApplication, makeDecision, uploadDocument, resubmitApplication, deleteDocument,
        cancelApplication, fetchQueue, clearError, escalateApplication
    }
})