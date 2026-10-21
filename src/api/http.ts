import axios from 'axios'

const API_BASE = import.meta.env.VITE_API_URL || '/api'

export const http = axios.create({
    baseURL: API_BASE,
    withCredentials: true,
    headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
    },
})

http.interceptors.request.use((config) => {
    if (config.method && config.method.toLowerCase() !== 'get') {
        const token = document.cookie
            .split('; ')
            .find((row) => row.startsWith('csrf_token='))
            ?.split('=')[1]
        if (token) {
            config.headers['X-CSRF-Token'] = token
        }
    }
    return config
})

http.interceptors.response.use(
    (response) => response,
    (error) => {
        return Promise.reject(error)
    },
)