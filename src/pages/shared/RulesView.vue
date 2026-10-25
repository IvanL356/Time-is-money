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
            <button class="tab" :class="{ 'tab--active': activeTab === 'policy' }" @click="activeTab = 'policy'">
                Кредитная политика
            </button>
        </div>

        <div class="card rules-card">
            <div class="rules-meta">
                <div><span>Версия:</span> <b>v1.4.2</b></div>
                <div><span>SHA-256:</span> <code class="mono">8f4a2b1c9d0e...3a7b</code></div>
            </div>

            <pre class="rules-text mono" v-if="activeTab === 'scoring'">
# Scoring Rules v1.4.2
# Минимальные требования к заемщику
[min_requirements]
business_age_months = 12
min_revenue_rub = 500000
max_debt_burden = 0.5

# Веса факторов (сумма = 100)
[weights]
credit_history = 30
debt_burden = 25
financial_performance = 25
business_age = 10
collateral = 10

# Стоп-факторы
[stop_factors]
current_overdue_days = 30
bankruptcy = true
liquidating = true
      </pre>

            <pre class="rules-text mono" v-else>
# Credit Policy v1.4.2
# Границы продуктов
[products.working_capital]
max_amount_rub = 30000000
max_term_months = 36
rate_range = [14.5, 24.0]

[products.investment]
max_amount_rub = 100000000
max_term_months = 60
rate_range = [13.0, 22.0]
      </pre>
        </div>
    </section>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { usePageMeta } from '@/seo/usePageMeta'
import { useRoute } from 'vue-router'

const route = useRoute()

usePageMeta({
    title: 'Действующие правила',
    description: 'Версии правил скоринга и кредитной политики банка.',
    path: route.path,
    noindex: true,
})

const activeTab = ref<'scoring' | 'policy'>('scoring')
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