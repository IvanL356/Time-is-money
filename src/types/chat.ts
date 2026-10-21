export interface AssistantExtracted {
    amount?: number | null
    term_months?: number | null
    purpose?: string | null
    [key: string]: unknown
}

export interface AssistantDecision {
    missing?: string[] | null
    [key: string]: unknown
}

export interface AssistantRecommendation {
    product?: { name?: string } | null
    estimated_rate?: number | null
    monthly_payment?: number | null
    reasons?: string[] | null
    warnings?: string[] | null
}

export interface AssistantMessagePayload {
    extracted?: AssistantExtracted | null
    business?: Record<string, unknown> | null
    decision?: AssistantDecision | null
    recommendations?: { items?: AssistantRecommendation[] | null } | null
    agent?: string
    [key: string]: unknown
}

export interface AssistantMessage {
    content: string
    payload?: AssistantMessagePayload | null
}

export type ChatRole = 'user' | 'bot'
export type ChatMessageStatus = 'sent' | 'pending' | 'error'

export interface ChatMessage {
    id: string
    role: ChatRole
    content: string
    payload?: AssistantMessagePayload | null
    status: ChatMessageStatus
}

export interface AssistantApiMessage {
    content: string
    payload?: AssistantMessagePayload | null
}

export interface AssistantChat {
    reset(): void
    send(content: string): Promise<AssistantApiMessage>
}

export interface CreateChatOptions {
    companyId?: string | number
}