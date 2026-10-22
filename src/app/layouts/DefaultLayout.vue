<template>
    <div class="layout">
        <header class="layout__header">
            <div class="layout__inner">
                <RouterLink :to="{ name: 'cabinet.dashboard' }" class="layout__brand">
                    <span class="layout__mark" aria-hidden="true">А</span>
                    <span class="layout__name">Альфа<span>Бизнес</span></span>
                </RouterLink>

                <nav class="layout__tabs" role="tablist">
                    <RouterLink :to="{ name: 'cabinet.dashboard' }" class="layout__tab"
                        active-class="layout__tab--active" @mouseenter="prefetchDashboard" @focus="prefetchDashboard">
                        Сводка
                    </RouterLink>
                    <RouterLink :to="{ name: 'cabinet.products' }" class="layout__tab"
                        active-class="layout__tab--active" @mouseenter="prefetchProducts" @focus="prefetchProducts">
                        Продукты и калькулятор
                    </RouterLink>
                </nav>

                <div class="layout__controls">
                    <label class="layout__select">
                        <span class="layout__select-label">Компания</span>
                        <select :value="selectedProfileId"
                            @change="onProfileChange(($event.target as HTMLSelectElement).value as ProfileId)">
                            <option v-for="(p, key) in PROFILES" :key="key" :value="key">{{ p.name }}</option>
                        </select>
                    </label>

                    <button type="button" class="layout__icon-btn" :aria-label="isDark ? 'Светлая тема' : 'Тёмная тема'"
                        @click="themeStore.toggle()">
                        <i :class="isDark ? 'fa-solid fa-sun' : 'fa-solid fa-moon'" aria-hidden="true" />
                    </button>

                    <template v-if="authUser">
                        <span class="layout__user" :title="authUser.email">{{ authUser.email }}</span>
                        <button type="button" class="layout__icon-btn" aria-label="Выйти" @click="authStore.logout()">
                            <i class="fa-solid fa-arrow-right-from-bracket" aria-hidden="true" />
                        </button>
                    </template>

                    <button v-else type="button" class="btn btn--sm layout__login-btn" @click="loginOpen = true">
                        Войти
                    </button>
                </div>
            </div>
        </header>

        <main class="layout__main">
            <RouterView />
        </main>

        <LoginModal :open="loginOpen" @close="loginOpen = false" />
    </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { storeToRefs } from 'pinia'
import { useCabinetStore } from '@/stores/cabinet'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { PROFILES } from '@/data/profiles'
import type { ProfileId } from '@/types/company'
import LoginModal from '@/features/auth/LoginModal.vue'

const cabinet = useCabinetStore()
const { selectedProfileId } = storeToRefs(cabinet)

const themeStore = useThemeStore()
const { theme } = storeToRefs(themeStore)
const isDark = computed(() => theme.value === 'dark')

const authStore = useAuthStore()
const { user: authUser } = storeToRefs(authStore)

const prefetchDashboard = () => {
    void import('@/pages/cabinet/views/DashboardView.vue')
}
const prefetchProducts = () => {
    void import('@/pages/cabinet/views/ProductsView.vue')
}

const loginOpen = ref(false)

function onProfileChange(id: ProfileId): void {
    cabinet.setProfile(id)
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
    -webkit-backdrop-filter: blur(20px) saturate(180%);
    position: sticky;
    top: 0;
    z-index: 100;
    transition:
        background-color 0.2s ease,
        border-color 0.2s ease;
}

.layout__inner {
    max-width: 1360px;
    margin: 0 auto;
    padding: 0 24px;
    height: 68px;
    display: flex;
    align-items: center;
    gap: 20px;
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
    transition:
        background-color 0.15s ease,
        color 0.15s ease;

    &:hover {
        color: var(--color-ink);
    }

    &--active {
        background: var(--color-ink);
        color: var(--color-bg-surface);
    }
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

    &-label {
        font-size: 11px;
        color: var(--color-ink-soft);
        font-weight: 500;
    }

    select {
        border: 1px solid var(--color-line);
        background: var(--color-bg-surface);
        color: var(--color-ink);
        border-radius: 8px;
        padding: 7px 10px;
        font-size: 12px;
        max-width: 160px;
        cursor: pointer;
        transition: border-color 0.15s ease;
    }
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
    transition:
        background-color 0.15s ease,
        border-color 0.15s ease;

    &:hover {
        background: var(--color-bg-muted);
    }
}

.layout__user {
    font-size: 12px;
    color: var(--color-ink-soft);
    max-width: 140px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.layout__login-btn {
    height: 36px;
}

.layout__main {
    flex: 1;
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