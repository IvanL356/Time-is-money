import { ref } from 'vue'
import { defineStore } from 'pinia'

type Theme = 'light' | 'dark'

const STORAGE_KEY = 'portal-theme'

function readStored(): Theme | null {
    try {
        const raw = localStorage.getItem(STORAGE_KEY)
        if (raw === 'light' || raw === 'dark') return raw
    } catch {
        /**/
    }
    return null
}

function getSystemTheme(): Theme {
    if (typeof window === 'undefined') return 'light'
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function readDomTheme(): Theme | null {
    if (typeof document === 'undefined') return null
    const attr = document.documentElement.getAttribute('data-theme')
    return attr === 'dark' || attr === 'light' ? attr : null
}

function applyTheme(theme: Theme): void {
    if (typeof document === 'undefined') return
    document.documentElement.setAttribute('data-theme', theme)
    const meta = document.querySelector('meta[name="theme-color"]')
    if (meta) meta.setAttribute('content', theme === 'dark' ? '#141414' : '#F5F3EE')
}

export const useThemeStore = defineStore('theme', () => {
    const initial = readDomTheme() ?? readStored() ?? getSystemTheme()
    const theme = ref<Theme>(initial)
    applyTheme(initial)

    function setTheme(next: Theme): void {
        theme.value = next
        applyTheme(next)
        try {
            localStorage.setItem(STORAGE_KEY, next)
        } catch {
            /**/
        }
    }

    function toggle(): void {
        setTheme(theme.value === 'dark' ? 'light' : 'dark')
    }

    if (typeof window !== 'undefined') {
        window.addEventListener('storage', (e) => {
            if (e.key !== STORAGE_KEY) return
            const next = (e.newValue === 'dark' ? 'dark' : 'light') as Theme
            theme.value = next
            applyTheme(next)
        })
    }

    return { theme, setTheme, toggle }
})