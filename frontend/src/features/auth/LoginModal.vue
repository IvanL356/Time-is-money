<template>
    <Transition name="modal">
        <div v-if="open" class="login-modal" role="dialog" aria-modal="true" aria-labelledby="login-title"
            @click.self="$emit('close')">
            <div class="login-modal__panel">
                <header class="login-modal__head">
                    <h2 id="login-title" class="login-modal__title">Вход в личный кабинет</h2>
                    <button type="button" class="login-modal__close" aria-label="Закрыть" @click="$emit('close')">
                        <i class="fa-solid fa-xmark" aria-hidden="true" />
                    </button>
                </header>

                <form class="login-modal__form" @submit.prevent="onSubmit">
                    <label class="login-modal__field">
                        <span>Email</span>
                        <input v-model="email" type="email" autocomplete="email" placeholder="you@company.ru"
                            required />
                    </label>

                    <label class="login-modal__field">
                        <span>Пароль</span>
                        <input v-model="password" type="password" autocomplete="current-password" placeholder="••••••••"
                            minlength="6" required />
                    </label>

                    <p v-if="error" class="login-modal__error" role="alert">{{ error }}</p>

                    <button type="submit" class="btn btn--primary btn--block" :disabled="loading">
                        {{ loading ? 'Вход…' : 'Войти' }}
                    </button>

                    <p class="login-modal__note">
                        Демо-режим: введите любые email и пароль, чтобы продолжить.
                    </p>
                </form>
            </div>
        </div>
    </Transition>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'

interface Props {
    open: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
    close: []
}>()

const auth = useAuthStore()

const email = ref('')
const password = ref('')
const loading = ref(false)
const error = ref('')

function reset(): void {
    email.value = ''
    password.value = ''
    error.value = ''
    loading.value = false
}

watch(
    () => props.open,
    (next) => {
        if (next) reset()
    },
)

async function onSubmit(): Promise<void> {
    error.value = ''
    if (!email.value.includes('@')) {
        error.value = 'Введите корректный email.'
        return
    }
    if (password.value.length < 6) {
        error.value = 'Пароль должен содержать минимум 6 символов.'
        return
    }

    loading.value = true
    try {
        await auth.login(email.value, password.value)
        emit('close')
    } catch {
        error.value = 'Не удалось войти. Попробуйте ещё раз.'
    } finally {
        loading.value = false
    }
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.login-modal {
    position: fixed;
    inset: 0;
    z-index: 200;
    background: rgba(0, 0, 0, 0.5);
    backdrop-filter: blur(4px);
    -webkit-backdrop-filter: blur(4px);
    display: grid;
    place-items: center;
    padding: 20px;
}

.login-modal__panel {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    width: 100%;
    max-width: 420px;
    overflow: hidden;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
}

.login-modal__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 20px 20px 14px;
    border-bottom: 1px solid var(--color-line);
}

.login-modal__title {
    font-size: 18px;
    margin: 0;
}

.login-modal__close {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    color: var(--color-ink-soft);
    font-size: 16px;
    display: grid;
    place-items: center;
    transition: background-color 0.15s ease;

    &:hover {
        background: var(--color-bg-muted);
        color: var(--color-ink);
    }
}

.login-modal__form {
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
}

.login-modal__field {
    display: flex;
    flex-direction: column;
    gap: 6px;

    span {
        font-size: 12px;
        color: var(--color-ink-soft);
        font-weight: 500;
    }

    input {
        padding: 11px 12px;
        background: var(--color-bg-muted);
        border: 1px solid var(--color-line);
        border-radius: var(--radius-sm);
        font-size: 14px;
        color: var(--color-ink);
        transition: border-color 0.15s ease;

        &:focus {
            outline: none;
            border-color: var(--color-accent);
        }
    }
}

.login-modal__error {
    padding: 8px 12px;
    border-radius: var(--radius-sm);
    background: var(--color-negative-soft);
    color: var(--color-negative);
    font-size: 12px;
}

.login-modal__note {
    font-size: 11px;
    color: var(--color-ink-soft);
    text-align: center;
    margin-top: 4px;
}

.modal-enter-active,
.modal-leave-active {
    transition: opacity 0.2s ease;

    .login-modal__panel {
        transition: transform 0.2s ease;
    }
}

.modal-enter-from,
.modal-leave-to {
    opacity: 0;

    .login-modal__panel {
        transform: translateY(12px) scale(0.98);
    }
}
</style>