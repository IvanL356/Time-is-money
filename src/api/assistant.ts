import axios, { AxiosError } from 'axios'
import { ApiError } from './errors'
import type {
  AssistantApiMessage,
  AssistantChat,
  AssistantMessagePayload,
  CreateChatOptions,
} from '@/types/chat'
import { createMockAssistantChat } from './assistant.mock'

export { ApiError }
export { isApiError, isRetryable, ERROR_LABELS, ERROR_HINTS, type ApiErrorKind } from './errors'
export type { AssistantChat, AssistantApiMessage } from '@/types/chat'

const ASSISTANT_BASE = (import.meta.env.VITE_ASSISTANT_URL ?? '').replace(/\/$/, '')
const USE_MOCK = import.meta.env.VITE_ASSISTANT_MOCK === 'true'
const DEBUG = import.meta.env.VITE_ASSISTANT_DEBUG === 'true'

function log(...args: unknown[]): void {
  if (DEBUG) console.info('[assistant]', ...args)
}

interface GuestSession {
  accessToken: string
}

const SESSION_KEY = 'credit-assistant-guest-session'
let guestSession: GuestSession | null = readStoredSession()
let guestRequest: Promise<GuestSession> | null = null

function readStoredSession(): GuestSession | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<GuestSession>
    if (typeof parsed?.accessToken === 'string' && parsed.accessToken) {
      return { accessToken: parsed.accessToken }
    }
  } catch {
    /**/
  }
  return null
}

function writeStoredSession(session: GuestSession): void {
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
  } catch {
    /**/
  }
}

function clearStoredSession(): void {
  guestSession = null
  try {
    sessionStorage.removeItem(SESSION_KEY)
  } catch {
    /**/
  }
}

async function getGuestSession(signal?: AbortSignal): Promise<GuestSession> {
  if (guestSession) return guestSession
  if (guestRequest) return guestRequest

  guestRequest = (async () => {
    try {
      log('GET /assistant/guest-session')
      const { data } = await axios.post(
        `${ASSISTANT_BASE}/assistant/guest-session`,
        {},
        { signal, headers: { Accept: 'application/json' }, timeout: 15_000 },
      )

      if (
        typeof data?.access_token !== 'string' ||
        !data.access_token ||
        (data.token_type && String(data.token_type).toLowerCase() !== 'bearer')
      ) {
        throw new ApiError('Сервер не вернул гостевую сессию.', { kind: 'server', status: 500 })
      }

      const next: GuestSession = { accessToken: data.access_token }
      guestSession = next
      writeStoredSession(next)
      log('guest-session acquired')
      return next
    } catch (error) {
      throw parseError(error, 'guest-session')
    } finally {
      guestRequest = null
    }
  })()

  return guestRequest
}

function parseError(error: unknown, where = ''): ApiError {
  if (error instanceof ApiError) return error

  if (axios.isCancel(error)) {
    return new ApiError('Запрос отменён.', { kind: 'aborted' })
  }

  const axiosErr = error as AxiosError<{
    detail?: unknown
    message?: string
    error?: string
  }>

  if (axiosErr.code === 'ECONNABORTED' || axiosErr.code === 'ETIMEDOUT') {
    return new ApiError('Сервер не успел ответить.', { kind: 'timeout' })
  }

  if (!axiosErr.response) {
    return new ApiError('Не удалось связаться с сервером.', { kind: 'network' })
  }

  const { status, data, headers } = axiosErr.response
  const detail = data?.detail ?? data?.message ?? data?.error
  const description =
    typeof detail === 'string'
      ? detail
      : Array.isArray(detail)
        ? detail
          .map((item: unknown) =>
            item && typeof item === 'object' && 'msg' in item
              ? String((item as { msg?: unknown }).msg ?? '')
              : String(item),
          )
          .filter(Boolean)
          .join('; ')
        : ''

  if (status === 401 || status === 403) {
    return new ApiError(description || 'Сессия истекла.', { kind: 'auth', status })
  }

  if (status === 429) {
    const retryAfterHeader = headers?.['retry-after']
    const retryAfter = retryAfterHeader ? Number(retryAfterHeader) : undefined
    return new ApiError(description || 'Слишком много запросов.', {
      kind: 'rate-limit',
      status,
      retryAfter: Number.isFinite(retryAfter) ? retryAfter : undefined,
    })
  }

  if (status >= 500) {
    return new ApiError(description || `Ошибка сервера: ${status}.`, { kind: 'server', status })
  }

  if (status >= 400) {
    return new ApiError(description || `Ошибка запроса: ${status}.`, { kind: 'bad-request', status })
  }

  log('unknown error at', where, error)
  return new ApiError(description || 'Неизвестная ошибка.', { kind: 'unknown', status })
}

