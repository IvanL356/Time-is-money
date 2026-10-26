<template>
    <div class="chat" :aria-busy="chat.isBusy">
        <div class="chat__overlay-area">
            <header class="chat__head">
                <div class="chat__avatar" aria-hidden="true">А</div>
                <div class="chat__heading">
                    <b>{{ title }}</b>
                    <small>{{ statusText }}</small>
                </div>
                <button type="button" class="chat__reset btn btn--sm" aria-label="Начать новый диалог" @click="onReset">
                    Новый диалог
                </button>
            </header>

            <p v-if="contextText" class="chat__context">{{ contextText }}</p>

            <div class="chat__messages-wrap">
                <div ref="messagesRef" class="chat__messages" role="log" aria-live="polite" @scroll.passive="onScroll">
                    <div v-for="msg in chat.messages" :key="msg.id" class="msg"
                        :class="[`msg--${msg.role}`, `msg--${msg.status}`]"
                        :aria-label="msg.role === 'user' ? 'Вы' : 'ИИ-помощник'">
                        <template v-if="msg.status === 'pending'">
                            <span class="msg__pending-label">Готовлю ответ</span>
                            <span class="msg__typing" aria-hidden="true">
                                <span /><span /><span />
                            </span>
                        </template>
                        <template v-else>{{ msg.content }}</template>
                    </div>
                </div>

                <Transition name="chat-arrow">
                    <button v-if="showScrollDown" type="button" class="chat__scroll-down"
                        :aria-label="newCount > 0 ? `К новым сообщениям (${newCount})` : 'К последним сообщениям'"
                        @click="scrollToBottomSmooth">
                        <i class="fa-solid fa-arrow-down" aria-hidden="true" />
                        <span v-if="newCount > 0" class="chat__scroll-down-badge">
                            {{ newCount > 9 ? '9+' : newCount }}
                        </span>
                    </button>
                </Transition>

                <ChatDetails v-if="showDetails" :payload="chat.payload" :open="detailsOpen" @close="closeDetails" />
            </div>
        </div>

        <Transition name="fade">
            <div v-if="isSubmitting" class="chat__submit-checklist">
                <div class="chat__submit-title">Заявка: Кредит по расчёту</div>
                <ul class="chat__submit-steps">
                    <li :class="{ 'is-done': submitSteps >= 1 }">
                        <i :class="submitSteps >= 1 ? 'fa-solid fa-circle-check' : 'fa-regular fa-circle'" />
                        Параметры кредита зафиксированы
                    </li>
                    <li :class="{ 'is-done': submitSteps >= 2 }">
                        <i :class="submitSteps >= 2 ? 'fa-solid fa-circle-check' : 'fa-regular fa-circle'" />
                        Выписка и отчётность приложены к заявке
                    </li>
                    <li :class="{ 'is-done': submitSteps >= 3 }">
                        <i :class="submitSteps >= 3 ? 'fa-solid fa-circle-check' : 'fa-regular fa-circle'" />
                        Рассчитана долговая нагрузка
                    </li>
                    <li :class="{ 'is-done': submitSteps >= 4 }">
                        <i :class="submitSteps >= 4 ? 'fa-solid fa-circle-check' : 'fa-regular fa-circle'" />
                        Заявка отправлена на рассмотрение
                    </li>
                </ul>
            </div>
        </Transition>

        <button v-if="showDetails && hasDetailsContent" type="button" class="chat__details-toggle"
            :class="{ 'chat__details-toggle--active': detailsOpen }" :aria-expanded="detailsOpen"
            @click="toggleDetails">
            <i class="fa-solid fa-list-check" aria-hidden="true" />
            <span>{{ detailsOpen ? 'Скрыть детали' : 'Детали подбора' }}</span>
            <span v-if="hasUnseenDetails && recommendationsCount > 0 && !detailsOpen"
                class="chat__details-toggle-badge">
                {{ recommendationsCount > 9 ? '9+' : recommendationsCount }}
            </span>
        </button>

        <div v-if="chips.length" class="chat__chips" aria-label="Примеры вопросов">
            <button v-for="chip in chips" :key="chip" type="button" class="chat__chip"
                :disabled="chat.isBusy || !online" @click="onChipClick(chip)">
                {{ chip }}
            </button>
        </div>

        <div v-if="chat.lastFailed" class="chat__retry-block">
            <button type="button" class="btn btn--sm" :disabled="chat.isBusy || !online" @click="chat.retry">
                Повторить запрос
            </button>
            <p v-if="retryHint" class="chat__retry-hint">{{ retryHint }}</p>
        </div>

        <p v-if="!online" class="chat__offline" role="status">
            <i class="fa-solid fa-wifi" aria-hidden="true" />
            Нет подключения к интернету
        </p>

        <div class="chat__action-buttons">
            <button type="button" class="btn btn--primary btn--block" @click="startSubmission"
                :disabled="chat.isBusy || isSubmitting">
                <i class="fa-solid fa-paper-plane" /> Отправить заявку на рассмотрение
            </button>
            <button type="button" class="btn btn--block" @click="$emit('change-conditions')" :disabled="chat.isBusy">
                <i class="fa-solid fa-sliders" /> Изменить условия в калькуляторе
            </button>
        </div>

        <form class="chat__composer" @submit.prevent="onSubmit">
            <input ref="inputRef" v-model="input" type="text" :placeholder="placeholder"
                :disabled="chat.isBusy || !online" aria-label="Сообщение ИИ-помощнику" maxlength="4000"
                autocomplete="off" @keydown="onKeydown" @compositionstart="composing = true"
                @compositionend="composing = false" />
            <button type="submit" :disabled="chat.isBusy || !online || !input.trim()" aria-label="Отправить сообщение">
                <i class="fa-solid fa-arrow-up" aria-hidden="true" />
            </button>
        </form>
    </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useChatStore } from '@/stores/chat'
