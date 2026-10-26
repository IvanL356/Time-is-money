import { ref } from 'vue'
import { defineStore } from 'pinia'
import { createAssistantChat, type AssistantChat } from '@/api/assistant'
import { isApiError, type ApiErrorKind } from '@/api/errors'
import type { AssistantMessagePayload, ChatMessage } from '@/types/chat'

export interface InitChatOptions {
    greeting?: string
    companyId?: string | number
}

let idCounter = 0
const nextId = (): string => `msg-${++idCounter}`

export const useChatStore = defineStore('chat', () => {
    const errorKind = ref<ApiErrorKind | null>(null)
    const messages = ref<ChatMessage[]>([])
    const isBusy = ref(false)
    const status = ref<'idle' | 'typing' | 'error' | 'ready'>('idle')
    const lastFailed = ref<string | null>(null)
    const payload = ref<AssistantMessagePayload | null>(null)
    const generation = ref(0)
    const lastInitKey = ref<string | null>(null)

    let chat: AssistantChat = createAssistantChat()

    function init(opts: InitChatOptions = {}): void {
        errorKind.value = null
        const key = `${opts.companyId ?? 'guest'}::${opts.greeting ?? ''}`
        if (lastInitKey.value === key && messages.value.length > 0) return

        lastInitKey.value = key
        generation.value++
        chat.reset()
        chat = createAssistantChat({ companyId: opts.companyId })

        messages.value = []
        payload.value = null
        lastFailed.value = null
        status.value = 'idle'
        isBusy.value = false

        if (opts.greeting) {
            messages.value.push({
                id: nextId(),
                role: 'bot',
                content: opts.greeting,
                status: 'sent',
            })
        }
    }

    function reset(opts: InitChatOptions = {}): void {
        lastInitKey.value = null
        init(opts)
    }

    async function send(text: string, sendOpts: { retry?: boolean } = {}): Promise<void> {
        const trimmed = text.trim()
        if (!trimmed || isBusy.value) return

        const currentGen = generation.value
        isBusy.value = true
        status.value = 'typing'
        lastFailed.value = null
        errorKind.value = null

        if (!sendOpts.retry) {
            messages.value.push({
                id: nextId(),
                role: 'user',
                content: trimmed,
                status: 'sent',
            })
        }

        const pendingMessage: ChatMessage = {
            id: nextId(),
            role: 'bot',
            content: '',
            status: 'pending',
        }
        messages.value.push(pendingMessage)

        try {
            const reply = await chat.send(trimmed)
            if (currentGen !== generation.value) return

            const msg = messages.value.find((m) => m.id === pendingMessage.id)
            if (msg) {
                msg.content = reply.content
                msg.payload = reply.payload ?? null
                msg.status = 'sent'
            }
            payload.value = reply.payload ?? null
            status.value = 'ready'
        } catch (err) {
            if (currentGen !== generation.value) return

            const msg = messages.value.find((m) => m.id === pendingMessage.id)
            const errorText = isApiError(err) ? err.message : 'Не удалось получить ответ. Попробуйте ещё раз.'
            errorKind.value = isApiError(err) ? err.kind : 'unknown'

            if (msg) {
                msg.content = errorText
                msg.status = 'error'
            }
            lastFailed.value = trimmed
            status.value = 'error'
        } finally {
            if (currentGen === generation.value) {
                isBusy.value = false
            }
        }
    }

    function retry(): void {
        if (lastFailed.value) void send(lastFailed.value, { retry: true })
    }

    return {
        messages,
        isBusy,
        status,
        lastFailed,
        payload,
        errorKind,
        init,
        reset,
        send,
        retry,
    }
})