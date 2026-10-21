import { describe, expect, it } from 'vitest'
import { PROFILES } from '@/data/profiles'
import {
    analyzeProfile,
    buildCreditOffers,
    calculateAffordablePrincipal,
    calculateAnnuityPayment,
    calculatePayment,
} from './calculations'

describe('calculateAnnuityPayment', () => {
    it('1 млн / 12 мес / 12% ≈ 88 849 ₽', () => {
        const pay = calculateAnnuityPayment(1_000_000, 12, 12)
        expect(pay).toBeCloseTo(88_848.79, 0)
    })

    it('нулевая ставка = равные доли', () => {
        expect(calculateAnnuityPayment(1_200_000, 0, 12)).toBe(100_000)
    })

    it('монотонность: больше ставка — больше платёж', () => {
        const low = calculateAnnuityPayment(1_000_000, 10, 24)
        const high = calculateAnnuityPayment(1_000_000, 20, 24)
        expect(high).toBeGreaterThan(low)
    })
})

describe('calculateAffordablePrincipal', () => {
    it('обратна calculateAnnuityPayment', () => {
        const pay = calculateAnnuityPayment(1_000_000, 12, 12)
        const principal = calculateAffordablePrincipal(pay, 12, 12)
        expect(principal).toBeCloseTo(1_000_000, 0)
    })

    it('нулевая ставка = payment * term', () => {
        expect(calculateAffordablePrincipal(10_000, 0, 12)).toBe(120_000)
    })
})

describe('calculatePayment', () => {
    it('аннуитетный: один и тот же платёж на весь срок', () => {
        const r = calculatePayment(1_000_000, 12, 12, 'ann')
        expect(r.monthly).toBe(r.firstPayment)
        expect(r.total).toBeCloseTo(r.monthly * 12, 0)
        expect(r.overpayment).toBeCloseTo(r.total - 1_000_000, 0)
    })

    it('дифференцированный: первый платёж больше аннуитета', () => {
        const ann = calculatePayment(1_000_000, 12, 12, 'ann')
        const diff = calculatePayment(1_000_000, 12, 12, 'diff')
        expect(diff.firstPayment).toBeGreaterThan(ann.firstPayment)
    })

    it('дифференцированный: переплата меньше аннуитета', () => {
        const ann = calculatePayment(1_000_000, 12, 12, 'ann')
        const diff = calculatePayment(1_000_000, 12, 12, 'diff')
        expect(diff.overpayment).toBeLessThan(ann.overpayment)
    })

    it('дифференцированный: точные числа', () => {
        const r = calculatePayment(1_000_000, 12, 12, 'diff')
        expect(r.firstPayment).toBeCloseTo(93_333.33, 0)
        expect(r.total).toBeCloseTo(1_065_000, 0)
        expect(r.overpayment).toBeCloseTo(65_000, 0)
    })
})

describe('analyzeProfile', () => {
    it('cafe: 6 точек в окне, прибыль, средний ПМкМ > 0', () => {
        const a = analyzeProfile(PROFILES.cafe)
        expect(a.revenue).toHaveLength(6)
        expect(a.profit).toHaveLength(6)
        expect(a.monthlyChanges).toHaveLength(6)
        expect(a.averageMonthlyChange).toBeGreaterThan(0)
        expect(a.decliningMonths).toBe(0)
    })

    it('cafe: суммы и средние корректны', () => {
        const a = analyzeProfile(PROFILES.cafe)
        const expectedRevenue = 1_240_000 + 1_310_000 + 1_420_000 + 1_380_000 + 1_490_000 + 1_580_000
        expect(a.totalRevenue).toBe(expectedRevenue)
        expect(a.averageRevenue).toBeCloseTo(expectedRevenue / 6, 2)
        expect(a.margin).toBeGreaterThan(10)
        expect(a.margin).toBeLessThan(20)
    })

    it('cafe → growth (нет падений, средний ПМкМ положительный)', () => {
        expect(analyzeProfile(PROFILES.cafe).recommendedStrategy).toBe('growth')
    })

    it('shop → plus (6 месяцев падения)', () => {
        const a = analyzeProfile(PROFILES.shop)
        expect(a.decliningMonths).toBeGreaterThanOrEqual(4)
        expect(a.recommendedStrategy).toBe('plus')
    })

    it('build → не plus (динамика смешанная)', () => {
        expect(analyzeProfile(PROFILES.build).recommendedStrategy).not.toBe('plus')
    })

    it('прогноз: 6 точек, полоса > 0, ось X = 7..12', () => {
        const a = analyzeProfile(PROFILES.cafe)
        expect(a.forecast).toHaveLength(6)
        a.forecast.forEach((p, i) => {
            expect(p.x).toBe(7 + i)
            expect(p.band).toBeGreaterThan(0)
        })
    })

    it('regression R² в диапазоне [0, 1]', () => {
        const a = analyzeProfile(PROFILES.build)
        expect(a.rSquared).toBeGreaterThanOrEqual(0)
        expect(a.rSquared).toBeLessThanOrEqual(1)
    })
})

describe('buildCreditOffers', () => {
    it('cafe: 6 офферов, все с amount >= 100 000 и pay > 0', () => {
        const offers = buildCreditOffers(analyzeProfile(PROFILES.cafe))
        expect(offers).toHaveLength(6)
        offers.forEach((o) => {
            expect(o.amount).toBeGreaterThanOrEqual(100_000)
            expect(o.pay).toBeGreaterThan(0)
        })
    })

    it('рост: ставка снижена на 0.5 к базовой', () => {
        const offers = buildCreditOffers(analyzeProfile(PROFILES.cafe))
        const working = offers.find((o) => o.id === 'working')
        expect(working?.rate).toBe(19.0)
    })

    it('падение: ставка повышена на 2.5', () => {
        const offers = buildCreditOffers(analyzeProfile(PROFILES.shop))
        const working = offers.find((o) => o.id === 'working')
        expect(working?.rate).toBe(22.0)
    })

    it('cafe: amount кратен 10 000', () => {
        const offers = buildCreditOffers(analyzeProfile(PROFILES.cafe))
        offers.forEach((o) => {
            expect(o.amount % 10_000).toBe(0)
        })
    })
})