import ChatDetails from './ChatDetails.vue'
import { useOnline } from '@vueuse/core'
import { ERROR_HINTS } from '@/api/errors'

const online = useOnline()

interface Props {
    title?: string
    placeholder?: string
    contextText?: string
    chips?: string[]
    showDetails?: boolean
    greeting?: string
    companyId?: string | number
}

const props = withDefaults(defineProps<Props>(), {
    title: 'ИИ-помощник',
    placeholder: 'На что нужны деньги?',
    chips: () => [],
    showDetails: true,
})

const emit = defineEmits<{
    'change-conditions': []
    'submit-application': []
}>()

const chat = useChatStore()
const input = ref('')
const composing = ref(false)
const messagesRef = ref<HTMLElement | null>(null)
const inputRef = ref<HTMLInputElement | null>(null)

const isAtBottom = ref(true)
const newCount = ref(0)
const detailsOpen = ref(false)
const hasUnseenDetails = ref(false)

const isSubmitting = ref(false)
const submitSteps = ref(0)

const showScrollDown = computed(() => !isAtBottom.value || newCount.value > 0)

const hasDetailsContent = computed(() => {
    const p = chat.payload
    if (!p) return false
    const hasExtracted =
        p.extracted &&
        (p.extracted.purpose != null || p.extracted.amount != null || p.extracted.term_months != null)
    const hasMissing = Array.isArray(p.decision?.missing) && p.decision!.missing!.length > 0
    const hasRecs = Array.isArray(p.recommendations?.items) && p.recommendations!.items!.length > 0
    return Boolean(hasExtracted || hasMissing || hasRecs)
})

const retryHint = computed(() => {
    if (!chat.errorKind) return ''
    return ERROR_HINTS[chat.errorKind]
})

const recommendationsCount = computed(() => {
    const items = chat.payload?.recommendations?.items
    return Array.isArray(items) ? items.length : 0
})

const statusText = computed(() => {
    if (chat.isBusy) return 'Готовлю ответ'
    if (chat.status === 'error') return 'Ответ не получен'
    if (chat.status === 'ready') return 'Можно продолжить диалог'
    return 'Готов к диалогу'
})

