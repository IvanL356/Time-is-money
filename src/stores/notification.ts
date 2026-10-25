import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface Notification {
    id: string
    title: string
    body: string
    created_at: string
    read: boolean
    application_id?: string
}

export const useNotificationStore = defineStore('notification', () => {
    const items = ref<Notification[]>([
        { id: '1', title: 'Новая заявка в очереди', body: 'ООО «Вектор Логистик» ожидает проверки.', created_at: new Date(Date.now() - 60000).toISOString(), read: false, application_id: 'mock-1' },
        { id: '2', title: 'Заявка одобрена', body: 'Ваша заявка на 5 000 000 ₽ одобрена банком.', created_at: new Date(Date.now() - 3600000).toISOString(), read: false },
        { id: '3', title: 'Документы готовы', body: 'Подпишите кредитный договор.', created_at: new Date(Date.now() - 86400000).toISOString(), read: true },
    ])

    const unreadCount = ref(2)

    function markAsRead(id: string) {
        const item = items.value.find(i => i.id === id)
        if (item && !item.read) {
            item.read = true
            unreadCount.value--
        }
    }

    function markAllAsRead() {
        items.value.forEach(i => i.read = true)
        unreadCount.value = 0
    }

    return { items, unreadCount, markAsRead, markAllAsRead }
})