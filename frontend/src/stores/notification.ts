import { ref } from 'vue'
import { defineStore } from 'pinia'
import { http } from '@/api/http'

export interface Notification {
    id: string
    title: string
    body: string
    created_at: string
    read_at: string | null
    kind: string
    application_id?: string | null
}

export const useNotificationStore = defineStore('notification', () => {
    const items = ref<Notification[]>([])
    const unreadCount = ref(0)
    const loading = ref(false)

    async function fetchNotifications() {
        loading.value = true
        try {
            const { data } = await http.get('/notifications')
            items.value = data.items
            unreadCount.value = data.unread_count
        } catch (err) {
            console.error('Ошибка загрузки уведомлений', err)
        } finally {
            loading.value = false
        }
    }

    async function markAsRead(id: string) {
        const item = items.value.find(i => i.id === id)
        if (item && !item.read_at) {
            try {
                await http.post(`/notifications/${id}/read`)
                item.read_at = new Date().toISOString()
                unreadCount.value = Math.max(0, unreadCount.value - 1)
            } catch (err) {
                console.error('Ошибка отметки уведомления', err)
            }
        }
    }

    async function markAllAsRead() {
        try {
            await http.post('/notifications/read-all')
            items.value.forEach(i => i.read_at = i.read_at || new Date().toISOString())
            unreadCount.value = 0
        } catch (err) {
            console.error('Ошибка отметки всех уведомлений', err)
        }
    }

    return { items, unreadCount, loading, fetchNotifications, markAsRead, markAllAsRead }
})