function isScrolledToBottom(el: HTMLElement): boolean {
    return el.scrollHeight - el.scrollTop - el.clientHeight < 24
}

function onScroll(): void {
    const el = messagesRef.value
    if (!el) return
    const atBottom = isScrolledToBottom(el)
    isAtBottom.value = atBottom
    if (atBottom) newCount.value = 0
}

function scrollToBottom(behavior: ScrollBehavior = 'auto'): void {
    nextTick(() => {
        const el = messagesRef.value
        if (el) el.scrollTo({ top: el.scrollHeight, behavior })
        isAtBottom.value = true
        newCount.value = 0
    })
}

function scrollToBottomSmooth(): void {
    scrollToBottom('smooth')
}

const finishedBotCount = computed(
    () => chat.messages.filter((m) => m.role === 'bot' && m.status !== 'pending').length,
)

const lastUserMessageId = computed(() => {
    const userMsgs = chat.messages.filter((m) => m.role === 'user')
    return userMsgs[userMsgs.length - 1]?.id ?? null
})

function initChat(): void {
    chat.init({
        greeting: props.greeting,
        companyId: props.companyId,
    })
    detailsOpen.value = false
    hasUnseenDetails.value = false
    scrollToBottom()
}

async function submitText(text: string): Promise<void> {
    const trimmed = text.trim()
    if (!trimmed || chat.isBusy || !online.value) return
    input.value = ''
    await chat.send(trimmed)
}

async function startSubmission() {
    if (isSubmitting.value) return
    isSubmitting.value = true
    submitSteps.value = 1

    await new Promise(r => setTimeout(r, 600))
    submitSteps.value = 2
    await new Promise(r => setTimeout(r, 600))
    submitSteps.value = 3
    await new Promise(r => setTimeout(r, 600))
    submitSteps.value = 4

    await new Promise(r => setTimeout(r, 1000))

    isSubmitting.value = false
    submitSteps.value = 0

    emit('submit-application')
}

function onSubmit(): void {
    void submitText(input.value)
}

function onKeydown(e: KeyboardEvent): void {
    if (e.key === 'Enter' && !composing.value && !e.isComposing) {
        e.preventDefault()
        onSubmit()
    }
}

function onChipClick(text: string): void {
    void submitText(text)
}

function onReset(): void {
    chat.reset({ greeting: props.greeting, companyId: props.companyId })
    detailsOpen.value = false
    hasUnseenDetails.value = false
    scrollToBottom()
    inputRef.value?.focus()
}

function toggleDetails(): void {
    detailsOpen.value = !detailsOpen.value
    if (detailsOpen.value) hasUnseenDetails.value = false
}

function closeDetails(): void {
    detailsOpen.value = false
}

function onEscape(e: KeyboardEvent): void {
    if (e.key === 'Escape' && detailsOpen.value) closeDetails()
}

watch(lastUserMessageId, (next, prev) => {
    if (!next || next === prev) return
    isAtBottom.value = true
    newCount.value = 0
    scrollToBottom('smooth')
})

watch(finishedBotCount, (next, prev) => {
    if (prev == null) return
    const added = next - prev
    if (added <= 0) return
    if (isAtBottom.value) {
        scrollToBottom('smooth')
    } else {
        newCount.value += added
    }
})

watch(
    () => chat.payload,
    (next) => {
        if (!next) return
        if (hasDetailsContent.value && !detailsOpen.value) {
            hasUnseenDetails.value = true
        }
    },
)

watch(
    () => props.companyId,
    () => initChat(),
)

onMounted(() => {
    initChat()
    window.addEventListener('resize', onScroll, { passive: true })
    window.addEventListener('keydown', onEscape)
})

onBeforeUnmount(() => {
    window.removeEventListener('resize', onScroll)
    window.removeEventListener('keydown', onEscape)
})

defineExpose({
    sendMessage: submitText,
    scrollToBottom,
})
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.chat {
    display: flex;
    flex-direction: column;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    overflow: hidden;
    max-height: min(720px, calc(100vh - 120px));
    min-height: 500px;
}

