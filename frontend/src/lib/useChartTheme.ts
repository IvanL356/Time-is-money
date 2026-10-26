import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useThemeStore } from '@/stores/theme'

export function useChartTheme() {
    const themeStore = useThemeStore()
    const { theme } = storeToRefs(themeStore)

    const isDark = computed(() => theme.value === 'dark')

    const colors = computed(() => ({
        text: isDark.value ? '#9E9A91' : '#6b6d72',
        textStrong: isDark.value ? '#F3F1ED' : '#18191b',
        textMuted: isDark.value ? '#9E9A91' : '#85888e',
        grid: isDark.value ? '#35332F' : '#eef0f2',
        tooltipBg: isDark.value ? '#2A2927' : 'var(--color-ink)',
        tooltipText: isDark.value ? '#F3F1ED' : '#ffffff',
        barRevenue: isDark.value ? '#4A4845' : '#d8dbe0',
        barProfit: isDark.value ? '#B5B0A6' : '#555c66',
        barProfitNeg: isDark.value ? '#FF7A66' : '#b91c1c',
        factLine: isDark.value ? '#F3F1ED' : '#18191b',
        forecastLine: isDark.value ? '#B5B0A6' : '#555c66',
        bandFill: isDark.value ? 'rgba(181, 176, 166, 0.12)' : 'rgba(85, 92, 102, 0.08)',
        pointBg: isDark.value ? '#1E1E1F' : '#ffffff',
    }))

    return { isDark, colors }
}