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

                <label class="field">
                    <span>Обоснование (увидит клиент)</span>
                    <textarea v-model="comment" rows="3"
                        placeholder="Например: Клиент имеет хорошую историю, но запрошенная сумма превышает лимит..."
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
import { ref } from 'vue'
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

async function onSubmit() {
    error.value = ''
    if (comment.value.length < 10) {
        error.value = 'Обоснование должно быть не короче 10 символов.'
        return
    }

    loading.value = true
    try {
        await app.makeDecision(props.applicationId, {
            outcome: outcome.value,
            comment: comment.value,
        })
        emit('close')
        router.push({ name: 'manager.queue' })
    } catch (e) {
        error.value = 'Ошибка при отправке решения'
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
.field textarea {
    padding: 10px 12px;
    border: 1px solid var(--color-line);
    border-radius: var(--radius-sm);
    background: var(--color-bg-muted);
    font-size: 14px;
    font-family: inherit;
    resize: vertical;
}

.field select:focus,
.field textarea:focus {
    outline: none;
    border-color: var(--color-accent);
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
</style>