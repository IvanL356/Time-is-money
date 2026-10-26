import { PUBLIC_URL, SITE_NAME } from './config'

export function organizationSchema() {
    return {
        '@context': 'https://schema.org',
        '@type': 'Organization',
        name: SITE_NAME,
        url: PUBLIC_URL,
        logo: `${PUBLIC_URL}/favicon.svg`,
        description:
            'Кредитный портал для малого и микробизнеса: финансовая аналитика, подбор кредита, ИИ-ассистент.',
    }
}

export function websiteSchema() {
    return {
        '@context': 'https://schema.org',
        '@type': 'WebSite',
        name: SITE_NAME,
        url: PUBLIC_URL,
        inLanguage: 'ru-RU',
        potentialAction: {
            '@type': 'SearchAction',
            target: `${PUBLIC_URL}/cabinet/products?q={search_term_string}`,
            'query-input': 'required name=search_term_string',
        },
    }
}

export function breadcrumbSchema(items: { name: string; path: string }[]) {
    return {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        itemListElement: items.map((item, i) => ({
            '@type': 'ListItem',
            position: i + 1,
            name: item.name,
            item: `${PUBLIC_URL}${item.path}`,
        })),
    }
}

export function loanProductSchema(opts: {
    name: string
    description: string
    minRate: number
    maxTermMonths: number
    maxAmount: number
}) {
    return {
        '@context': 'https://schema.org',
        '@type': 'LoanOrCredit',
        name: opts.name,
        description: opts.description,
        loanType: 'BusinessLoan',
        amount: {
            '@type': 'MonetaryAmount',
            currency: 'RUB',
            maxValue: opts.maxAmount,
        },
        interestRate: opts.minRate,
        loanTerm: {
            '@type': 'QuantitativeValue',
            maxValue: opts.maxTermMonths,
            unitCode: 'MON',
        },
        provider: {
            '@type': 'Organization',
            name: 'Альфа-Бизнес',
        },
    }
}

export function serviceSchema() {
    return {
        '@context': 'https://schema.org',
        '@type': 'Service',
        name: 'Кредитный ассистент для бизнеса',
        description:
            'ИИ-помощник подбирает кредитные продукты для малого бизнеса на основе диалога и финансовых показателей.',
        provider: {
            '@type': 'Organization',
            name: 'Альфа-Бизнес',
            url: PUBLIC_URL,
        },
        areaServed: {
            '@type': 'Country',
            name: 'Россия',
        },
        serviceType: 'Business loan advisory',
    }
}