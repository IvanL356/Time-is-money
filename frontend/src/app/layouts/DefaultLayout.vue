<template>
    <div class="layout">
        <header class="layout__header">
            <div class="layout__inner">
                <RouterLink :to="homeRoute" class="layout__brand">
                    <span class="layout__mark" aria-hidden="true">А</span>
                    <span class="layout__name">Альфа<span>Бизнес</span></span>
                </RouterLink>

                <nav class="layout__tabs" role="tablist" v-if="authUser">
                    <template v-if="authUser.role === 'client'">
                        <RouterLink :to="{ name: 'client.dashboard' }" class="layout__tab"
                            active-class="layout__tab--active">Сводка</RouterLink>
                        <RouterLink :to="{ name: 'client.products' }" class="layout__tab"
                            active-class="layout__tab--active">Продукты и калькулятор</RouterLink>
                    </template>

                    <template v-else-if="authUser.role === 'manager'">
                        <RouterLink :to="{ name: 'manager.queue' }" class="layout__tab"
                            active-class="layout__tab--active">Очередь заявок</RouterLink>
                        <RouterLink :to="{ name: 'manager.rules' }" class="layout__tab"
                            active-class="layout__tab--active">Правила</RouterLink>
                    </template>

                    <template v-else-if="authUser.role === 'analyst'">
                        <RouterLink :to="{ name: 'analyst.audit' }" class="layout__tab"
                            active-class="layout__tab--active">Журнал аудита</RouterLink>
                        <RouterLink :to="{ name: 'analyst.rules' }" class="layout__tab"
                            active-class="layout__tab--active">Правила</RouterLink>
                    </template>
                </nav>

                <div class="layout__controls">
                    <label class="layout__select" v-if="authUser?.role === 'client' && companies.length > 0">
                        <span class="layout__select-label">Компания</span>
                        <select :value="currentCompany?.id"
                            @change="onCompanyChange(($event.target as HTMLSelectElement).value)">
                            <option v-for="c in companies" :key="c.id" :value="c.id">{{ c.name }}</option>
                        </select>
                    </label>

                    <div class="notifications-wrapper" v-if="authUser">
                        <button class="layout__icon-btn" @click.stop="toggleNotifications" aria-label="Уведомления">
                            <i class="fa-regular fa-bell" aria-hidden="true" />
                            <span v-if="notifications.unreadCount > 0" class="notifications-badge">{{
                                notifications.unreadCount
                            }}</span>
                        </button>

                        <div v-if="showNotifications" class="notifications-dropdown" @click.stop>
                            <div class="notifications-head">
                                <span>Уведомления</span>
                                <button v-if="notifications.unreadCount > 0" @click="notifications.markAllAsRead"
                                    class="mark-all">Прочитать все</button>
                            </div>
                            <div class="notifications-list">
                                <div v-for="n in notifications.items" :key="n.id" class="notification-item"
                                    :class="{ 'is-unread': !n.read_at, 'is-action': n.kind === 'action_required' }"
                                    @click="handleNotificationClick(n)">
                                    <div class="notification-title">
                                        <i v-if="n.kind === 'action_required'" class="fa-solid fa-triangle-exclamation"
                                            style="color: var(--color-warn);" />
                                        <i v-else class="fa-solid fa-circle-info"
                                            style="color: var(--color-ink-soft);" />
                                        {{ n.title }}
                                    </div>
                                    <div class="notification-body">{{ n.body }}</div>
                                    <div class="notification-time">{{ formatDateTime(n.created_at) }}</div>
                                </div>
                                <div v-if="notifications.items.length === 0" class="notification-empty">
                                    Нет уведомлений
                                </div>
                            </div>
                        </div>
                    </div>

                    <button type="button" class="layout__icon-btn" :aria-label="isDark ? 'Светлая тема' : 'Тёмная тема'"
                        @click="themeStore.toggle()">
                        <i :class="isDark ? 'fa-solid fa-sun' : 'fa-solid fa-moon'" aria-hidden="true" />
                    </button>

                    <template v-if="authUser">
                        <span class="layout__user" :title="authUser.email">{{ authUser.full_name }}</span>
                        <button type="button" class="layout__icon-btn" aria-label="Выйти" @click="onLogout">
                            <i class="fa-solid fa-arrow-right-from-bracket" aria-hidden="true" />
                        </button>
                    </template>
                </div>
            </div>
        </header>

        <div v-if="showNotifications" class="notifications-backdrop" @click="showNotifications = false"></div>

        <main class="layout__main">
            <RouterView />
        </main>
    </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, onBeforeUnmount, onUnmounted } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { useCompanyStore } from '@/stores/company'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { useNotificationStore } from '@/stores/notification'
import { formatDateTime } from '@/lib/format'

const router = useRouter()
const companyStore = useCompanyStore()
const { companies, currentCompany } = storeToRefs(companyStore)

const themeStore = useThemeStore()
const { theme } = storeToRefs(themeStore)
const isDark = computed(() => theme.value === 'dark')

const authStore = useAuthStore()
const { user: authUser } = storeToRefs(authStore)

const notifications = useNotificationStore()
const showNotifications = ref(false)
let notifyInterval: ReturnType<typeof setInterval> | null = null

const homeRoute = computed(() => {
    if (authUser.value?.role === 'manager') return { name: 'manager.queue' }
    if (authUser.value?.role === 'analyst') return { name: 'analyst.audit' }
    return { name: 'client.dashboard' }
})

onMounted(() => {
    if (authUser.value) {
        notifications.fetchNotifications()
        notifyInterval = setInterval(() => notifications.fetchNotifications(), 30000)
    }
})

onUnmounted(() => {
    if (notifyInterval) clearInterval(notifyInterval)
})

