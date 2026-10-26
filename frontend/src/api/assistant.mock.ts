import { ApiError } from './errors'
import type {
    AssistantApiMessage,
    AssistantChat,
    CreateChatOptions,
} from '@/types/chat'

const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))

let mockWarned = false

function warnOnce(): void {
    if (mockWarned) return
    mockWarned = true
    console.warn(
        '[assistant] MOCK mode active. Set VITE_ASSISTANT_MOCK=false or remove the env variable to use the real backend.',
    )
}

interface MockScenario {
    match: RegExp
    reply: AssistantApiMessage
}

const SCENARIOS: MockScenario[] = [
    {
        match: /закупк|оборот|товар/i,
        reply: {
            content:
                'Понял: закупка товара. Для оборотных средств обычно подходит «Оборотный кредит». ' +
                'По вашим данным предварительно доступна сумма до 500 000 ₽ на 12 месяцев под 19,5% ' +
                'с платежом около 46 400 ₽. Это предварительная оценка, не оферта. Уточните, пожалуйста, ' +
                'точную сумму и срок.',
            payload: {
                extracted: { amount: 500_000, term_months: 12, purpose: 'закупка товара' },
                business: null,
                decision: { missing: ['точная сумма', 'срок'] },
                recommendations: {
                    items: [
                        {
                            product: { name: 'Оборотный кредит' },
                            estimated_rate: 19.5,
                            monthly_payment: 46_400,
                            reasons: ['Закупка товара — типичная цель для оборотного кредита', 'Ставка ниже среднего по рынку'],
                            warnings: null,
                        },
                        {
                            product: { name: 'Бизнес-овердрафт' },
                            estimated_rate: 22,
                            monthly_payment: 0,
                            reasons: ['Подходит для регулярных закупок'],
                            warnings: ['Ограничение по лимиту'],
                        },
                    ],
                },
                agent: 'mock',
            },
        },
    },
    {
        match: /оборудован|техник|станок/i,
        reply: {
            content:
                'Задача — оборудование. Обычно под это подходит «Кредит на оборудование» или ' +
                '«Инвестиционный кредит». Предварительно: до 1 500 000 ₽ на 36 месяцев под 16,5%, ' +
                'платёж около 53 500 ₽. Оборудование может выступать залогом — ставка будет ниже. ' +
                'Уточните, какое оборудование и есть ли поставщик.',
            payload: {
                extracted: { amount: 1_500_000, term_months: 36, purpose: 'покупка оборудования' },
                business: null,
                decision: { missing: ['тип оборудования', 'поставщик'] },
                recommendations: {
                    items: [
                        {
                            product: { name: 'Кредит на оборудование' },
                            estimated_rate: 16.5,
                            monthly_payment: 53_500,
                            reasons: ['Оборудование — залог, ставка ниже', 'Срок до 48 месяцев'],
                            warnings: null,
                        },
                        {
                            product: { name: 'Инвестиционный кредит' },
                            estimated_rate: 18,
                            monthly_payment: 54_300,
                            reasons: ['Подходит для расширения производства'],
                            warnings: ['Требуется ТЭО'],
                        },
                    ],
                },
                agent: 'mock',
            },
        },
    },
    {
        match: /кассов|разрыв|овердрафт/i,
        reply: {
            content:
                'Для закрытия кассового разрыва подойдёт «Бизнес-овердрафт». Это возобновляемый лимит: ' +
                'проценты платятся только за использованную сумму. Ставка около 22% годовых, срок до 6 месяцев. ' +
                'Обычно лимит — 10–20% от среднемесячной выручки. Уточните, какая сумма нужна и на сколько дней.',
            payload: {
                extracted: { amount: 300_000, term_months: 3, purpose: 'кассовый разрыв' },
                business: null,
                decision: { missing: ['сумма', 'срок в днях'] },
                recommendations: {
                    items: [
                        {
                            product: { name: 'Бизнес-овердрафт' },
                            estimated_rate: 22,
                            monthly_payment: 7_800,
                            reasons: ['Проценты только за использованную сумму', 'Срок до 6 месяцев'],
                            warnings: ['Требуется расчётный счёт в банке'],
                        },
                    ],
                },
                agent: 'mock',
            },
        },
    },
    {
        match: /рефинанс/i,
        reply: {
            content:
                'Рефинансирование возможно, если бизнес стабильно работает и есть действующие кредиты ' +
                'в других банках. Часто под это подходит «Льготный МСП» по программе господдержки — ' +
                'ставка от 13,5%, срок до 36 месяцев. Пришлите, пожалуйста, справку по текущим кредитам ' +
                'и среднемесячные обороты.',
            payload: {
                extracted: { amount: null, term_months: 36, purpose: 'рефинансирование' },
                business: null,
                decision: { missing: ['сумма рефинансирования', 'текущие кредиты', 'обороты'] },
                recommendations: {
                    items: [
                        {
                            product: { name: 'Льготный МСП' },
                            estimated_rate: 13.5,
                            monthly_payment: null,
                            reasons: ['Программа господдержки', 'Срок до 36 месяцев'],
                            warnings: ['Требуется соответствие критериям МСП'],
                        },
                    ],
                },
                agent: 'mock',
            },
        },
    },
]

