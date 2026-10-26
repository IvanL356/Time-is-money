import { ref } from 'vue'
import { defineStore } from 'pinia'
import { http } from '@/api/http'

export interface FinanceMonth {
    month: string
    revenue: number
    profit: number
    pmkm: number | null
}

export interface Finances {
    company_id: string
    months: FinanceMonth[]
    pmkm: number | null
    recommended_strategy: string | null
}

const CACHE_TTL = 5 * 60 * 1000
const cache = new Map<string, { data: Finances; timestamp: number }>()

export const useFinancesStore = defineStore('finances', () => {
    const finances = ref<Finances | null>(null)
    const loading = ref(false)
    let fetchPromise: Promise<void> | null = null

    async function fetchFinances(companyRef: string, force = false): Promise<void> {
        const cached = cache.get(companyRef)
        const now = Date.now()

        if (!force && cached && (now - cached.timestamp < CACHE_TTL)) {
            finances.value = cached.data
            return
        }

        if (fetchPromise) return fetchPromise

        loading.value = true
        fetchPromise = (async () => {
            try {
                const { data } = await http.get<Finances>(`/companies/${companyRef}/finances`)
                finances.value = data
                cache.set(companyRef, { data, timestamp: now })
            } catch (error) {
                console.error('Ошибка загрузки финансов', error)
                if (cached) finances.value = cached.data
                else finances.value = null
            } finally {
                loading.value = false
                fetchPromise = null
            }
        })()

        return fetchPromise
    }

    return { finances, loading, fetchFinances }
})