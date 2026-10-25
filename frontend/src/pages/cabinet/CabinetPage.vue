<template>
    <div class="cabinet">
        <nav class="cabinet__tabs">
            <RouterLink :to="{ name: 'cabinet.dashboard' }" class="cabinet__tab" active-class="cabinet__tab--active">
                Сводка
            </RouterLink>
            <RouterLink :to="{ name: 'cabinet.products' }" class="cabinet__tab" active-class="cabinet__tab--active">
                Продукты и калькулятор
            </RouterLink>
        </nav>
        <RouterView />
    </div>
</template>

<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
</script>

<style scoped lang="scss">
.cabinet {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
}

.cabinet__tabs {
    display: flex;
    gap: 8px;
    margin-bottom: 24px;
}

.cabinet__tab {
    padding: 8px 16px;
    border-radius: 999px;
    background: var(--color-bg-soft, #f5f6f8);
    color: var(--color-ink-muted, #6b6d72);
    text-decoration: none;
    font-size: 13px;
    font-weight: 600;
}

.cabinet__tab--active {
    background: var(--color-ink, #18191b);
    color: #fff;
}
</style>