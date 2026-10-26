<template>
    <section class="audit-view">
        <header class="audit-view__head">
            <div>
                <h1 class="audit-view__title">Журнал аудита</h1>
                <p class="audit-view__sub">Все действия в системе. Журнал защищен цепочкой хешей.</p>
            </div>
            <button class="btn btn--primary" @click="verifyChain" :disabled="auditStore.verifying">
                {{ auditStore.verifying ? 'Проверка...' : 'Проверить целостность' }}
            </button>
        </header>

        <div v-if="auditStore.verifyResult" class="alert" :class="auditStore.verifyResult.intact ? 'alert--success' : 'alert--error'">
            <b>{{ auditStore.verifyResult.intact ? 'Цепочка цела' : 'Цепочка нарушена!' }}</b>
            <p>Проверено записей: {{ auditStore.verifyResult.checked }}. Последний хеш: {{ auditStore.verifyResult.last_hash?.slice(0, 12)
                }}...</p>
        </div>

        <div class="card">
            <table class="audit-table">
                <thead>
                    <tr>
                        <th>Время</th>
                        <th>Кто</th>
                        <th>Действие</th>
                        <th>Объект</th>
                        <th>Причина</th>
                        <th>Хеш</th>
                    </tr>
                </thead>
                <tbody>
                    <tr v-for="record in auditStore.records" :key="record.id">
                        <td>{{ formatDateTime(record.occurred_at) }}</td>
                        <td>
                            <span class="badge" :class="`badge--${record.actor}`">{{ record.actor }}</span>
                            <small>{{ record.actor_role }}</small>
                        </td>
                        <td><b>{{ record.action }}</b></td>
                        <td>{{ record.entity_type }} #{{ record.entity_id.slice(0, 8) }}</td>
                        <td>{{ record.reason || '—' }}</td>
                        <td class="mono" :title="record.hash">{{ record.hash.slice(0, 8) }}...</td>
                    </tr>
                </tbody>
            </table>
        </div>
    </section>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useAuditStore } from '@/stores/audit'
import { formatDateTime } from '@/lib/format'

const auditStore = useAuditStore()

onMounted(() => {
    auditStore.fetchAudit()
})

function verifyChain() {
    auditStore.verifyChain()
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.audit-view {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 24px;
}

.audit-view__head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
}

.audit-view__title {
    font-size: 32px;
    margin-bottom: 6px;
}

.audit-view__sub {
    font-size: 14px;
    color: var(--color-ink-soft);
}

.card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
    overflow-x: auto;
}

.audit-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
}

.audit-table th {
    text-align: left;
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-line);
    color: var(--color-ink-soft);
    font-weight: 500;
    font-size: 12px;
}

.audit-table td {
    padding: 16px;
    border-bottom: 1px solid var(--color-line);
}

.audit-table tr:last-child td {
    border-bottom: 0;
}

.badge {
    display: inline-block;
    padding: 2px 6px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
    margin-right: 6px;
}

.badge--client {
    background: #e3f2fd;
    color: #0d47a1;
}

.badge--bank {
    background: #f3e5f5;
    color: #7b1fa2;
}

.badge--system {
    background: #f5f5f5;
    color: #616161;
}

small {
    color: var(--color-ink-soft);
    font-size: 11px;
}

.mono {
    font-family: monospace;
    color: var(--color-ink-soft);
}

.alert {
    padding: 16px;
    border-radius: var(--radius-md);
    font-size: 14px;
}

.alert--success {
    background: var(--color-positive-soft);
    color: var(--color-positive);
    border: 1px solid var(--color-positive);
}

.alert--error {
    background: var(--color-negative-soft);
    color: var(--color-negative);
    border: 1px solid var(--color-negative);
}
</style>