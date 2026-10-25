import { ref } from 'vue'
import { defineStore } from 'pinia'
import axios from 'axios'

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

const API_BASE = import.meta.env.VITE_API_URL || '/api'
const CACHE_TTL = 5 * 60 * 1000

const cache = new Map<string, { data: Finances; timestamp: number }>()

export const useFinancesStore = defineStore('finances', () => {
    const finances = ref<Finances | null>(null)
    const loading = ref(false)

    async function fetchFinances(companyRef: string, force = false): Promise<void> {
        const cached = cache.get(companyRef)
        const now = Date.now()

        if (!force && cached && (now - cached.timestamp < CACHE_TTL)) {
            finances.value = cached.data
            return
        }

        loading.value = true
        try {
            const { data } = await axios.get<Finances>(`${API_BASE}/companies/${companyRef}/finances`)
            finances.value = data

            cache.set(companyRef, { data, timestamp: now })
        } catch (error) {
            console.error('Ошибка загрузки финансов', error)
            if (cached) finances.value = cached.data
            else finances.value = null
        } finally {
            loading.value = false
        }
    }

    return { finances, loading, fetchFinances }
})