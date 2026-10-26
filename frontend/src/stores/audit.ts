import { ref } from 'vue'
import { defineStore } from 'pinia'
import { http } from '@/api/http'

export const useAuditStore = defineStore('audit', () => {
    const records = ref<any[]>([])
    const verifyResult = ref<any | null>(null)
    const rules = ref<any[]>([])

    const loading = ref(false)
    const verifying = ref(false)

    async function fetchAudit() {
        loading.value = true
        try {
            const { data } = await http.get('/bank/audit')
            records.value = data
        } catch (err) {
            console.error('Ошибка загрузки журнала', err)
        } finally {
            loading.value = false
        }
    }

    async function verifyChain() {
        verifying.value = true
        verifyResult.value = null
        try {
            const { data } = await http.get('/bank/audit/verify')
            verifyResult.value = data
        } catch (err) {
            console.error('Ошибка проверки целостности', err)
        } finally {
            verifying.value = false
        }
    }

    async function fetchRules() {
        loading.value = true
        try {
            const { data } = await http.get('/bank/rules')
            rules.value = data
        } catch (err) {
            console.error('Ошибка загрузки правил', err)
        } finally {
            loading.value = false
        }
    }

    return { records, verifyResult, rules, loading, verifying, fetchAudit, verifyChain, fetchRules }
})