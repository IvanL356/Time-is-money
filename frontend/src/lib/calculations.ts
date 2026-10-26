import { PRODUCTS } from '@/data/products'
import type {
    CreditOffer,
    PaymentResult,
    ProfileAnalysis,
    StrategyId,
    CompanyProfile,
} from '@/types/company'

export const calculateAnnuityPayment = (
    principal: number,
    annualRatePercent: number,
    termMonths: number,
): number => {
    const monthlyRate = annualRatePercent / 1200
    if (monthlyRate === 0) return principal / termMonths
    return (principal * monthlyRate) / (1 - Math.pow(1 + monthlyRate, -termMonths))
}

export const calculateAffordablePrincipal = (
    monthlyPayment: number,
    annualRatePercent: number,
    termMonths: number,
): number => {
    const monthlyRate = annualRatePercent / 1200
    if (monthlyRate === 0) return monthlyPayment * termMonths
    return (monthlyPayment * (1 - Math.pow(1 + monthlyRate, -termMonths))) / monthlyRate
}

export const calculatePayment = (
    amount: number,
    termMonths: number,
    annualRatePercent: number,
    type: 'ann' | 'diff' = 'ann',
): PaymentResult & { firstPayment: number } => {
    const monthlyRate = annualRatePercent / 1200

    if (type === 'ann') {
        const monthly = calculateAnnuityPayment(amount, annualRatePercent, termMonths)
        const total = monthly * termMonths
        return { monthly, firstPayment: monthly, total, overpayment: total - amount }
    }

    const firstPayment = amount / termMonths + amount * monthlyRate
    const total = amount + (amount * monthlyRate * (termMonths + 1)) / 2
    return {
        monthly: firstPayment,
        firstPayment,
        total,
        overpayment: total - amount,
    }
}

export const analyzeProfile = (profile: CompanyProfile): ProfileAnalysis => {
    const revenue = profile.revenue.slice(1)
    const profit = profile.profit.slice(1)

    const monthlyChanges = profit.map((value, index) => {
        const prev = profile.profit[index]
        return ((value - prev) / Math.abs(prev || 1)) * 100
    })

    const averageMonthlyChange = monthlyChanges.reduce((s, v) => s + v, 0) / 6
    const totalRevenue = revenue.reduce((s, v) => s + v, 0)
    const totalProfit = profit.reduce((s, v) => s + v, 0)

    const sampleSize = 6
    const meanMonth = 3.5
    const meanProfit = totalProfit / 6
    let covariance = 0
    let monthVariance = 0
    profit.forEach((p, i) => {
        const x = i + 1
        covariance += (x - meanMonth) * (p - meanProfit)
        monthVariance += (x - meanMonth) ** 2
    })
    const slope = covariance / monthVariance
    const intercept = meanProfit - slope * meanMonth

    let rss = 0
    let tss = 0
    profit.forEach((p, i) => {
        const x = i + 1
        rss += (p - (intercept + slope * x)) ** 2
        tss += (p - meanProfit) ** 2
    })
    const rSquared = tss ? 1 - rss / tss : 1
    const standardError = Math.sqrt(rss / (sampleSize - 2))

    const forecast = [7, 8, 9, 10, 11, 12].map((x) => ({
        x,
        y: intercept + slope * x,
        band:
            1.96 *
            standardError *
            Math.sqrt(1 + 1 / sampleSize + (x - meanMonth) ** 2 / monthVariance),
    }))

    const decliningMonths = monthlyChanges.filter((c) => c < 0).length
    const minimumChange = Math.min(...monthlyChanges)

    let recommendedStrategy: StrategyId
    if (averageMonthlyChange <= -10 || decliningMonths >= 4) {
        recommendedStrategy = 'plus'
    } else if (decliningMonths === 0 && averageMonthlyChange > 0) {
        recommendedStrategy = 'growth'
    } else if (decliningMonths <= 1 && averageMonthlyChange >= 3 && minimumChange > -5) {
        recommendedStrategy = 'growth'
    } else {
        recommendedStrategy = 'balance'
    }

    return {
        revenue,
        profit,
        monthlyChanges,
        averageMonthlyChange,
        totalRevenue,
        totalProfit,
        averageRevenue: totalRevenue / 6,
        averageProfit: totalProfit / 6,
        margin: (totalProfit / totalRevenue) * 100,
        intercept,
        slope,
        rSquared,
        standardError,
        forecast,
        recommendedStrategy,
        decliningMonths,
    }
}

export const buildCreditOffers = (analysis: ProfileAnalysis): CreditOffer[] => {
    const paymentCapacity =
        0.5 * Math.max(analysis.averageProfit, 0) + 0.04 * analysis.averageRevenue

    const rateAdjustment: Record<StrategyId, number> = {
        plus: 2.5,
        balance: 1,
        growth: -0.5,
    }
    const delta = rateAdjustment[analysis.recommendedStrategy]

    return PRODUCTS.map((product) => {
        const rate = +(product.rate + delta).toFixed(1)
        const principal = Math.min(
            calculateAffordablePrincipal(
                paymentCapacity * product.paymentCapacityShare,
                rate,
                product.term,
            ),
            analysis.averageRevenue * product.revenueMultiple,
        )
        const amount = Math.max(100_000, Math.floor(principal / 10_000) * 10_000)
        const pay = calculateAnnuityPayment(amount, rate, product.term)
        return { ...product, rate, amount, pay }
    })
}