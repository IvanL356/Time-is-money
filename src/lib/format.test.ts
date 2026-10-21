import { describe, expect, it } from 'vitest'
import { formatCompact, formatPercent, formatRub, pluralizeMonths } from './format'

const NBSP = '\u00A0'
const MINUS = '\u2212'

const rub = (num: string): string => `${num.replace(/ /g, NBSP)}${NBSP}₽`

describe('formatRub', () => {
    it('форматирует целое число с NBSP-разделителем', () => {
        expect(formatRub(1000)).toBe(rub('1 000'))
        expect(formatRub(1_500_000)).toBe(rub('1 500 000'))
    })

    it('округляет дроби до целого', () => {
        expect(formatRub(1000.4)).toBe(rub('1 000'))
        expect(formatRub(1000.6)).toBe(rub('1 001'))
    })

    it('работает с нулём и отрицательными', () => {
        expect(formatRub(0)).toBe(rub('0'))
        expect(formatRub(-5000)).toBe(`${MINUS}5${NBSP}000${NBSP}₽`)
    })

    it('отрицательные с типографским минусом (U+2212), не дефисом', () => {
        expect(formatRub(-100)).toBe(`${MINUS}100${NBSP}₽`)
        expect(formatRub(-100).charAt(0)).not.toBe('-')
        expect(formatRub(-100).charAt(0)).toBe(MINUS)
    })

    it('содержит NBSP, а не обычный пробел', () => {
        const result = formatRub(1000)
        expect(result.includes(NBSP)).toBe(true)
        expect(result.includes(' ')).toBe(false)
    })
})

describe('formatPercent', () => {
    it('ставит + для положительных', () => {
        expect(formatPercent(7.5)).toBe('+7,5%')
    })

    it('не ставит + для отрицательных и нуля', () => {
        expect(formatPercent(-3.14)).toBe('-3,1%')
        expect(formatPercent(0)).toBe('0,0%')
    })

    it('заменяет точку на запятую', () => {
        expect(formatPercent(12.34)).toBe('+12,3%')
    })
})

describe('formatCompact', () => {
    it('миллионы: >= 10 млн — без дроби', () => {
        expect(formatCompact(50_000_000)).toBe('50 млн')
    })

    it('миллионы: < 10 млн — с одной дробью', () => {
        expect(formatCompact(5_000_000)).toBe('5,0 млн')
        expect(formatCompact(5_500_000)).toBe('5,5 млн')
    })

    it('тысячи', () => {
        expect(formatCompact(1_500)).toBe('2 тыс')
        expect(formatCompact(950_000)).toBe('950 тыс')
    })

    it('маленькие числа без единиц', () => {
        expect(formatCompact(950)).toBe('950')
        expect(formatCompact(5)).toBe('5')
    })

    it('отрицательные с типографским минусом', () => {
        expect(formatCompact(-500_000)).toBe(`${MINUS}500 тыс`)
        expect(formatCompact(-5_000_000)).toBe(`${MINUS}5,0 млн`)
    })
})

describe('pluralizeMonths', () => {
    it.each([
        [1, '1 месяц'],
        [2, '2 месяца'],
        [3, '3 месяца'],
        [4, '4 месяца'],
        [5, '5 месяцев'],
        [11, '11 месяцев'],
        [21, '21 месяц'],
        [22, '22 месяца'],
        [25, '25 месяцев'],
        [111, '111 месяцев'],
        [121, '121 месяц'],
    ])('%i → %s', (input, expected) => {
        expect(pluralizeMonths(input)).toBe(expected)
    })
})