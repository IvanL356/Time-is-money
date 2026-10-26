import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createAssistantChat } from '@/api/assistant'
import { ApiError } from '@/api/errors'
import type { AssistantApiMessage } from '@/types/chat'

vi.mock('@/api/assistant', () => ({
    createAssistantChat: vi.fn(() => ({
        reset: vi.fn(),
        send: vi.fn(),
    })),
}))

const mockFactory = vi.mocked(createAssistantChat)

function makeChat(
    sendImpl: (content: string) => Promise<AssistantApiMessage> = async () => ({
        content: 'ok',
        payload: null,
    }),
) {
    return {
        reset: vi.fn(),
        send: vi.fn(sendImpl),
    }
}

beforeEach(() => {
    setActivePinia(createPinia())
    mockFactory.mockReset()
    mockFactory.mockImplementation(() => makeChat())
})

describe('chat store', () => {
    it('init: greeting попадает в messages', async () => {
        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init({ greeting: 'Привет' })

        expect(store.messages).toHaveLength(1)
        expect(store.messages[0]).toMatchObject({
            role: 'bot',
            content: 'Привет',
            status: 'sent',
        })
    })

    it('init: повторный вызов с теми же параметрами не сбрасывает историю', async () => {
        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init({ greeting: 'Привет', companyId: 'cafe' })
        store.messages.push({
            id: 'test-user',
            role: 'user',
            content: 'сообщение',
            status: 'sent',
        })

        store.init({ greeting: 'Привет', companyId: 'cafe' })
        expect(store.messages).toHaveLength(2)
    })

    it('init: смена companyId пересоздаёт чат', async () => {
        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init({ greeting: 'A', companyId: 'cafe' })
        store.messages.push({ id: 'u', role: 'user', content: 'x', status: 'sent' })

        store.init({ greeting: 'B', companyId: 'build' })
        expect(store.messages).toHaveLength(1)
        expect(store.messages[0].content).toBe('B')
    })

    it('send: успешный ответ обновляет messages и payload', async () => {
        mockFactory.mockImplementation(() =>
            makeChat(async () => ({
                content: 'Ответ',
                payload: { extracted: { amount: 500_000 } },
            })),
        )

        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init({ greeting: 'Hi' })

        await store.send('test')

        expect(store.messages).toHaveLength(3)
        expect(store.messages[1]).toMatchObject({ role: 'user', content: 'test' })
        expect(store.messages[2]).toMatchObject({ role: 'bot', content: 'Ответ', status: 'sent' })
        expect(store.payload?.extracted?.amount).toBe(500_000)
        expect(store.status).toBe('ready')
        expect(store.errorKind).toBeNull()
        expect(store.lastFailed).toBeNull()
        expect(store.isBusy).toBe(false)
    })

    it('send: пустая строка игнорируется', async () => {
        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init()

        await store.send('   ')
        expect(store.messages).toHaveLength(0)
    })

    it('send: ошибка ApiError сохраняется в errorKind и lastFailed', async () => {
        mockFactory.mockImplementation(() =>
            makeChat(async () => {
                throw new ApiError('Сеть недоступна', { kind: 'network' })
            }),
        )

        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init()

        await store.send('test')

        expect(store.errorKind).toBe('network')
        expect(store.lastFailed).toBe('test')
        expect(store.status).toBe('error')

        const errMsg = store.messages.find((m) => m.status === 'error')
        expect(errMsg?.content).toBe('Сеть недоступна')
        expect(store.isBusy).toBe(false)
    })

    it('send: не-ApiError превращается в unknown', async () => {
        mockFactory.mockImplementation(() =>
            makeChat(async () => {
                throw new Error('что-то пошло не так')
            }),
        )

        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init()

        await store.send('test')
        expect(store.errorKind).toBe('unknown')
    })

    it('retry: повторяет последнее упавшее сообщение', async () => {
        let callCount = 0
        mockFactory.mockImplementation(() =>
            makeChat(async () => {
                callCount++
                if (callCount === 1) throw new ApiError('err', { kind: 'network' })
                return { content: 'Восстановлено', payload: null }
            }),
        )

        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init()

        await store.send('hello')
        expect(store.lastFailed).toBe('hello')

        store.retry()
        await vi.waitFor(() => {
            expect(store.status).toBe('ready')
        })

        expect(callCount).toBe(2)
        expect(store.lastFailed).toBeNull()
        expect(store.errorKind).toBeNull()

        const userMsgs = store.messages.filter((m) => m.role === 'user')
        expect(userMsgs).toHaveLength(1)
    })

    it('reset: очищает историю и ставит новое приветствие', async () => {
        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init({ greeting: 'Старое' })
        store.messages.push({ id: 'u', role: 'user', content: 'x', status: 'sent' })

        store.reset({ greeting: 'Новое' })
        expect(store.messages).toHaveLength(1)
        expect(store.messages[0].content).toBe('Новое')
    })

    it('send: невозможно отправить пока isBusy', async () => {
        let resolveFirst!: (m: AssistantApiMessage) => void
        mockFactory.mockImplementation(() =>
            makeChat(
                () =>
                    new Promise((r) => {
                        resolveFirst = r
                    }),
            ),
        )

        const { useChatStore } = await import('./chat')
        const store = useChatStore()
        store.init()

        const first = store.send('первое')
        await store.send('второе')

        resolveFirst({ content: 'ok', payload: null })
        await first

        const userMsgs = store.messages.filter((m) => m.role === 'user')
        expect(userMsgs).toHaveLength(1)
        expect(userMsgs[0].content).toBe('первое')
    })
})