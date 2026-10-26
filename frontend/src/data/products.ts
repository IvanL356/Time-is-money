import type { CreditProduct, StrategyId } from '@/types/company'

export const PRODUCTS: readonly CreditProduct[] = [
    {
        id: 'investment',
        name: 'Инвестиционный кредит',
        icon: 'fa-chart-line',
        rate: 17.5,
        term: 36,
        revenueMultiple: 8,
        paymentCapacityShare: 1,
        tags: ['growth'],
        desc: 'Расширение, новые точки, оборудование',
    },
    {
        id: 'working-capital',
        name: 'Оборотный кредит',
        icon: 'fa-arrows-rotate',
        rate: 19.0,
        term: 12,
        revenueMultiple: 3,
        paymentCapacityShare: 0.6,
        tags: ['plus'],
        desc: 'Закупки, зарплата, аренда',
    },
    {
        id: 'express',
        name: 'Экспресс кредит',
        icon: 'fa-bolt',
        rate: 21.5,
        term: 6,
        revenueMultiple: 1,
        paymentCapacityShare: 0.4,
        tags: ['balance'],
        desc: 'Покрытие кассовых разрывов',
    },
] as const

export const STRATEGY_TO_PRODUCT: Record<StrategyId, string> = {
    growth: 'lgot',
    plus: 'working',
    balance: 'express',
}