const DEFAULT_REPLY: AssistantApiMessage = {
    content:
        'Понял задачу. Чтобы подобрать точнее, расскажите, пожалуйста: на что нужны деньги ' +
        '(закупка товара, оборудование, кассовый разрыв, рефинансирование), какая сумма и срок? ' +
        'Среднемесячную выручку и прибыль можно не указывать — это опционально.',
    payload: {
        extracted: { amount: null, term_months: null, purpose: null },
        business: null,
        decision: { missing: ['цель кредита', 'сумма', 'срок'] },
        recommendations: null,
        agent: 'mock',
    },
}

export function createMockAssistantChat(_opts: CreateChatOptions = {}): AssistantChat {
    let chatId: string | null = null
    let pending = false

    return {
        reset(): void {
            chatId = null
            pending = false
        },

        async send(content: string): Promise<AssistantApiMessage> {
            warnOnce()

            if (pending) throw new ApiError('Дождитесь ответа помощника.', { status: 409, kind: 'bad-request' })
            if (typeof content !== 'string' || !content.trim() || content.length > 4000) {
                throw new ApiError('Введите сообщение длиной до 4000 символов.', { kind: 'bad-request' })
            }

            pending = true
            try {
                if (content.trim().startsWith('/mock:error')) {
                    await wait(500)
                    throw new ApiError('Смоделированная ошибка: сервер недоступен.', { kind: 'network' })
                }
                if (content.trim().startsWith('/mock:401')) {
                    await wait(300)
                    throw new ApiError('Сессия истекла. Перезайдите в чат.', { kind: 'auth', status: 401 })
                }
                if (content.trim().startsWith('/mock:timeout')) {
                    await wait(3_000)
                    throw new ApiError('Сервер не успел ответить. Попробуйте ещё раз.', { kind: 'timeout' })
                }
                if (content.trim().startsWith('/mock:429')) {
                    await wait(300)
                    throw new ApiError('Слишком много запросов. Подождите.', { kind: 'rate-limit', status: 429, retryAfter: 30 })
                }
                if (content.trim().startsWith('/mock:500')) {
                    await wait(300)
                    throw new ApiError('Внутренняя ошибка сервера.', { kind: 'server', status: 500 })
                }
                if (content.trim().startsWith('/mock:network')) {
                    await wait(300)
                    throw new ApiError('Не удалось связаться с сервером.', { kind: 'network' })
                }
                if (content.trim().startsWith('/mock:auth-once')) {
                    throw new ApiError('Сессия истекла.', { kind: 'auth', status: 401 })
                }

                await wait(900 + Math.random() * 900)
                if (!chatId) chatId = `mock-${Date.now()}`

                const scenario = SCENARIOS.find((s) => s.match.test(content))
                return scenario ? scenario.reply : DEFAULT_REPLY
            } finally {
                pending = false
            }
        },
    }
}