.chat__overlay-area {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.chat__head {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 18px 18px 14px;
    border-bottom: 1px solid var(--color-line);
    flex-shrink: 0;
    background: var(--color-bg-surface);
}

.chat__avatar {
    width: 36px;
    height: 36px;
    flex: 0 0 36px;
    border-radius: 11px;
    background: var(--color-accent);
    color: #fff;
    display: grid;
    place-items: center;
    font-size: 22px;
    font-weight: 800;
}

.chat__heading {
    flex: 1;
    min-width: 0;

    b {
        display: block;
        font-size: 15px;
        letter-spacing: -0.2px;
    }

    small {
        display: block;
        margin-top: 2px;
        color: var(--color-ink-soft);
        font-size: 11px;

        &::before {
            content: '';
            display: inline-block;
            width: 5px;
            height: 5px;
            margin-right: 5px;
            border-radius: 50%;
            background: var(--color-positive);
            vertical-align: 1px;
        }
    }
}

.chat[aria-busy='true'] .chat__heading small::before {
    background: var(--color-warn);
}

.chat__context {
    margin: 0 18px;
    padding: 10px 0;
    color: var(--color-ink-soft);
    font-size: 11.5px;
    line-height: 1.5;
    border-bottom: 1px solid var(--color-line);
    flex-shrink: 0;
}

.chat__messages-wrap {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
}

.chat__messages {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 16px 18px;
    overflow-y: auto;
    overscroll-behavior-y: auto;
    scroll-behavior: smooth;

    @media (prefers-reduced-motion: reduce) {
        scroll-behavior: auto;
    }
}

.msg {
    max-width: 94%;
    padding: 12px 14px;
    border-radius: 12px;
    font-size: 13px;
    line-height: 1.55;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.msg--bot {
    background: var(--color-bg-muted);
    align-self: flex-start;
    border-bottom-left-radius: 4px;
}

.msg--user {
    background: var(--color-accent-soft);
    align-self: flex-end;
    border-bottom-right-radius: 4px;
}

.msg--pending {
    display: flex;
    align-items: center;
    gap: 12px;
    color: var(--color-ink-soft);
}

.msg--error {
    border: 1px solid var(--color-negative-soft);
    background: var(--color-negative-soft);
    color: var(--color-negative);
}

.msg__pending-label {
    font-size: 12px;
}

.msg__typing {
    display: inline-flex;
    gap: 4px;

    span {
        width: 5px;
        height: 5px;
        border-radius: 50%;
        background: var(--color-ink-soft);
        animation: chat-typing 1s infinite;

        &:nth-child(2) {
            animation-delay: 0.15s;
        }

        &:nth-child(3) {
            animation-delay: 0.3s;
        }
    }
}

@keyframes chat-typing {
    50% {
        opacity: 0.3;
    }
}

.chat__scroll-down {
    position: absolute;
    right: 18px;
    bottom: 14px;
    width: 40px;
    height: 40px;
    border-radius: 50%;
    background: var(--color-negative);
    color: #fff;
    display: grid;
    place-items: center;
    font-size: 14px;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.18);
    cursor: pointer;
    transition:
        background var(--transition-base),
        transform var(--transition-base);
    z-index: 4;

    &:hover {
        background: var(--color-negative);
        transform: translateY(-1px);
    }

    &:active {
        transform: translateY(0);
    }
}

.chat__scroll-down-badge {
    position: absolute;
    top: -4px;
    right: -4px;
    min-width: 18px;
    height: 18px;
    padding: 0 5px;
    border-radius: 9px;
    background: var(--color-accent);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    display: grid;
    place-items: center;
    line-height: 1;
}

.chat-arrow-enter-active,
.chat-arrow-leave-active {
    transition:
        opacity 0.18s ease,
        transform 0.18s ease;
}

.chat-arrow-enter-from,
.chat-arrow-leave-to {
    opacity: 0;
    transform: translateY(6px) scale(0.9);
}

.chat__details-toggle {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    align-self: flex-start;
    margin: 10px 18px 0;
    padding: 7px 12px;
    border: 1px solid var(--color-line);
    border-radius: 999px;
    background: var(--color-bg-surface);
    color: var(--color-ink-soft);
    font-size: 11.5px;
    font-weight: 500;
    cursor: pointer;
    flex-shrink: 0;
    transition:
        color var(--transition-base),
        border-color var(--transition-base),
        background var(--transition-base);

    i {
        font-size: 11px;
    }

    &:hover {
        color: var(--color-ink);
        border-color: var(--color-line);
    }

    &--active {
        background: var(--color-ink);
        border-color: var(--color-ink);
        color: #fff;

        &:hover {
            color: #fff;
            border-color: var(--color-ink);
        }
    }
}

.chat__details-toggle-badge {
    min-width: 18px;
    height: 18px;
    padding: 0 5px;
    border-radius: 9px;
    background: var(--color-accent);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    display: grid;
    place-items: center;
    line-height: 1;
}

.chat__chips {
    display: flex;
    flex-wrap: wrap;
    gap: 7px;
    padding: 10px 18px 14px;
    flex-shrink: 0;
}

.chat__chip {
    padding: 8px 10px;
    border: 1px solid var(--color-line);
    border-radius: var(--radius-sm);
    background: var(--color-bg-surface);
    color: var(--color-ink-soft);
    font-size: 11px;
    text-align: left;
    cursor: pointer;
    transition:
        color var(--transition-base),
        border-color var(--transition-base);

    &:hover:not(:disabled) {
        color: var(--color-ink);
        border-color: var(--color-line);
    }

    &:disabled {
        opacity: 0.5;
        cursor: default;
    }
}

.chat__retry {
    margin: 0 18px 12px;
    align-self: flex-start;
    flex-shrink: 0;
}

.chat__composer {
    display: flex;
    gap: 8px;
    padding: 14px 18px 18px;
    border-top: 1px solid var(--color-line);
    flex-shrink: 0;
    background: var(--color-bg-surface);
}

.chat__composer input {
    flex: 1;
    min-width: 0;
    min-height: 44px;
    padding: 11px 12px;
    background: var(--color-bg-muted);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-md);
    font-size: 13px;
    transition: border-color var(--transition-base);

    &:focus {
        outline: none;
        border-color: var(--color-accent);
    }
}

