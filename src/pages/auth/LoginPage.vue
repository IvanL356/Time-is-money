<template>
    <div class="login-page">
        <div class="login-page__card">
            <h1 class="login-page__title">Вход в кабинет</h1>
            <p class="login-page__sub">Используйте тестовые аккаунты из TEST_DATA.md</p>

            <form @submit.prevent="onSubmit" class="login-page__form">
                <label>
                    <span>Email</span>
                    <input v-model="email" type="email" required placeholder="owner@demo.alfa-credit.test" />
                </label>
                <label>
                    <span>Пароль</span>
                    <input v-model="password" type="password" required placeholder="demo-alfa-future" />
                </label>

                <p v-if="error" class="login-page__error">{{ error }}</p>

                <button type="submit" class="btn btn--primary btn--block" :disabled="auth.loading">
                    {{ auth.loading ? 'Вход...' : 'Войти' }}
                </button>
            </form>
        </div>
    </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const email = ref('owner@demo.alfa-credit.test')
const password = ref('demo-alfa-future')
const error = ref('')

async function onSubmit() {
    error.value = ''
    try {
        await auth.login(email.value, password.value)
        const redirect = route.query.redirect as string
        if (redirect) {
            router.push(redirect)
        } else {
            if (auth.role === 'manager') router.push({ name: 'manager.queue' })
            else if (auth.role === 'analyst') router.push({ name: 'analyst.audit' })
            else router.push({ name: 'client.dashboard' })
        }
    } catch (err: any) {
        error.value = err.response?.data?.detail || 'Ошибка входа. Проверьте логин и пароль.'
    }
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.login-page {
    min-height: 100vh;
    display: grid;
    place-items: center;
    background: var(--color-bg-app);
    padding: 20px;
}

.login-page__card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 32px;
    width: 100%;
    max-width: 400px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.05);
}

.login-page__title {
    font-size: 24px;
    margin-bottom: 8px;
}

.login-page__sub {
    font-size: 13px;
    color: var(--color-ink-soft);
    margin-bottom: 24px;
}

.login-page__form {
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.login-page__form label {
    display: flex;
    flex-direction: column;
    gap: 6px;

    span {
        font-size: 12px;
        color: var(--color-ink-soft);
    }

    input {
        padding: 10px 12px;
        border: 1px solid var(--color-line);
        border-radius: var(--radius-sm);
        background: var(--color-bg-muted);
        font-size: 14px;

        &:focus {
            outline: none;
            border-color: var(--color-accent);
        }
    }
}

.login-page__error {
    padding: 10px;
    background: var(--color-negative-soft);
    color: var(--color-negative);
    border-radius: var(--radius-sm);
    font-size: 13px;
}
</style>