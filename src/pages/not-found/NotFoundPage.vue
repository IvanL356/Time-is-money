<template>
    <div style="padding: 80px 24px; text-align: center">
        <h1 style="font-size: 64px; margin: 0">404</h1>
        <p style="color: #6b6d72; margin: 12px 0 24px">Страница не найдена</p>
        <RouterLink to="/" style="color: #ef3124">← На главную</RouterLink>
    </div>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { usePageMeta } from '@/seo/usePageMeta'

usePageMeta({
    title: 'Страница не найдена',
    description: 'Запрошенная страница не найдена на Кредитном портале предпринимателя.',
    noindex: true,
})
</script>