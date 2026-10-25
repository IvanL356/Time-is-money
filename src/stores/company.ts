import { ref } from 'vue'
import { defineStore } from 'pinia'
import axios from 'axios'

export interface Company {
    id: string
    slug: string
    legal_form: string
    name: string
    activity: string
    business_age_months: number
}

const API_BASE = import.meta.env.VITE_API_URL || '/api'

export const useCompanyStore = defineStore('company', () => {
    const companies = ref<Company[]>([])
    const currentCompany = ref<Company | null>(null)
    const loading = ref(false)

    let fetchPromise: Promise<void> | null = null

    async function fetchCompanies(): Promise<void> {
        if (fetchPromise) return fetchPromise
        if (companies.value.length > 0) return

        loading.value = true
        fetchPromise = (async () => {
            try {
                const { data } = await axios.get<Company[]>(`${API_BASE}/companies`)
                companies.value = data
                if (data.length > 0 && !currentCompany.value) {
                    currentCompany.value = data[0]
                }
            } catch (error) {
                console.error('Ошибка загрузки компаний', error)
            } finally {
                loading.value = false
                fetchPromise = null
            }
        })()

        return fetchPromise
    }

    function selectCompany(id: string): void {
        const found = companies.value.find((c) => c.id === id)
        if (found) currentCompany.value = found
    }

    return { companies, currentCompany, loading, fetchCompanies, selectCompany }
})