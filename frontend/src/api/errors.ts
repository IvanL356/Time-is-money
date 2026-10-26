export type ApiErrorKind =
    | 'network'
    | 'timeout'
    | 'auth'
    | 'rate-limit'
    | 'server'
    | 'bad-request'
    | 'aborted'
    | 'unknown'

interface ApiErrorOptions {
    status?: number
    kind?: ApiErrorKind
    retryAfter?: number
}

export class ApiError extends Error {
    status: number
    kind: ApiErrorKind
    retryAfter?: number

    constructor(message: string, opts: ApiErrorOptions = {}) {
        super(message)
        this.name = 'ApiError'
        this.status = opts.status ?? 0
        this.kind = opts.kind ?? 'unknown'
        this.retryAfter = opts.retryAfter
    }
}

export function isApiError(err: unknown): err is ApiError {
    return err instanceof ApiError
}

export function isRetryable(err: unknown): boolean {
    if (!isApiError(err)) return false
    return err.kind === 'network' || err.kind === 'timeout' || err.kind === 'server' || err.kind === 'rate-limit'
}

export const ERROR_LABELS: Record<ApiErrorKind, string> = {
    network: 'Нет соединения с сервером',
    timeout: 'Сервер не отвечает',
    auth: 'Сессия истекла',
    'rate-limit': 'Слишком много запросов',
    server: 'Ошибка сервера',
    'bad-request': 'Некорректный запрос',
    aborted: 'Запрос отменён',
    unknown: 'Неизвестная ошибка',
}

export const ERROR_HINTS: Record<ApiErrorKind, string> = {
    network: 'Проверьте подключение к интернету и адрес сервера.',
    timeout: 'Попробуйте позже - возможно, сервер перегружен.',
    auth: 'Повторите запрос - сессия будет восстановлена автоматически.',
    'rate-limit': 'Подождите немного и повторите.',
    server: 'Попробуйте через минуту.',
    'bad-request': 'Проверьте данные и попробуйте ещё раз.',
    aborted: 'Запрос был отменён.',
    unknown: 'Попробуйте повторить запрос.',
}