function onCompanyChange(id: string): void {
    companyStore.selectCompany(id)
}

function onLogout(): void {
    authStore.logout()
    router.push({ name: 'login' })
}

function toggleNotifications() {
    showNotifications.value = !showNotifications.value
}

async function handleNotificationClick(notification: any) {
    if (!notification.read_at) {
        await notifications.markAsRead(notification.id)
    }
    showNotifications.value = false
    if (notification.application_id) {
        router.push({ name: 'client.application', params: { id: notification.application_id } })
    }
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.layout {
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

.layout__header {
    border-bottom: 1px solid var(--color-line);
    background: var(--color-hdr);
    backdrop-filter: blur(20px) saturate(180%);
    position: sticky;
    top: 0;
    z-index: 100;
    transition: background-color 0.2s ease, border-color 0.2s ease;
}

.layout__inner {
    max-width: 1360px;
    margin: 0 auto;
    padding: 0 24px;
    height: 68px;
    display: flex;
    align-items: center;
    gap: 20px;
    position: relative;
}

.layout__brand {
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 700;
    color: var(--color-ink);
    text-decoration: none;
    flex-shrink: 0;
}

.layout__mark {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    background: var(--color-accent);
    color: #fff;
    display: grid;
    place-items: center;
    font-weight: 700;
}

.layout__name span {
    color: var(--color-ink-soft);
    margin-left: 4px;
    font-weight: 500;
}

.layout__tabs {
    display: flex;
    gap: 4px;
    flex-shrink: 0;
}

.layout__tab {
    padding: 8px 14px;
    border-radius: 999px;
    color: var(--color-ink-soft);
    text-decoration: none;
    font-size: 14px;
    font-weight: 500;
    white-space: nowrap;
    transition: background-color 0.15s ease, color 0.15s ease;
}

.layout__tab:hover {
    color: var(--color-ink);
}

.layout__tab--active {
    background: var(--color-ink);
    color: var(--color-bg-surface);
}

.layout__controls {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-left: auto;
}

.layout__select {
    display: flex;
    align-items: center;
    gap: 6px;
}

.layout__select-label {
    font-size: 11px;
    color: var(--color-ink-soft);
    font-weight: 500;
}

.layout__select select {
    border: 1px solid var(--color-line);
    background: var(--color-bg-surface);
    color: var(--color-ink);
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 12px;
    max-width: 200px;
    cursor: pointer;
    transition: border-color 0.15s ease;
}

.layout__icon-btn {
    width: 36px;
    height: 36px;
    border-radius: 8px;
    border: 1px solid var(--color-line);
    background: var(--color-bg-surface);
    color: var(--color-ink);
    display: grid;
    place-items: center;
    cursor: pointer;
    font-size: 14px;
    transition: background-color 0.15s ease;
    position: relative;
}

.layout__icon-btn:hover {
    background: var(--color-bg-muted);
}

.layout__user {
    font-size: 12px;
    color: var(--color-ink-soft);
    max-width: 140px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.layout__main {
    flex: 1;
}

.notifications-wrapper {
    position: relative;
}

.notifications-badge {
    position: absolute;
    top: -8px;
    right: -8px;
    background: var(--color-accent);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    display: grid;
    place-items: center;
    border: 2px solid var(--color-bg-surface);
}

.notifications-backdrop {
    position: fixed;
    inset: 0;
    z-index: 90;
}

.notifications-dropdown {
    position: absolute;
    top: calc(100% + 8px);
    right: 0;
    width: 320px;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-md);
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.1);
    z-index: 100;
    overflow: hidden;
}

.notifications-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-line);
    font-size: 13px;
    font-weight: 600;
}

.mark-all {
    background: none;
    border: none;
    color: var(--color-accent);
    font-size: 11px;
    cursor: pointer;
    font-weight: 500;
}

.notifications-list {
    max-height: 300px;
    overflow-y: auto;
}

.notification-item {
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-line);
    cursor: pointer;
    transition: background 0.2s;
    display: flex;
    flex-direction: column;
    gap: 4px;

    &:hover {
        background: var(--color-bg-muted);
    }

    &.is-unread {
        background: var(--color-accent-soft);

        .notification-title {
            font-weight: 700;
        }
    }
}

.notification-item:last-child {
    border-bottom: none;
}

.notification-item:hover {
    background: var(--color-bg-muted);
}

.notification-item.is-unread {
    background: var(--color-accent-soft);
    border-left: 3px solid var(--color-accent);
}

.notification-title {
    font-size: 13px;
    display: flex;
    align-items: center;
    gap: 6px;
    line-height: 1.3;
}

.notification-body {
    font-size: 12px;
    color: var(--color-ink-soft);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}

.notification-time {
    font-size: 10px;
    color: var(--color-ink-soft);
    margin-top: 2px;
}

.notification-empty {
    padding: 20px;
    text-align: center;
    font-size: 13px;
    color: var(--color-ink-soft);
}

.text-warn {
    color: var(--color-warn);
}

.text-muted {
    color: var(--color-ink-soft);
}

@include media-md {
    .layout__inner {
        height: auto;
        flex-wrap: wrap;
        padding: 12px 16px;
        gap: 10px;
    }

    .layout__tabs {
        order: 3;
        width: 100%;
    }

    .layout__select-label {
        display: none;
    }

    .layout__select select {
        max-width: 130px;
        font-size: 11px;
    }

    .layout__user {
        display: none;
    }
}

@include media-sm {
    .layout__name span {
        display: none;
    }

    .layout__tab {
        font-size: 12px;
        padding: 6px 10px;
    }

    .layout__select select {
        max-width: 110px;
    }
}
</style>