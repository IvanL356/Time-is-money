import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import DefaultLayout from '@/app/layouts/DefaultLayout.vue'

const routes: RouteRecordRaw[] = [
    {
        path: '/login',
        name: 'login',
        component: () => import('@/pages/auth/LoginPage.vue'),
    },
    {
        path: '/',
        component: DefaultLayout,
        meta: { requiresAuth: true },
        children: [
            { path: '', redirect: { name: 'client.dashboard' } },
            {
                path: 'cabinet',
                meta: { role: 'client' },
                children: [
                    { path: '', redirect: { name: 'client.dashboard' } },
                    { path: 'dashboard', name: 'client.dashboard', component: () => import('@/pages/cabinet/DashboardView.vue') },
                    { path: 'products', name: 'client.products', component: () => import('@/pages/cabinet/ProductsView.vue') },
                    { path: 'applications/:id', name: 'client.application', component: () => import('@/pages/cabinet/ApplicationView.vue') },
                ],
            },
            {
                path: 'manager',
                meta: { role: 'manager' },
                children: [
                    { path: '', redirect: { name: 'manager.queue' } },
                    { path: 'queue', name: 'manager.queue', component: () => import('@/pages/manager/QueueView.vue') },
                    { path: 'queue/:id', name: 'manager.application', component: () => import('@/pages/manager/ManagerApplicationView.vue') },
                    { path: 'rules', name: 'manager.rules', component: () => import('@/pages/shared/RulesView.vue') },
                ],
            },
            {
                path: 'analyst',
                meta: { role: 'analyst' },
                children: [
                    { path: '', redirect: { name: 'analyst.audit' } },
                    { path: 'audit', name: 'analyst.audit', component: () => import('@/pages/analyst/AuditView.vue') },
                    { path: 'rules', name: 'analyst.rules', component: () => import('@/pages/shared/RulesView.vue') },
                ],
            },
        ],
    },
    { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/pages/not-found/NotFoundPage.vue') },
]

export const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes,
})

router.beforeEach(async (to) => {
    const auth = useAuthStore()

    if (auth.token && !auth.user) {
        try {
            await auth.fetchUser()
        } catch {
            auth.logout()
        }
    }

    if (to.meta.requiresAuth && !auth.isAuthenticated) {
        return { name: 'login', query: { redirect: to.fullPath } }
    }

    if (to.name === 'login' && auth.isAuthenticated) {
        return getDefaultRouteForRole(auth.role)
    }

    if (to.meta.role && to.meta.role !== auth.role) {
        return getDefaultRouteForRole(auth.role)
    }
})

function getDefaultRouteForRole(role: string | null) {
    if (role === 'manager') return { name: 'manager.queue' }
    if (role === 'analyst') return { name: 'analyst.audit' }
    return { name: 'client.dashboard' }
}