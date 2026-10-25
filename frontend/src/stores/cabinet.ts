import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { PROFILES } from '@/data/profiles'
import { analyzeProfile, buildCreditOffers } from '@/lib/calculations'
import type { ProfileId, StrategyId } from '@/types/company'

export const useCabinetStore = defineStore('cabinet', () => {
    const selectedProfileId = ref<ProfileId>('cafe')
    const selectedStrategy = ref<StrategyId | null>(null)

    const profile = computed(() => PROFILES[selectedProfileId.value])
    const analysis = computed(() => analyzeProfile(profile.value))
    const offers = computed(() => buildCreditOffers(analysis.value))

    const recommendedStrategy = computed<StrategyId>(() => analysis.value.recommendedStrategy)

    const effectiveStrategy = computed<StrategyId>(
        () => selectedStrategy.value ?? analysis.value.recommendedStrategy,
    )

    function setProfile(id: ProfileId): void {
        selectedProfileId.value = id
        selectedStrategy.value = null
    }

    function setStrategy(id: StrategyId): void {
        selectedStrategy.value = id
    }

    return {
        selectedProfileId,
        selectedStrategy,
        profile,
        analysis,
        offers,
        recommendedStrategy,
        effectiveStrategy,
        setProfile,
        setStrategy,
    }
})