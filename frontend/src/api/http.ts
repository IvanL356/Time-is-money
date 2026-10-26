import axios, { AxiosError } from 'axios'

const API_BASE = import.meta.env.VITE_API_URL || '/api'

export const http = axios.create({
    baseURL: API_BASE,
    headers: {
        Accept: 'application/json',
    },
})

http.interceptors.request.use((config) => {
    const token = localStorage.getItem('access_token')
    if (token && config.headers) {
        config.headers.Authorization = `Bearer ${token}`
    }

    if (['post', 'put', 'patch', 'delete'].includes(config.method?.toLowerCase() || '')) {
        config.headers['Idempotency-Key'] = crypto.randomUUID()
    }

    return config
})

http.interceptors.response.use(
    (response) => response,
    (error: AxiosError) => {
        if (error.response?.status === 401) {
            localStorage.removeItem('access_token')
            if (!window.location.pathname.includes('/login')) {
                window.location.href = '/'
            }
        }
        return Promise.reject(error)
    }
)