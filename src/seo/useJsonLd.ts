import { useHead } from '@unhead/vue'

export function useJsonLd(data: Record<string, unknown>, id = 'page-jsonld'): void {
    useHead({
        script: [
            {
                type: 'application/ld+json',
                key: id,
                innerHTML: JSON.stringify(data),
            },
        ],
    })
}