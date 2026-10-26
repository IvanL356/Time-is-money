import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { http } from '@/api/http'
import type { components } from '@/types/api'

type UserRead = components['schemas']['UserRead']

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserRead | null>(null)
  const token = ref<string | null>(localStorage.getItem('access_token'))
  const loading = ref(false)

  const isAuthenticated = computed(() => !!token.value && !!user.value)
  const role = computed(() => user.value?.role || null)

  async function login(email: string, password: string): Promise<void> {
    loading.value = true
    try {
      const params = new URLSearchParams()
      params.append('username', email)
      params.append('password', password)

      const { data } = await http.post<{ access_token: string }>('/auth/login', params, {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      })

      token.value = data.access_token
      localStorage.setItem('access_token', data.access_token)

      await fetchUser()
    } catch (error) {
      logout()
      throw error
    } finally {
      loading.value = false
    }
  }

  async function fetchUser(): Promise<void> {
    if (!token.value) return
    try {
      const { data } = await http.get<UserRead>('/auth/me')
      user.value = data
    } catch (error) {
      logout()
      throw error
    }
  }

  function logout(): void {
    user.value = null
    token.value = null
    localStorage.removeItem('access_token')
  }

  return { user, token, loading, isAuthenticated, role, login, fetchUser, logout }
})