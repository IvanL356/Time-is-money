import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

export interface AuthUser {
    email: string
    name: string
}

export const useAuthStore = defineStore('auth', () => {
    const user = ref<AuthUser | null>(null)
    const loading = ref(false)

    const isAuthenticated = computed(() => !!user.value)

    async function login(email: string, _password: string): Promise<void> {
        loading.value = true
        try {
            await new Promise((r) => setTimeout(r, 500))
            user.value = { email, name: email.split('@')[0] ?? email }
        } finally {
            loading.value = false
        }
    }

    function logout(): void {
        user.value = null
    }

    return { user, loading, isAuthenticated, login, logout }
})