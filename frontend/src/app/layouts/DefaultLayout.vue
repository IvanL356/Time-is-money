<template>
    <div class="layout">
        <header class="layout__header">
            <div class="layout__inner">
                <div class="layout__brand">
                    <span class="layout__mark" aria-hidden="true">А</span>
                    <span class="layout__name">Альфа<span>Бизнес</span></span>
                </div>

                <nav class="layout__tabs" role="tablist">
                    <RouterLink :to="{ name: 'cabinet.dashboard' }" class="layout__tab"
                        :class="{ 'layout__tab--active': isCabinet }">
                        Деловой кабинет
                    </RouterLink>
                    <RouterLink :to="{ name: 'assistant' }" class="layout__tab"
                        :class="{ 'layout__tab--active': isAssistant }">
                        Кредитный ассистент
                    </RouterLink>
                </nav>
            </div>
        </header>

        <main class="layout__main">
            <RouterView />
        </main>
    </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'

const route = useRoute()
const isCabinet = computed(() => route.path.startsWith('/cabinet'))
const isAssistant = computed(() => route.path.startsWith('/assistant'))
</script>

<style scoped lang="scss">
.layout {
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

.layout__header {
    border-bottom: 1px solid var(--color-border, #e6e8ec);
    background: var(--color-bg, #fff);
    position: sticky;
    top: 0;
    z-index: 10;
}

.layout__inner {
    max-width: 1280px;
    margin: 0 auto;
    padding: 0 24px;
    height: 68px;
    display: flex;
    align-items: center;
    gap: 32px;
}

.layout__brand {
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 700;
}

.layout__mark {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    background: var(--color-accent, #ef3124);
    color: #fff;
    display: grid;
    place-items: center;
    font-weight: 700;
}

.layout__name span {
    color: var(--color-ink-muted, #6b6d72);
    margin-left: 4px;
    font-weight: 500;
}

.layout__tabs {
    display: flex;
    gap: 4px;
}

.layout__tab {
    padding: 8px 14px;
    border-radius: 999px;
    color: var(--color-ink-muted, #6b6d72);
    text-decoration: none;
    font-size: 14px;
    font-weight: 500;
    transition: background 0.15s ease, color 0.15s ease;
}

.layout__tab:hover {
    color: var(--color-ink, #18191b);
}

.layout__tab--active {
    background: var(--color-ink, #18191b);
    color: #fff;
}

.layout__main {
    flex: 1;
}
</style>