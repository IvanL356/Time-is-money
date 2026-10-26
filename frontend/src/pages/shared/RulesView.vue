<template>
    <section class="rules-view">
        <header class="rules-view__head">
            <h1 class="rules-view__title">Действующие правила</h1>
            <p class="rules-view__sub">Версии правил, применяемые в данный момент к новым заявкам.</p>
        </header>

        <div class="tabs">
            <button class="tab" :class="{ 'tab--active': activeTab === 'scoring' }" @click="activeTab = 'scoring'">
                Скоринг
            </button>
            <button class="tab" :class="{ 'tab--active': activeTab === 'credit_policy' }"
                @click="activeTab = 'credit_policy'">
                Кредитная политика
            </button>
        </div>

        <div class="card rules-card" v-if="currentRule">
            <div class="rules-meta">
                <div><span>Версия:</span> <b>{{ currentRule.version }}</b></div>
                <div><span>SHA-256:</span> <code class="mono">{{ currentRule.sha256.slice(0, 16) }}...</code></div>
            </div>

            <pre class="rules-text mono">{{ currentRule.content }}</pre>
        </div>
        <div v-else class="card state-msg">Загрузка правил...</div>
    </section>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useAuditStore } from '@/stores/audit'

const auditStore = useAuditStore()
const activeTab = ref<'scoring' | 'credit_policy'>('scoring')

onMounted(() => {
    if (auditStore.rules.length === 0) {
        auditStore.fetchRules()
    }
})

const currentRule = computed(() => {
    return auditStore.rules.find(r => r.kind === activeTab.value)
})
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.rules-view {
    max-width: 1280px;
    margin: 0 auto;
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 24px;
}

.rules-view__head {
    margin-bottom: 8px;
}

.rules-view__title {
    font-size: 32px;
    margin-bottom: 6px;
}

.rules-view__sub {
    font-size: 14px;
    color: var(--color-ink-soft);
}

.tabs {
    display: flex;
    gap: 8px;
    border-bottom: 1px solid var(--color-line);
}

.tab {
    padding: 10px 16px;
    border: none;
    background: none;
    font-size: 14px;
    font-weight: 500;
    color: var(--color-ink-soft);
    cursor: pointer;
    border-bottom: 2px solid transparent;
    margin-bottom: -1px;
    transition: all 0.2s;

    &:hover {
        color: var(--color-ink);
    }

    &--active {
        color: var(--color-ink);
        border-bottom-color: var(--color-accent);
    }
}

.card {
    background: var(--color-bg-surface);
    border: 1px solid var(--color-line);
    border-radius: var(--radius-lg);
    padding: 24px;
}

.rules-card {
    display: flex;
    flex-direction: column;
    gap: 20px;
}

.rules-meta {
    display: flex;
    gap: 24px;
    font-size: 13px;
    color: var(--color-ink-soft);
}

.rules-meta b {
    color: var(--color-ink);
}

.mono {
    font-family: 'Courier New', Courier, monospace;
    background: var(--color-bg-muted);
    padding: 2px 6px;
    border-radius: 4px;
    font-size: 13px;
}

.rules-text {
    margin: 0;
    padding: 20px;
    background: #1e1e1f;
    color: #d4d4d4;
    border-radius: var(--radius-md);
    overflow-x: auto;
    font-size: 13px;
    line-height: 1.6;
}
</style>