<template>
    <section class="manager-queue">
        <header class="manager-queue__head">
            <h1 class="manager-queue__title">Очередь заявок</h1>
            <p class="manager-queue__sub">Заявки, требующие ручной проверки</p>
        </header>

        <div class="card">
            <table class="queue-table">
                <thead>
                    <tr>
                        <th>Номер</th>
                        <th>Компания</th>
                        <th>Сумма</th>
                        <th>Риск</th>
                        <th>Причина</th>
                        <th>Статус</th>
                        <th></th>
                    </tr>
                </thead>
                <tbody>
                    <tr v-for="item in app.managerQueue" :key="item.id">
                        <td><b>{{ item.number }}</b></td>
                        <td>{{ item.company_name }}</td>
                        <td>{{ formatRub(item.amount) }}</td>
                        <td><span class="risk-badge" :class="`risk--${item.risk}`">{{ item.risk }}</span></td>
                        <td>{{ item.review_reason }}</td>
                        <td>{{ item.status_title }}</td>
                        <td>
                            <button class="btn btn--sm btn--primary" @click="openApplication(item)">
                                Открыть заявку
                            </button>
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>
    </section>
</template>

<script setup lang="ts">
import { useApplicationStore } from '@/stores/application'
import { formatRub } from '@/lib/format'
import { useRouter } from 'vue-router'
import { usePageMeta } from '@/seo/usePageMeta'

usePageMeta({
  title: 'Очередь заявок',
  description: 'Заявки, требующие ручной проверки менеджером банка.',
  path: '/manager/queue',
  noindex: true,
})

const app = useApplicationStore()
const router = useRouter()

function openApplication(item: any) {
  router.push({ name: 'manager.application', params: { id: item.id } })
}
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.manager-queue {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 24px;
}

.manager-queue__title {
    font-size: 32px;
    margin-bottom: 6px;
}

.manager-queue__sub {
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

.queue-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 14px;
}

.queue-table th {
    text-align: left;
    padding: 12px 16px;
    border-bottom: 1px solid var(--color-line);
    color: var(--color-ink-soft);
    font-weight: 500;
    font-size: 12px;
}

.queue-table td {
    padding: 16px;
    border-bottom: 1px solid var(--color-line);
}

.queue-table tr:last-child td {
    border-bottom: 0;
}

.risk-badge {
    display: inline-block;
    width: 24px;
    height: 24px;
    border-radius: 4px;
    text-align: center;
    line-height: 24px;
    font-weight: 700;
    font-size: 12px;
}

.risk--A,
.risk--B {
    background: #e8f5e9;
    color: #1f9d55;
}

.risk--C {
    background: #fff8ec;
    color: #c28b00;
}

.risk--D,
.risk--E {
    background: #ffebee;
    color: #b91c1c;
}
</style>