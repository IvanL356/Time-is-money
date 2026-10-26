<template>
    <div class="modal-overlay" @click.self="$emit('close')">
        <div class="modal">
            <header class="modal__head">
                <h2 class="modal__title">Решение по заявке</h2>
                <button class="modal__close" @click="$emit('close')">×</button>
            </header>

            <form @submit.prevent="onSubmit" class="modal__form">
                <label class="field">
                    <span>Исход</span>
                    <select v-model="outcome">
                        <option value="approve">Одобрить на запрошенных условиях</option>
                        <option value="approve_with_changes">Одобрить с изменениями</option>
                        <option value="reject">Отказать</option>
                        <option value="request_info">Запросить уточнения</option>
                    </select>
                </label>

                <div v-if="outcome === 'approve_with_changes'" class="offer-fields">
                    <p class="offer-hint">Измените хотя бы одно поле, иначе выберите «Одобрить».</p>

                    <label class="field">
                        <span>Сумма (₽)</span>
                        <input v-model.number="offer.amount" type="number" required />
                    </label>
                    <label class="field">
                        <span>Срок (мес.)</span>
                        <input v-model.number="offer.term_months" type="number" required />
                    </label>
                    <label class="field">
                        <span>Ставка (%)</span>
                        <input v-model.number="offer.rate" type="number" step="0.1" required />
                        <small v-if="app.currentApplication?.estimate" class="field-hint">
                            Допустимо: от {{ app.currentApplication.estimate.rate_from }}% до {{
                                app.currentApplication.estimate.rate_to }}%
                        </small>
                    </label>
                </div>

                <label class="field">
                    <span>Обоснование (увидит клиент)</span>
                    <textarea v-model="comment" rows="3" placeholder="Например: Одобряем с уменьшенной суммой..."
                        required minlength="10"></textarea>
                </label>

                <p v-if="error" class="error-msg">{{ error }}</p>

                <div class="modal__actions">
                    <button type="button" class="btn" @click="$emit('close')">Отмена</button>
                    <button type="submit" class="btn btn--primary" :disabled="loading">
                        {{ loading ? 'Сохранение...' : 'Подтвердить решение' }}
                    </button>
                </div>
            </form>
        </div>
    </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useApplicationStore } from '@/stores/application'

const props = defineProps<{ applicationId: string }>()
const emit = defineEmits(['close'])

const app = useApplicationStore()
const router = useRouter()

const outcome = ref('approve')
const comment = ref('')
const loading = ref(false)
const error = ref('')

const offer = ref({
    amount: 0,
    term_months: 0,
    rate: 0
})

watch(() => app.currentApplication, (newApp) => {
    if (newApp) {
        offer.value.amount = newApp.amount || 0
        offer.value.term_months = newApp.term_months || 0
        offer.value.rate = newApp.decision?.offer?.rate || newApp.estimate?.rate_from || 19.5
    }
}, { immediate: true })

async function onSubmit() {
    error.value = ''
    if (comment.value.length < 10) {
        error.value = 'Обоснование должно быть не короче 10 символов.'
        return
    }

    if (outcome.value === 'approve_with_changes') {
        const appData = app.currentApplication
        if (!appData) return
        if (
            offer.value.amount === appData.amount &&
            offer.value.term_months === appData.term_months
        ) {
            error.value = 'Условия не изменены. Выберите «Одобрить» или поменяйте сумму/срок.'
            return
        }
    }

    loading.value = true
    try {
        const payload: any = {
            outcome: outcome.value,
            comment: comment.value,
        }

        if (outcome.value === 'approve_with_changes') {
            payload.offer = {
                amount: offer.value.amount,
                term_months: offer.value.term_months,
                rate: offer.value.rate
            }
        }

        await app.makeDecision(props.applicationId, payload)
        emit('close')
        router.push({ name: 'manager.queue' })
    } catch (e: any) {
        const backendError = e.response?.data
        if (backendError?.issues && backendError.issues.length > 0) {
            error.value = backendError.issues.map((i: any) => i.message).join('\n')
        } else {
            error.value = backendError?.detail || 'Ошибка при отправке решения'
        }
    } finally {
        loading.value = false
    }
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.modal-overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.5);
    display: grid;
    place-items: center;
    z-index: 1000;
    backdrop-filter: blur(4px);
}

.modal {
    background: var(--color-bg-surface);
    border-radius: var(--radius-lg);
    width: 100%;
    max-width: 500px;
    overflow: hidden;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.2);
}

.modal__head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 20px 24px;
    border-bottom: 1px solid var(--color-line);
}

.modal__title {
    font-size: 18px;
    margin: 0;
}

.modal__close {
    font-size: 24px;
    color: var(--color-ink-soft);
    border: none;
    background: none;
    cursor: pointer;
}

.modal__form {
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    max-height: 80vh;
    overflow-y: auto;
}

.field {
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.field span {
    font-size: 12px;
    color: var(--color-ink-soft);
}

.field select,
.field textarea,
.field input {
    padding: 10px 12px;
    border: 1px solid var(--color-line);
    border-radius: var(--radius-sm);
    background: var(--color-bg-muted);
    font-size: 14px;
    font-family: inherit;
    resize: vertical;
}

.field select:focus,
.field textarea:focus,
.field input:focus {
    outline: none;
    border-color: var(--color-accent);
}

.offer-fields {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 16px;
    background: var(--color-warn-soft);
    border-radius: var(--radius-md);
    border: 1px solid var(--color-warn);
}

.offer-hint {
    font-size: 12px;
    color: var(--color-warn);
    margin-bottom: 4px;
    font-weight: 500;
}

.error-msg {
    color: var(--color-negative);
    font-size: 13px;
    background: var(--color-negative-soft);
    padding: 10px;
    border-radius: var(--radius-sm);
}

.modal__actions {
    display: flex;
    justify-content: flex-end;
    gap: 12px;
    margin-top: 8px;
}

.field-hint {
    font-size: 11px;
    color: var(--color-warn);
    margin-top: 2px;
}
</style>