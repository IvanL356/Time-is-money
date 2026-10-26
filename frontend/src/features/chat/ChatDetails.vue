<template>
    <Teleport to="body">
        <Transition name="details-modal">
            <div v-if="open" class="details-modal" role="dialog" aria-modal="true" aria-labelledby="details-title"
                @click.self="$emit('close')">
                <div class="details-modal__panel">
                    <header class="details-modal__head">
                        <h3 id="details-title" class="details-modal__title">Детали подбора</h3>
                        <button type="button" class="details-modal__close" aria-label="Закрыть" @click="$emit('close')">
                            <i class="fa-solid fa-xmark" aria-hidden="true" />
                        </button>
                    </header>

                    <div class="details-modal__body">
                        <dl v-if="extractedRows.length" class="list">
                            <template v-for="row in extractedRows" :key="row.label">
                                <dt>{{ row.label }}</dt>
                                <dd>{{ row.value }}</dd>
                            </template>
                        </dl>

                        <div v-if="missing.length" class="missing">
                            <div class="missing__label">Уточнить:</div>
                            <ul>
                                <li v-for="item in missing" :key="item">{{ item }}</li>
                            </ul>
                        </div>

                        <div v-if="recommendations.length" class="recs">
                            <article v-for="(rec, i) in recommendations" :key="i" class="rec">
                                <h4 class="rec__name">{{ rec.product?.name ?? 'Продукт' }}</h4>
                                <div class="rec__stats">
                                    <span v-if="rec.estimated_rate != null" class="rec__stat">
                                        Ставка: <b>{{ rec.estimated_rate.toFixed(1) }}%</b>
                                    </span>
                                    <span v-if="rec.monthly_payment != null" class="rec__stat">
                                        Платёж: <b>{{ formatRub(rec.monthly_payment) }}</b>
                                    </span>
                                </div>
                                <ul v-if="rec.reasons?.length" class="rec__reasons">
                                    <li v-for="(r, j) in rec.reasons" :key="j">{{ r }}</li>
                                </ul>
                                <ul v-if="rec.warnings?.length" class="rec__warnings">
                                    <li v-for="(w, j) in rec.warnings" :key="j">{{ w }}</li>
                                </ul>
                            </article>
                        </div>
                    </div>
                </div>
            </div>
        </Transition>
    </Teleport>
</template>

<script setup lang="ts">
import { computed, watch } from 'vue'
import { formatRub } from '@/lib/format'
import type { AssistantMessagePayload } from '@/types/chat'

interface Props {
    payload: AssistantMessagePayload | null
    open: boolean
}

const props = defineProps<Props>()

defineEmits<{
    close: []
}>()

interface Row {
    label: string
    value: string
}

const extractedRows = computed<Row[]>(() => {
    const e = props.payload?.extracted
    if (!e) return []
    const rows: Row[] = []
    if (e.purpose) rows.push({ label: 'Цель', value: String(e.purpose) })
    if (e.amount != null) rows.push({ label: 'Сумма', value: formatRub(Number(e.amount)) })
    if (e.term_months != null) rows.push({ label: 'Срок', value: `${e.term_months} мес.` })
    return rows
})

const missing = computed<string[]>(() => {
    const m = props.payload?.decision?.missing
    return Array.isArray(m) ? m.filter((x): x is string => typeof x === 'string') : []
})

const recommendations = computed(() => {
    const items = props.payload?.recommendations?.items
    return Array.isArray(items) ? items : []
})

watch(
    () => props.open,
    (next) => {
        if (typeof document === 'undefined') return
        document.body.style.overflow = next ? 'hidden' : ''
    },
    { immediate: true },
)
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.details-modal {
    position: fixed;
    inset: 0;
    z-index: 300;
    background: rgba(0, 0, 0, 0.5);
    backdrop-filter: blur(4px);
    -webkit-backdrop-filter: blur(4px);
    display: grid;
    place-items: center;
    padding: 20px;
}

.details-modal__panel {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    width: 100%;
    max-width: 560px;
    max-height: min(80vh, 720px);
    display: flex;
    flex-direction: column;
    overflow: hidden;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
}

.details-modal__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 18px 20px 14px;
    border-bottom: 1px solid var(--color-line);
    flex-shrink: 0;
}

.details-modal__title {
    font-size: 16px;
    font-weight: 700;
    margin: 0;
}

.details-modal__close {
    width: 32px;
    height: 32px;
    border-radius: var(--radius-sm);
    display: grid;
    place-items: center;
    color: var(--color-ink-soft);
    font-size: 16px;
    transition:
        background-color 0.15s ease,
        color 0.15s ease;

    &:hover {
        background: var(--color-bg-muted);
        color: var(--color-ink);
    }
}

.details-modal__body {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding: 18px 20px 22px;
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.list {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 8px 16px;
    font-size: 13px;
    margin: 0;

    dt {
        color: var(--color-ink-soft);
    }

    dd {
        margin: 0;
        font-weight: 600;
        text-align: right;
    }
}

.missing {
    padding: 12px 14px;
    background: var(--color-warn-soft);
    border-radius: var(--radius-sm);
    font-size: 13px;

    ul {
        margin: 8px 0 0 18px;
        padding: 0;
        color: var(--color-ink);
    }

    li {
        margin-bottom: 3px;
    }
}

.missing__label {
    color: var(--color-warn);
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}

.recs {
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.rec {
    border: 1px solid var(--color-line);
    border-radius: var(--radius-sm);
    padding: 14px;
    background: var(--color-bg-surface);
}

.rec__name {
    font-size: 14px;
    margin-bottom: 6px;
}

.rec__stats {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    font-size: 12px;
    color: var(--color-ink-soft);
    margin-bottom: 8px;

    b {
        color: var(--color-ink);
    }
}

.rec__reasons,
.rec__warnings {
    margin: 6px 0 0 18px;
    padding: 0;
    font-size: 12px;
    line-height: 1.5;
}

.rec__reasons {
    color: var(--color-positive);
}

.rec__warnings {
    color: var(--color-warn);
}

.details-modal-enter-active,
.details-modal-leave-active {
    transition: opacity 0.2s ease;

    .details-modal__panel {
        transition: transform 0.2s ease;
    }
}

.details-modal-enter-from,
.details-modal-leave-to {
    opacity: 0;

    .details-modal__panel {
        transform: translateY(12px) scale(0.98);
    }
}

@media (prefers-reduced-motion: reduce) {

    .details-modal-enter-active,
    .details-modal-leave-active,
    .details-modal-enter-active .details-modal__panel,
    .details-modal-leave-active .details-modal__panel {
        transition: none;
    }
}
</style>