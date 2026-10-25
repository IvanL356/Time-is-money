const rubFormatter = new Intl.NumberFormat('ru-RU')

const NBSP = '\u00A0'

export const formatRub = (amount: number): string => {
    const rounded = Math.round(amount)
    const normalized = rubFormatter.format(rounded).replace(/[\u00A0\u202F]/g, NBSP)
    const withProperMinus = normalized.replace(/^-/, '−')
    return `${withProperMinus}${NBSP}₽`
}

export const formatPercent = (value: number): string =>
    `${value > 0 ? '+' : ''}${value.toFixed(1).replace('.', ',')}%`

export const formatCompact = (amount: number): string => {
    const abs = Math.abs(amount)
    const sign = amount < 0 ? '−' : ''
    if (abs >= 1e6) {
        const digits = abs >= 1e7 ? 0 : 1
        return `${sign}${(abs / 1e6).toFixed(digits).replace('.', ',')} млн`
    }
    if (abs >= 1e3) return `${sign}${Math.round(abs / 1e3)} тыс`
    return `${sign}${Math.round(abs)}`
}

export const pluralizeMonths = (count: number): string => {
    const lastDigit = count % 10
    const lastTwo = count % 100
    if (lastDigit === 1 && lastTwo !== 11) return `${count} месяц`
    if (lastDigit >= 2 && lastDigit <= 4 && (lastTwo < 10 || lastTwo >= 20)) return `${count} месяца`
    return `${count} месяцев`
}