interface RequestOptions {
  body?: unknown
  signal?: AbortSignal
  token?: string
  timeoutMs?: number
}

async function request<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { body, signal, token, timeoutMs = 15_000 } = opts
  log('POST', path, token ? '(auth)' : '(guest)')

  try {
    const { data } = await axios.post<T>(
      `${ASSISTANT_BASE}/${path.replace(/^\//, '')}`,
      body ?? {},
      {
        signal,
        timeout: timeoutMs,
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      },
    )
    return data
  } catch (error) {
    throw parseError(error, path)
  }
}

export function createAssistantChat(opts: CreateChatOptions = {}): AssistantChat {
  if (USE_MOCK) {
    log('MOCK mode active')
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

  async function createChat(token: string, signal: AbortSignal): Promise<string | number> {
    const chat = await request<{ id?: string | number }>('/assistant/chats', {
      body: companyId ? { company_id: companyId } : {},
      signal,
      token,
    })
    if (signal.aborted) throw new ApiError('Запрос отменён.', { kind: 'aborted' })
    if (!chat?.id) throw new ApiError('Сервер не вернул номер диалога.', { kind: 'server' })
    return chat.id
  }

  async function sendMessage(
    chatIdValue: string | number,
    token: string,
    content: string,
    signal: AbortSignal,
  ): Promise<AssistantApiMessage> {
    const result = await request<{
      assistant_message?: { content?: string; payload?: AssistantMessagePayload }
    }>(`/assistant/chats/${encodeURIComponent(String(chatIdValue))}/messages`, {
      body: { content },
      signal,
      token,
      timeoutMs: 180_000,
    })

    if (signal.aborted) throw new ApiError('Запрос отменён.', { kind: 'aborted' })
    if (typeof result?.assistant_message?.content !== 'string') {
      throw new ApiError('Сервер вернул некорректный ответ.', { kind: 'server' })
    }

    return {
      content: result.assistant_message.content,
      payload: result.assistant_message.payload ?? null,
    }
  }

  async function send(content: string): Promise<AssistantApiMessage> {
    if (pending) throw new ApiError('Дождитесь ответа помощника.', { status: 409, kind: 'bad-request' })
    if (typeof content !== 'string' || !content.trim() || content.length > 4000) {
      throw new ApiError('Введите сообщение длиной до 4000 символов.', { kind: 'bad-request' })
    }

    const controller = new AbortController()
    pending = controller
    const trimmed = content.trim()

    try {
      const session = await getGuestSession(controller.signal)
      if (controller.signal.aborted) throw new ApiError('Запрос отменён.', { kind: 'aborted' })

      try {
        if (chatId === null) {
          chatId = await createChat(session.accessToken, controller.signal)
        }
        return await sendMessage(chatId, session.accessToken, trimmed, controller.signal)
      } catch (err) {
        if (err instanceof ApiError && err.kind === 'auth') {
          log('auth error — recovering session')
          clearStoredSession()
          chatId = null

          const fresh = await getGuestSession(controller.signal)
          chatId = await createChat(fresh.accessToken, controller.signal)
          return await sendMessage(chatId, fresh.accessToken, trimmed, controller.signal)
        }
        throw err
      }
    } catch (err) {
      throw err instanceof ApiError ? err : new ApiError('Неизвестная ошибка.', { kind: 'unknown' })
    } finally {
      if (pending === controller) pending = null
    }
  }

  return { reset, send }
}