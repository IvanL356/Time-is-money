import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { PROFILES, SPHERES } from '@/data/profiles'
import { analyzeProfile, buildCreditOffers } from '@/lib/calculations'
import type { ProfileId, SphereId, StrategyId } from '@/types/company'

export const useCabinetStore = defineStore('cabinet', () => {
    const selectedProfileId = ref<ProfileId>('cafe')
    const selectedStrategy = ref<StrategyId | null>(null)
    const selectedSphereId = ref<SphereId>(PROFILES.cafe.sphere)

    const profile = computed(() => PROFILES[selectedProfileId.value])
    const analysis = computed(() => analyzeProfile(profile.value))
    const offers = computed(() => buildCreditOffers(analysis.value))

    const recommendedStrategy = computed<StrategyId>(() => analysis.value.recommendedStrategy)
    const effectiveStrategy = computed<StrategyId>(
        () => selectedStrategy.value ?? analysis.value.recommendedStrategy,
    )
    const sphereLabel = computed(() => SPHERES[selectedSphereId.value])

    function setProfile(id: ProfileId): void {
        selectedProfileId.value = id
        selectedStrategy.value = null
        selectedSphereId.value = PROFILES[id].sphere
    }

    function setStrategy(id: StrategyId): void {
        selectedStrategy.value = id
    }

    function setSphere(id: SphereId): void {
        selectedSphereId.value = id
    }

    return {
        selectedProfileId,
        selectedStrategy,
        selectedSphereId,
        profile,
        analysis,
        offers,
        recommendedStrategy,
        effectiveStrategy,
        sphereLabel,
        setProfile,
        setStrategy,
        setSphere,
    }
})