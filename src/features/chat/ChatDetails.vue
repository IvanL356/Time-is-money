<template>
    <Transition name="sheet">
        <div v-if="open" class="sheet" role="dialog" aria-label="Детали подбора">
            <header class="sheet__head">
                <h3 class="sheet__title">Детали подбора</h3>
                <button type="button" class="sheet__close" aria-label="Закрыть" @click="$emit('close')">
                    <i class="fa-solid fa-xmark" aria-hidden="true" />
                </button>
            </header>

            <div class="sheet__body">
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
    </Transition>
</template>

<script setup lang="ts">
import { computed } from 'vue'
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
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.sheet {
    position: absolute;
    inset: 0;
    z-index: 5;
    display: flex;
    flex-direction: column;
    background: $color-bg-surface;
}

.sheet__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 18px 8px;
    border-bottom: 1px solid $color-line;
    flex-shrink: 0;
}

.sheet__title {
    font-size: 14px;
    font-weight: 700;
    letter-spacing: -0.1px;
}

.sheet__close {
    width: 32px;
    height: 32px;
    border-radius: $radius-sm;
    display: grid;
    place-items: center;
    color: $color-ink-soft;
    font-size: 16px;
    transition:
        background $transition-base,
        color $transition-base;

    &:hover {
        background: $color-bg-muted;
        color: $color-ink;
    }
}

.sheet__body {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding: 16px 18px 20px;
    display: flex;
    flex-direction: column;
    gap: 16px;
}

.list {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 6px 12px;
    font-size: 12px;
    margin: 0;

    dt {
        color: $color-ink-soft;
    }

    dd {
        margin: 0;
        font-weight: 600;
        text-align: right;
    }
}

.missing {
    padding: 10px 12px;
    background: #fff8ec;
    border-radius: $radius-sm;
    font-size: 12px;

    ul {
        margin: 6px 0 0 16px;
        padding: 0;
        color: $color-ink;
    }

    li {
        margin-bottom: 2px;
    }
}

.missing__label {
    color: $color-warn;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}

.recs {
    display: flex;
    flex-direction: column;
    gap: 10px;
}

.rec {
    border: 1px solid $color-line;
    border-radius: $radius-sm;
    padding: 12px;
    background: $color-bg-surface;
}

.rec__name {
    font-size: 13px;
    margin-bottom: 6px;
}

.rec__stats {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    font-size: 11px;
    color: $color-ink-soft;
    margin-bottom: 8px;

    b {
        color: $color-ink;
    }
}

.rec__reasons,
.rec__warnings {
    margin: 6px 0 0 16px;
    padding: 0;
    font-size: 11px;
    line-height: 1.5;
}

.rec__reasons {
    color: $color-positive;
}

.rec__warnings {
    color: $color-warn;
}

.sheet-enter-active,
.sheet-leave-active {
    transition:
        opacity 0.22s ease,
        transform 0.22s cubic-bezier(0.32, 0.72, 0, 1);
}

.sheet-enter-from,
.sheet-leave-to {
    opacity: 0;
    transform: translateY(16px);
}

@media (prefers-reduced-motion: reduce) {

    .sheet-enter-active,
    .sheet-leave-active {
        transition: none;
    }

    .sheet-enter-from,
    .sheet-leave-to {
        opacity: 0;
        transform: none;
    }
}
</style>