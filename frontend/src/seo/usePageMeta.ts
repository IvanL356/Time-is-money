import { useHead } from '@unhead/vue'
import { useRoute } from 'vue-router'
import {
    DEFAULT_DESCRIPTION,
    DEFAULT_LANG,
    DEFAULT_LOCALE,
    DEFAULT_OG_IMAGE,
    PUBLIC_URL,
    SITE_NAME,
} from './config'

export interface PageMeta {
    title?: string
    description?: string
    path?: string
    ogImage?: string
    noindex?: boolean
    type?: 'website' | 'article' | 'product'
}

export function usePageMeta(meta: PageMeta = {}): void {
    const route = useRoute()

    const fullTitle = meta.title ? `${meta.title} — ${SITE_NAME}` : SITE_NAME
    const description = meta.description ?? DEFAULT_DESCRIPTION
    const path = meta.path ?? route.path
    const canonical = `${PUBLIC_URL}${path}`
    const ogImage = meta.ogImage ?? DEFAULT_OG_IMAGE
    const ogType = meta.type ?? 'website'
    const isDev = import.meta.env.DEV
    const robots = meta.noindex || isDev ? 'noindex, nofollow' : 'index, follow'

    useHead({
        title: fullTitle,
        link: [{ rel: 'canonical', href: canonical }],
        meta: [
            { name: 'description', content: description },
            { name: 'robots', content: robots },

            { property: 'og:type', content: ogType },
            { property: 'og:site_name', content: SITE_NAME },
            { property: 'og:title', content: fullTitle },
            { property: 'og:description', content: description },
            { property: 'og:url', content: canonical },
            { property: 'og:image', content: ogImage },
            { property: 'og:image:width', content: '1200' },
            { property: 'og:image:height', content: '630' },
            { property: 'og:locale', content: DEFAULT_LOCALE },

            { name: 'twitter:card', content: 'summary_large_image' },
            { name: 'twitter:title', content: fullTitle },
            { name: 'twitter:description', content: description },
            { name: 'twitter:image', content: ogImage },
        ],
        htmlAttrs: { lang: DEFAULT_LANG },
    })
}