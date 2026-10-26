import axios from 'axios'
import { ApiError } from './errors'
import type {
  AssistantApiMessage,
  AssistantChat,
  AssistantMessagePayload,
  CreateChatOptions,
} from '@/types/chat'
import { createMockAssistantChat } from './assistant.mock'

export { ApiError }

const ASSISTANT_BASE = (import.meta.env.VITE_ASSISTANT_URL ?? '').replace(/\/$/, '')
const USE_MOCK = import.meta.env.VITE_ASSISTANT_MOCK === 'true'

function getToken(): string | null {
  return localStorage.getItem('access_token')
}

async function request<T = unknown>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const token = getToken()
  if (!token) {
    throw new ApiError('Вы не авторизованы', { kind: 'auth', status: 401 })
  }

  try {
    const { data } = await axios.post<T>(
      `${ASSISTANT_BASE}/${path.replace(/^\//, '')}`,
      body ?? {},
      {
        signal,
        timeout: 180_000,
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
      },
    )
    return data
  } catch (error) {
    if (axios.isCancel(error)) throw new ApiError('Запрос отменён.', { kind: 'aborted' })

    const axiosErr = error as any
    if (!axiosErr.response) {
      throw new ApiError('Не удалось связаться с сервером.', { kind: 'network' })
    }

    const status = axiosErr.response.status
    const detail = axiosErr.response.data?.detail || 'Ошибка сервера'
    throw new ApiError(typeof detail === 'string' ? detail : 'Ошибка сервера', { status })
  }
}

export function createAssistantChat(opts: CreateChatOptions = {}): AssistantChat {
  if (USE_MOCK) {
    console.warn('[assistant] MOCK mode active')
    return createMockAssistantChat(opts)
  }

  const { companyId } = opts
  let chatId: string | number | null = null
  let pending: AbortController | null = null

  function reset(): void {
    pending?.abort()
    pending = null
    chatId = null
  }

  async function send(content: string): Promise<AssistantApiMessage> {
    if (pending) throw new ApiError('Дождитесь ответа помощника.', { status: 409, kind: 'bad-request' })
    if (!content.trim()) throw new ApiError('Введите сообщение.', { kind: 'bad-request' })

    const controller = new AbortController()
    pending = controller

    try {
      if (chatId === null) {
        const chat = await request<{ id?: string | number }>(
          '/assistant/chats',
          companyId ? { company_id: companyId } : {},
          controller.signal
        )
        if (!chat?.id) throw new ApiError('Сервер не вернул номер диалога.')
        chatId = chat.id
      }

      const result = await request<{
        assistant_message?: { content?: string; payload?: AssistantMessagePayload }
      }>(
        `/assistant/chats/${chatId}/messages`,
        { content: content.trim() },
        controller.signal
      )

      if (typeof result?.assistant_message?.content !== 'string') {
        throw new ApiError('Сервер вернул некорректный ответ.')
      }

      return {
        content: result.assistant_message.content,
        payload: result.assistant_message.payload ?? null,
      }
    } finally {
      if (pending === controller) pending = null
    }
  }

  return { reset, send }
}