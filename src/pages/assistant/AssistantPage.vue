<template>
    <div class="assistant-page">
        <section class="hero">
            <div class="hero__text">
                <span class="hero__tag">
                    Бизнес / Кредиты
                </span>
                <h1 class="hero__title">
                    Кредит для вашего бизнеса
                </h1>
                <p class="hero__lead">
                    Расскажите, на что нужны деньги. Помощник уточнит задачу и покажет доступные варианты
                    из каталога.
                </p>
            </div>

            <ChatWindow class="hero__chat" title="ИИ-помощник" placeholder="На что нужны деньги?"
                context-text="Подбор для обсуждения. Решение принимает банк." :chips="quickQuestions"
                :greeting="greeting" />
        </section>

        <section class="section">
            <div class="section__head">
                <h2>
                    Рассчитайте платёж
                </h2>
                <p>
                    Предварительный расчёт. Итоговые условия определяются при рассмотрении заявки.
                </p>
            </div>
            <LoanCalculator :avg-profit="0" />
        </section>
    </div>
</template>

<script setup lang="ts">
import ChatWindow from '@/features/chat/ChatWindow.vue'
import LoanCalculator from '@/features/calculator/LoanCalculator.vue'
import { usePageMeta } from '@/seo/usePageMeta'
import { useJsonLd } from '@/seo/useJsonLd'
import { breadcrumbSchema, serviceSchema } from '@/seo/schemas'

usePageMeta({
    title: 'Кредитный ассистент',
    description:
        'ИИ-помощник подбирает кредитный продукт для бизнеса в диалоге: закупка, оборудование, кассовый разрыв, рефинансирование.',
    path: '/assistant',
})

useJsonLd(
    breadcrumbSchema([
        { name: 'Главная', path: '/' },
        { name: 'Кредитный ассистент', path: '/assistant' },
    ]),
    'breadcrumbs',
)

useJsonLd(serviceSchema(), 'service')

const greeting =
    'Какая задача у вашего бизнеса? Например: «Нужен кредит на закупку товара». Если знаете сумму и срок — укажите сразу.'

const quickQuestions = [
    'Нужны деньги на закупку товара',
    'Хочу купить оборудование',
    'Нужно закрыть кассовый разрыв',
    'Хочу рефинансировать кредит',
]
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.assistant-page {
    @include container($container-max-assistant);
    padding-top: 40px;
    padding-bottom: 64px;
}

.hero {
    display: grid;
    grid-template-columns: minmax(260px, 0.72fr) minmax(0, 1.4fr);
    gap: 48px;
    align-items: start;
    margin-bottom: 48px;

    @include media-md {
        grid-template-columns: 1fr;
        gap: 28px;
    }
}

.hero__text {
    padding-top: 28px;

    @include media-md {
        padding-top: 0;
    }
}

.hero__tag {
    display: inline-block;
    padding: 4px 10px;
    border-radius: 6px;
    background: $color-bg-muted;
    color: $color-ink-soft;
    font-size: 12px;
    font-weight: 600;
}

.hero__title {
    font-size: clamp(32px, 3.5vw, 44px);
    line-height: 1.08;
    letter-spacing: -0.035em;
    margin: 16px 0 16px;
}

.hero__lead {
    font-size: 17px;
    line-height: 1.5;
    color: $color-ink-soft;
    max-width: 460px;
}

.section {
    padding-top: 24px;
    border-top: 1px solid $color-line;
}

.section__head {
    margin-bottom: 24px;

    h2 {
        font-size: 26px;
        margin-bottom: 8px;
    }

    p {
        color: $color-ink-soft;
        font-size: 14px;
    }
}
</style>