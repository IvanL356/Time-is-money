export type ProfileId = 'cafe' | 'build' | 'shop'
export type SphereId = 'food' | 'retail' | 'build' | 'services' | 'prod' | 'it'
export type StrategyId = 'plus' | 'growth' | 'balance'
export type PaymentType = 'ann' | 'diff'

export interface CompanyProfile {
    id: ProfileId
    name: string
    owner: string
    inn: string
    sphere: SphereId
    rating: string
    approvalProb: string
    limit: number
    revenue: readonly number[]
    profit: readonly number[]
}

export interface Strategy {
    title: string
    icon: string
    desc: string
}

export interface CreditProduct {
    id: string
    name: string
    icon: string
    rate: number
    term: number
    revenueMultiple: number
    paymentCapacityShare: number
    tags: readonly StrategyId[]
    desc: string
}

export interface CreditOffer extends CreditProduct {
    amount: number
    pay: number
    reasons?: string[]
}

export interface ForecastPoint {
    x: number
    y: number
    band: number
}

export interface ProfileAnalysis {
    revenue: number[]
    profit: number[]
    monthlyChanges: number[]
    averageMonthlyChange: number
    totalRevenue: number
    totalProfit: number
    averageRevenue: number
    averageProfit: number
    margin: number
    intercept: number
    slope: number
    rSquared: number
    standardError: number
    forecast: ForecastPoint[]
    recommendedStrategy: StrategyId
    decliningMonths: number
}

export interface PaymentResult {
    monthly: number
    total: number
    overpayment: number
}