.chat__composer button {
    width: 44px;
    flex-shrink: 0;
    border-radius: var(--radius-md);
    background: var(--color-accent);
    color: #fff;
    transition: background var(--transition-base);

    &:hover:not(:disabled) {
        background: var(--color-accent-dark);
    }

    &:disabled {
        opacity: 0.5;
    }
}

.chat__offline {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 18px;
    padding: 10px 12px;
    border-radius: var(--radius-sm);
    background: var(--color-warn-soft);
    color: var(--color-warn);
    font-size: 12px;

    i {
        font-size: 11px;
    }
}

.chat__retry-block {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    margin: 0 18px 12px;
    flex-shrink: 0;
}

.chat__retry-hint {
    font-size: 11px;
    color: var(--color-ink-soft);
    flex: 1;
}

.chat__submit-checklist {
    margin: 0 18px 16px;
    padding: 16px;
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-md);
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);
}

.chat__submit-title {
    font-size: 13px;
    font-weight: 700;
    margin-bottom: 12px;
    color: var(--color-ink);
}

.chat__submit-steps {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 10px;

    li {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 12px;
        color: var(--color-ink-soft);
        transition: color 0.3s ease;

        i {
            font-size: 14px;
            transition: color 0.3s ease;
        }

        &.is-done {
            color: var(--color-ink);

            i {
                color: var(--color-positive);
            }
        }
    }
}

.chat__action-buttons {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 18px 5px;
    flex-shrink: 0;
}

.fade-enter-active,
.fade-leave-active {
    transition: opacity 0.3s ease, transform 0.3s ease;
}

.fade-enter-from,
.fade-leave-to {
    opacity: 0;
    transform: translateY(10px);
}

@media (prefers-reduced-motion: reduce) {
    .msg__typing span {
        animation: none;
    }
}
</style>