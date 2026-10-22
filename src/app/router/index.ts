import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import DefaultLayout from '@/app/layouts/DefaultLayout.vue'

const DashboardView = () => import('@/pages/cabinet/views/DashboardView.vue')
const ProductsView = () => import('@/pages/cabinet/views/ProductsView.vue')
const NotFoundPage = () => import('@/pages/not-found/NotFoundPage.vue')

const routes: RouteRecordRaw[] = [
    {
        path: '/',
        component: DefaultLayout,
        children: [
            { path: '', redirect: { name: 'cabinet.dashboard' } },
            {
                path: 'cabinet',
                children: [
                    { path: '', redirect: { name: 'cabinet.dashboard' } },
                    {
                        path: 'dashboard',
                        name: 'cabinet.dashboard',
                        component: DashboardView,
                    },
                    {
                        path: 'products',
                        name: 'cabinet.products',
                        component: ProductsView,
                    },
                ],
            },
        ],
    },
    {
        path: '/:pathMatch(.*)*',
        name: 'not-found',
        component: NotFoundPage,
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

export function prefetchRoutes(): void {
    const loaders = [DashboardView, ProductsView]

    const idle =
        typeof window !== 'undefined' && 'requestIdleCallback' in window
            ? window.requestIdleCallback
            : (cb: () => void) => window.setTimeout(cb, 200)

    idle(() => {
        loaders.forEach((loader) => {
            loader().catch(() => {
                /**/
            })
        })
    })
}