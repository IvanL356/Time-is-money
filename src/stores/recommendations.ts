import { ref } from 'vue'
import { defineStore } from 'pinia'
import axios from 'axios'

export interface RecommendationItem {
    product: {
        slug: string
        name: string
        description: string
        min_amount: number
        max_amount: number
        rate_from: number
        rate_to: number
        decision_days: number
    }
    score: number
    approval_probability: number
    estimated_rate: number
    monthly_payment: number
    total_overpayment: number
    reasons: string[]
    warnings: string[]
}

export interface RecommendationResult {
    request: {
        amount: number
        term_months: number
        purpose: string
        has_collateral: boolean
    }
    scorer: string
    items: RecommendationItem[]
    rejected: { product_id: string; name: string; reasons: string[] }[]
}

const API_BASE = import.meta.env.VITE_API_URL || '/api'

export const useRecommendationsStore = defineStore('recommendations', () => {
    const result = ref<RecommendationResult | null>(null)
    const loading = ref(false)
    const error = ref<string | null>(null)

    async function fetchRecommendations(
        companyRef: string,
        amount: number,
        term_months: number,
        purpose: string,
        has_collateral: boolean
    ): Promise<void> {
        loading.value = true
        error.value = null
        try {
            const { data } = await axios.post<RecommendationResult>(
                `${API_BASE}/companies/${companyRef}/recommendations`,
                { amount, term_months, purpose, has_collateral }
            )
            result.value = data
        } catch (err: any) {
            console.error('Ошибка подбора', err)
            error.value = err.response?.data?.detail || 'Не удалось подобрать кредит'
            result.value = null
        } finally {
            loading.value = false
        }
    }

    function reset() {
        result.value = null
        error.value = null
    }

    return { result, loading, error, fetchRecommendations, reset }
})