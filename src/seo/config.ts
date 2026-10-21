export const SITE_NAME = 'Кредитный портал предпринимателя'
export const SITE_NAME_SHORT = 'Кредитный портал'

export const PUBLIC_URL = (import.meta.env.VITE_PUBLIC_URL || 'http://localhost:5173').replace(
    /\/$/,
    '',
)

export const DEFAULT_OG_IMAGE = `${PUBLIC_URL}/og-image.png`
export const DEFAULT_LOCALE = 'ru_RU'
export const DEFAULT_LANG = 'ru'

export const DEFAULT_DESCRIPTION = 'Финансовая сводка, кредитный калькулятор и ИИ-ассистент для малого бизнеса. Прогноз прибыли, подбор кредита и предодобренные предложения.'

export interface SitemapRoute {
    path: string
    changefreq?: 'daily' | 'weekly' | 'monthly' | 'yearly'
    priority?: number
}

export const SITEMAP_ROUTES: SitemapRoute[] = [
    { path: '/cabinet/dashboard', changefreq: 'weekly', priority: 1.0 },
    { path: '/cabinet/products', changefreq: 'weekly', priority: 0.9 },
    { path: '/assistant', changefreq: 'weekly', priority: 0.9 },
]