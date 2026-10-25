import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import DefaultLayout from '@/app/layouts/DefaultLayout.vue'

const routes: RouteRecordRaw[] = [
    {
        path: '/',
        component: DefaultLayout,
        children: [
            { path: '', redirect: { name: 'cabinet.dashboard' } },
            {
                path: 'cabinet',
                component: () => import('@/pages/cabinet/CabinetPage.vue'),
                children: [
                    { path: '', redirect: { name: 'cabinet.dashboard' } },
                    {
                        path: 'dashboard',
                        name: 'cabinet.dashboard',
                        component: () => import('@/pages/cabinet/views/DashboardView.vue'),
                    },
                    {
                        path: 'products',
                        name: 'cabinet.products',
                        component: () => import('@/pages/cabinet/views/ProductsView.vue'),
                    },
                ],
            },
            {
                path: 'assistant',
                name: 'assistant',
                component: () => import('@/pages/assistant/AssistantPage.vue'),
            },
        ],
    },
    {
        path: '/:pathMatch(.*)*',
        name: 'not-found',
        component: () => import('@/pages/not-found/NotFoundPage.vue'),
    },
]

export const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes,
    scrollBehavior(to, _from, saved) {
        if (saved) return saved
        if (to.hash) return { el: to.hash, behavior: 'smooth' }
        return { top: 0 }
    },
})