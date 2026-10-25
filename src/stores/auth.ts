import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

interface User {
  id: string
  email: string
  full_name: string
  role: 'client' | 'manager' | 'analyst'
}

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const token = ref<string | null>(localStorage.getItem('access_token'))
  const loading = ref(false)

  const savedUser = localStorage.getItem('mock-user')
  if (savedUser) user.value = JSON.parse(savedUser)

  const isAuthenticated = computed(() => !!token.value && !!user.value)
  const role = computed(() => user.value?.role || null)

  async function login(email: string, _password: string): Promise<void> {
    loading.value = true
    try {
      await new Promise((r) => setTimeout(r, 500))

      let mockRole: 'client' | 'manager' | 'analyst' = 'client'
      if (email.includes('manager')) mockRole = 'manager'
      if (email.includes('analyst')) mockRole = 'analyst'

      const newToken = 'mock-jwt-token-' + Date.now()
      token.value = newToken
      localStorage.setItem('access_token', newToken)

      const newUser: User = {
        id: 'mock-user-1',
        email: email,
        full_name: mockRole === 'manager' ? 'Менеджер' : mockRole === 'analyst' ? 'Аналитик' : 'Клиент',
        role: mockRole,
      }
      user.value = newUser
      localStorage.setItem('mock-user', JSON.stringify(newUser))
    } finally {
      loading.value = false
    }
  }

  async function fetchUser(): Promise<void> {
  }

  function logout(): void {
    user.value = null
    token.value = null
    localStorage.removeItem('access_token')
    localStorage.removeItem('mock-user')
  }

  return { user, token, loading, isAuthenticated, role, login, fetchUser, logout }
})