# Архитектура проекта

Технический документ для команды разработки. Описывает слои, потоки данных, соглашения и пошаговые рецепты для типовых задач.

## 📋 Содержание

- [Слои и зависимости](#layers)
- [Поток данных: дашборд](#flow-dashboard)
- [Поток данных: чат](#flow-chat)
- [Поток данных: реальный API (recovery на 401)](#flow-recovery)
- [Pinia stores](#stores)
- [SEO-слой](#seo-layer)
- [Стили и токены](#styles)
- [Пружинная физика нажатий](#press)
- [Соглашения по коду](#conventions)
- [Рецепты](#recipes)
  - [Добавить страницу](#recipe-page)
  - [Добавить API-метод](#recipe-api)
  - [Добавить поле в payload чата](#recipe-payload)
  - [Добавить стратегию / продукт](#recipe-data)
  - [Добавить JSON-LD](#recipe-jsonld)
  - [Добавить новый компонент фичи](#recipe-feature)


<a id="layers"></a>
## Слои и зависимости

```mermaid
flowchart TB
    subgraph Pages["📄 pages/"]
        P1[LoginPage]
        P2[Cabinet: Dashboard, Products, Application]
        P3[Manager: Queue, Application]
        P4[Analyst: Audit]
        P5[Shared: Rules]
    end

    subgraph Features["🧩 features/"]
        F1[ChatWindow]
        F2[LoanCalculator]
        F3[Charts & Tables]
        F4[FileUpload]
        F5[OffersGrid]
    end

    subgraph Stores["🗃️ stores/"]
        S1[auth]
        S2[company]
        S3[finances]
        S4[application]
        S5[notification]
        S6[chat]
        S7[theme]
    end

    subgraph Core["⚙️ data/ + lib/ + types/"]
        C1[PRODUCTS]
        C2[calculations]
        C3[format]
        C4[types]
    end

    subgraph API["🌐 api/"]
        A1[assistant]
        A2[errors]
        A3[http]
    end

    subgraph SEO["🔍 seo/"]
        X1[usePageMeta]
        X2[useJsonLd]
    end

    Pages --> Features
    Pages --> Stores
    Pages --> SEO
    Features --> Stores
    Features --> Core
    Stores --> API
    Stores --> Core
    API --> Core

    style Pages fill:#1e6091,color:#fff
    style Features fill:#2d6a4f,color:#fff
    style Stores fill:#8b5a00,color:#fff
    style Core fill:#6b6d72,color:#fff
    style API fill:#7d1d55,color:#fff
    style SEO fill:#5e35b1,color:#fff
```

### Правила зависимостей

| Слой | Может зависеть от | **Не может** зависеть от |
|---|---|---|
| `pages/` | `features/`, `stores/`, `seo/`, `lib/` | других `pages/` |
| `features/` | `stores/`, `lib/`, `types/`, `styles/` | `pages/`, других `features/` |
| `stores/` | `api/`, `lib/`, `types/`, `data/` | `features/`, `pages/` |
| `api/` | `types/`, `lib/` | `stores/`, `features/`, `pages/` |
| `lib/`, `types/`, `data/` | только `types/` | всего UI |
| `seo/` | `types/` | `stores/`, `features/` |

**Единственные разрешённые исключения:**
- `stores/chat.ts` может импортить `api/errors.ts` (для типизации `errorKind`).
- `api/assistant.ts` **не** импортирует сторы - это ключевое решение (см. [Поток данных: реальный API](#flow-recovery)).

<a id="flow-dashboard"></a>
## Поток данных: дашборд

```mermaid
sequenceDiagram
    participant U as Пользователь
    participant V as DashboardView
    participant S as cabinet store
    participant C as calculations.ts
    participant D as data/profiles.ts
    participant K as KpiCard
    participant R as RevenueChart
    participant F as ForecastChart
    participant T as MonthlyChangesTable
    participant G as StrategiesSection

    U->>V: открывает /cabinet/dashboard
    V->>S: mount
    V->>API: GET /companies/{id}/finances
    API-->>V: FinanceMonth[]
    D-->>S: CompanyProfile
    S->>C: analyzeProfile(profile)
    C-->>S: ProfileAnalysis
    S->>C: buildCreditOffers(analysis)
    C-->>S: CreditOffer[]
    S-->>V: { profile, analysis, offers }

    V->>K: totalRevenue, totalProfit, margin, averageMonthlyChange
    V->>R: revenue[], profit[]
    V->>T: analysis.monthlyChanges
    V->>F: analysis.forecast, intercept, slope, rSquared
    V->>G: analysis.recommendedStrategy, selectedStrategy

    U->>G: клик по другой стратегии
    G->>S: setStrategy(id)
    S-->>G: effectiveStrategy обновилась
    S-->>V: реактивно
```

**Ключевые моменты:**

1. **Все вычисления - производные от `selectedProfileId`.** Нет «начального анализа», нет кэша - `computed` пересчитывается мгновенно при смене компании.
2. **`analyzeProfile` - чистая функция.** Нет `this`, нет сайд-эффектов. Легко тестируется (мы это и делаем).
3. **`buildCreditOffers` зависит от `analyzeProfile`.** Двухступенчатый пайплайн: сначала анализ, потом скоринг.
4. **Смена компании сбрасывает стратегию** (`setProfile` сбрасывает `selectedStrategy = null`), чтобы не показывать «старую» подсветку на новом профиле.

<a id="flow-chat"></a>
## Поток данных: чат (mock и real)

```mermaid
sequenceDiagram
    participant U as Пользователь
    participant W as ChatWindow
    participant S as chat store
    participant F as createAssistantChat
    participant M as assistant.mock
    participant A as assistant.ts
    participant API as /assistant/*

    U->>W: mount
    W->>S: init({ greeting, companyId })
    S->>S: сброс messages, payload, errorKind
    S->>F: createAssistantChat({ companyId })
    alt VITE_ASSISTANT_MOCK=true
        F-->>S: mockChat
    else real
        F-->>S: realChat
    end
    S->>S: push(greeting) -> messages

    U->>W: ввод текста + Enter
    W->>S: send(text)
    S->>S: isBusy=true, status='typing'
    S->>S: push(user msg) -> push(pending bot msg)
    S->>F: chat.send(text)

    alt mock
        F->>M: match scenario by keywords
        M-->>F: { content, payload } через 0.9–1.8s
    else real
        F->>A: getGuestSession()
        A->>API: POST /assistant/guest-session
        API-->>A: { access_token }
        A->>API: POST /assistant/chats
        API-->>A: { id }
        A->>API: POST /assistant/chats/{id}/messages
        API-->>A: { assistant_message }
    end

    F-->>S: { content, payload }
    S->>S: обновляет pending msg -> status='sent'
    S->>S: payload = payload, status='ready'
    S-->>W: реактивно обновился
    W->>W: scrollToBottom (если был у низа) / newCount++ (если был наверху)
```

**Ключевые моменты:**

1. **Store не знает, mock или real.** Фабрика `createAssistantChat` сама решает, что вернуть.
2. **`generation` защищает от гонок.** Если пользователь нажал «Новый диалог» пока старый ответ в пути - старый ответ не «приклеится» к новому диалогу (`if (currentGen !== generation.value) return`).
3. **`payload` - не часть сообщения, а отдельное поле стора.** Логика: показываем «Детали подбора» только для **последнего** ответа. История payload'ов не сохраняется.
4. **UI не парсит payload.** Это уже сделано в `ChatDetails.vue` через `computed` от `chat.payload`. Store просто хранит сырой объект.

<a id="flow-recovery"></a>
## Поток данных: реальный API (recovery на 401)

Самое нетривиальное место в проекте. Как клиент восстанавливается после истечения сессии, не теряя сообщение пользователя.

```mermaid
sequenceDiagram
    participant S as chat store
    participant A as assistant.ts
    participant API as /assistant/*
    participant SS as sessionStorage

    S->>A: send("нужен кредит")
    A->>A: getGuestSession()
    A->>SS: read stored token
    SS-->>A: token (есть)
    A->>API: POST /chats (token)
    API-->>A: 401 Unauthorized

    Note over A: Recovery начался
    A->>SS: clearStoredSession()
    A->>A: chatId = null (сброс)
    A->>A: getGuestSession() (новая)
    A->>API: POST /guest-session
    API-->>A: { access_token: NEW }
    A->>SS: writeStoredSession(NEW)
    A->>API: POST /chats (NEW)
    API-->>A: { id: NEW_CHAT }
    A->>API: POST /chats/NEW/messages ("нужен кредит")
    API-->>A: { assistant_message }
    A-->>S: успешный ответ

    Note over S: Сообщение пользователя не потеряно!
```

### Почему recovery живёт **в** `assistant.ts`, а не в store

- Store не должен знать, «на каком шаге» произошла ошибка - это транспортная проблема.
- Recovery - это повторная отправка **того же запроса**, прозрачно для вызывающего.
- Если бы recovery был в store, пришлось бы дублировать логику для каждого вызова (`send`, `createChat`, ...).

### Почему recovery **только один раз**

Если бэкенд вернёт 401 повторно после создания новой сессии - значит, проблема не в истёкшем токене, а в чём-то более глубоком (ban, поломка бэка). Бесконечный retry тут вреден.

### Что **не** восстанавливается

- **`timeout`** - не повторяем, пользователь сам нажимает «Повторить».
- **`network`** - не повторяем автоматически, чтобы не спамить сервер.
- **`5xx`** - не повторяем, ждём пока бэкенд оживёт.

<a id="stores"></a>
## Pinia stores

### Новые сторы (Интеграция с API)
- `useAuthStore` (`auth.ts`) - JWT-токен, роль пользователя (`client`, `manager`, `analyst`), логин/логаут.
- `useCompanyStore` (`company.ts`) - список компаний пользователя, выбранная компания (с кешированием).
- `useFinancesStore` (`finances.ts`) - данные `/finances` для графиков, с TTL-кешем на 5 минут.
- `useApplicationStore` (`application.ts`) - карточка заявки, жизненный цикл, Mock-логика при 404.
- `useNotificationStore` (`notification.ts`) - колокольчик, непрочитанные уведомления.

*Старые сторы (`cabinet`, `chat`) описаны ниже (они всё ещё используются для чата и старых мок-профилей).*

### `useCabinetStore` - `stores/cabinet.ts`

**Отвечает за:**
- `selectedProfileId` - выбранная компания (`'cafe' | 'build' | 'shop'`)
- `selectedStrategy` - выбранная стратегия или `null` (тогда - рекомендуемая)
- Производные: `profile`, `analysis`, `offers`, `recommendedStrategy`, `effectiveStrategy`

**API:**

| Метод | Что делает |
|---|---|
| `setProfile(id)` | Меняет компанию + **сбрасывает** `selectedStrategy` |
| `setStrategy(id)` | Устанавливает выбранную стратегию |
| `effectiveStrategy` (computed) | `selectedStrategy ?? recommendedStrategy` - используется везде в UI |

**Почему `effectiveStrategy`, а не отдельный флаг `isUserSelected`:**
- Проще: не надо держать два поля в синхроне.
- Если пользователь выбрал `growth`, потом сменил компанию -> `selectedStrategy` сбрасывается -> `effectiveStrategy` становится рекомендованной для новой компании. Логично.

### `useChatStore` - `stores/chat.ts`

**Отвечает за:**
- `messages: ChatMessage[]` - вся история (включая pending/error)
- `isBusy`, `status: 'idle' | 'typing' | 'error' | 'ready'`
- `payload` - последний payload от бота
- `errorKind` - тип ошибки для UI-подсказки
- `lastFailed` - текст последнего неудачного сообщения для retry
- `generation` - счётчик для защиты от race condition

**Ключевые функции:**

| Функция | Что делает |
|---|---|
| `init({ greeting, companyId })` | Создаёт чат (или переиспользует, если параметры те же) |
| `reset({ greeting, companyId })` | Форсированно пересоздаёт чат |
| `send(text, { retry? })` | Отправляет сообщение, добавляет optimistic user + pending bot |
| `retry()` | Повторяет `lastFailed` **без** дублирования user-сообщения |

**Почему `generation`:**

```ts
const currentGen = generation.value
// ... async работа
if (currentGen !== generation.value) return  // диалог сброшен - игнорируем
```

Без этого: пользователь нажал «Новый диалог» -> старый ответ приходит через 2 сек -> «приклеивается» к новому пустому чату. Баг.

**Почему `errorKind` вынесен отдельно от `lastFailed.message`:**

`errorKind` - это **тип** (`'network' | 'auth' | ...`), по нему UI выбирает подсказку (`ERROR_HINTS[kind]`). Текст ошибки от сервера может быть любым, а `kind` - стабильный enum.

<a id="seo-layer"></a>
## SEO-слой

### Структура

```text
seo/
├── config.ts        # SITE_NAME, PUBLIC_URL, SITEMAP_ROUTES, DEFAULT_DESCRIPTION
├── schemas.ts       # organizationSchema(), websiteSchema(), breadcrumbSchema(), ...
├── usePageMeta.ts   # composable для мета-тегов на роут
├── useJsonLd.ts     # composable для JSON-LD
└── index.ts         # реэкспорты
```

### Как работает `usePageMeta`

```ts
export function usePageMeta(meta: PageMeta): void {
    const route = useRoute()
    const fullTitle = meta.title ? `${meta.title} - ${SITE_NAME}` : SITE_NAME
    const canonical = `${PUBLIC_URL}${meta.path ?? route.path}`
    const robots = meta.noindex || import.meta.env.DEV ? 'noindex, nofollow' : 'index, follow'

    useHead({
        title: fullTitle,
        link: [{ 
            rel: 'canonical', 
            href: canonical 
        }],
        meta: [
        { 
            name: 'description', 
            content: meta.description ?? DEFAULT_DESCRIPTION 
        },
        { 
            name: 'robots', 
            content: robots 
        },
        { 
            property: 'og:title', 
            content: fullTitle 
        },
        // ...и тд
        ],
        htmlAttrs: { lang: 'ru' },
    })
}
```

**Почему composable, а не `<head>` прямо в шаблоне:**

- Vue SFC не поддерживает `<head>` (это делает Nuxt).
- `@unhead/vue` - де-факто стандарт, работает с Vue 3 из коробки.
- Composable инкапсулирует «правильный набор» тегов - нельзя забыть добавить OG.

### Как работает `useJsonLd`

```ts
useJsonLd(data, id) // data - объект JSON-LD, id - уникальный ключ
```

`@unhead/vue` сам:
- Дедуплицирует теги по `id` - нельзя случайно вставить два одинаковых блока.
- Удаляет их при уходе со страницы.
- Экранирует `<`/`>` в JSON.

### Автогенерация sitemap

Скрипт `scripts/generate-sitemap.mjs`:
1. Читает `SITEMAP_ROUTES` из `src/seo/config.ts`.
2. Формирует `public/sitemap.xml` с датой `today`.
3. Формирует `public/robots.txt` со ссылкой на sitemap.

Запускается на `prebuild`. В CI и локально - всегда актуально.

### Fallback в `index.html`

Краулеры без JS (некоторые соцсети, старые боты) видят только то, что в `index.html`. Поэтому там есть **статические** `<title>`, `description`, `og:image`. `@unhead/vue` их перезапишет в рантайме.

<a id="styles"></a>
## Стили и токены

### Структура

```text
styles/
├── _variables.scss    # SCSS-переменные (цвета, шрифты, брейкпоинты)
├── _mixins.scss       # @forward variables + @mixin media-*, container, card
├── _base.scss         # reset, типографика, .btn, .press-feedback
├── _fonts.scss        # @font-face для Alfa Interface + Styrene
└── main.scss          # точка входа, импортирует всё + :root CSS-переменные
```

### Двойная система токенов

**SCSS-переменные** (`$color-accent`, `$bp-md`) - для использования **внутри** SCSS-блоков, миксинов, вычислений.

**CSS-переменные** (`--color-accent`) - для использования в **inline-style** и в тех местах, где нужно runtime-изменение (например, тема).

В `main.scss` есть блок `:root { --color-accent: #{$color-accent}; ... }` - он условно экспортирует SCSS-переменные в CSS-пространство. Это позволяет писать:

```html
<div :style="{ color: 'var(--color-positive)' }">
```

### Как использовать в компонентах

```scss
@use 'mixins' as *;  // даёт и переменные, и миксины, и медиа-запросы

.my-class {
    color: $color-ink;
    background: $color-bg-surface;

    @include media-md {
        padding: 16px;
    }
}
```

**Почему `@use 'mixins'`, а не `@use 'variables'`:** `_mixins.scss` содержит `@forward './variables'` - значит, `@use 'mixins' as *` даёт **и** миксины, **и** переменные. Один импорт вместо двух.

**Почему не `additionalData` в Vite:** с `@use` это вызывает циклические импорты (стили начинают импортировать сами себя). Решение: явный `@use` в каждом компоненте - это 1 строка, зато работает предсказуемо.

### Брейкпоинты

Все `max-width` (desktop-first), кроме чата (он `mobile-first` по своей природе):

| Переменная | Значение | Применение |
|---|---|---|
| `$bp-xl` | 1180px | Планшеты горизонтально |
| `$bp-lg` | 1100px | Планшеты |
| `$bp-md` | 900px | Планшеты вертикально / крупные телефоны |
| `$bp-sm` | 640px | Телефоны |
| `$bp-xs` | 360px | Маленькие телефоны |

<a id="press"></a>
## Пружинная физика нажатий

`src/directives/pressEffect.ts` - глобальный плагин, который **автоматически** вешает анимацию нажатия на все `<button>`, `<a class="btn">` и `.btn`.

### Как работает

1. На `pointerdown` / `keydown(Space/Enter)` находит ближайший control.
2. Создаёт `SpringState` для этого элемента (если ещё нет).
3. Запускает `requestAnimationFrame`-цикл, который интегрирует физику пружины:

```ts
state.velocity += ((target - value) * stiffness - velocity * damping) * dt
state.value += velocity * dt
```

4. На `pointerup` / `keyup` - `target = 1` (возврат к норме).
5. При достижении покоя - удаляет элемент из `Map`.

### Настройки

```ts
const SPRING = { stiffness: 400, damping: 25, pressedScale: 0.98 }
```

- `stiffness` - как быстро пружина возвращается к цели. Больше = резче.
- `damping` - гасит колебания. Больше = меньше «дребезга».
- `pressedScale` - до какого размера сжимается кнопка (0.98 = на 2% меньше).

### Отключение

- `prefers-reduced-motion: reduce` - плагин полностью отключается.
- `data-press-off` на элементе - исключить конкретную кнопку.
- `.press-feedback` в CSS - стили, которые применяются при нажатии.

<a id="conventions"></a>
## Соглашения по коду

### Именование

| Сущность | Стиль | Пример |
|---|---|---|
| Файлы Vue-компонентов | PascalCase | `ChatWindow.vue` |
| Файлы TS | camelCase или kebab-case | `calculations.ts`, `use-page-meta.ts` |
| Папки | kebab-case | `features/`, `not-found/` |
| Переменные / функции | camelCase | `calculateAnnuityPayment` |
| Константы | SCREAMING_SNAKE | `DEFAULT_DESCRIPTION`, `SITEMAP_ROUTES` |
| Типы / интерфейсы | PascalCase | `CompanyProfile`, `ChatMessage` |
| CSS-классы | BEM | `.chat__head`, `.msg--pending` |
| CSS-переменные | kebab-case с префиксом | `--color-accent`, `--radius-lg` |

### Импорты

**Порядок импортов** (Prettier сортирует автоматически, но логика - для глаз):

```ts
// 1. Vue и его экосистема
import { computed, ref } from 'vue'
import { storeToRefs } from 'pinia'

// 2. Внешние библиотеки
import { useOnline } from '@vueuse/core'
import axios from 'axios'

// 3. Наши @/...
import { useCabinetStore } from '@/stores/cabinet'
import { formatRub } from '@/lib/format'

// 4. Локальные (./...)
import ChatDetails from './ChatDetails.vue'
```

**Алиас `@/`** - обязательный для `src/`. Относительные импорты (`./`, `../`) - только внутри одной папки.

**Type-only импорты** - через `import type`:

```ts
import type { ChatMessage } from '@/types/chat'  // ✅
import { type ChatMessage } from '@/types/chat'  // ✅ (inline)
```

### Обработка ошибок

**В `api/` - всегда `ApiError` с полями `kind` + `status`:**

```ts
throw new ApiError('Сообщение', { kind: 'network', status: 0 })
```

**В сторе - сохраняем `errorKind`, не даём исключению «провалиться» в UI:**

```ts
catch (err) {
    errorKind.value = isApiError(err) ? err.kind : 'unknown'
    status.value = 'error'
}
```

**В UI - показываем `ERROR_HINTS[errorKind]` + кнопку retry.**

**Никогда:** `console.error` без пользовательского сообщения в catch - пользователь видит либо пустоту, либо невнятный «Что-то пошло не так».

<a id="recipes"></a>
## Рецепты

<a id="recipe-page"></a>
### Добавить новую страницу

1. **Создать компонент** `src/pages/my-feature/MyFeaturePage.vue`:

```vue
<template>
    <section class="my-feature">
        <h1>Новая страница</h1>
    </section>
</template>

<script setup lang="ts">
import { usePageMeta } from '@/seo/usePageMeta'
import { useJsonLd } from '@/seo/useJsonLd'
import { breadcrumbSchema } from '@/seo/schemas'

usePageMeta({
    title: 'Новая страница',
    description: 'Описание для поисковиков и соцсетей',
    path: '/my-feature',
})

useJsonLd(
    breadcrumbSchema([
        { name: 'Главная', path: '/' },
        { name: 'Новая страница', path: '/my-feature' },
    ]),
    'breadcrumbs',
)
</script>

<style scoped lang="scss">
@use 'mixins' as *;

.my-feature {
    @include container;
    padding-top: 40px;
    padding-bottom: 64px;
}
</style>
```

2. **Добавить роут** `src/app/router/index.ts`:

```ts
{
    path: 'my-feature',
    name: 'myFeature',
    component: () => import('@/pages/my-feature/MyFeaturePage.vue'),  // <- lazy
},
```

3. **Добавить в sitemap** `src/seo/config.ts`:

```ts
export const SITEMAP_ROUTES: SitemapRoute[] = [
    // ...
    { path: '/my-feature', changefreq: 'monthly', priority: 0.7 },
]
```

4. **Обновить навигацию** (если есть) в `DefaultLayout.vue`:

```vue
<RouterLink :to="{ name: 'myFeature' }" class="layout__tab">
    Новая страница
</RouterLink>
```

5. **Прогнать `npm run type-check && npm run build`.**

<a id="recipe-api"></a>
### Добавить новый API-метод

Если это **новый endpoint ассистента**:

1. Добавить тип ответа в `src/types/chat.ts` (или создать новый файл).
2. Добавить функцию в `src/api/assistant.ts`:

```ts
export async function fetchChatHistory(chatId: string): Promise<ChatMessage[]> {
    const session = await getGuestSession()
    return request<ChatMessage[]>(`/assistant/chats/${chatId}/history`, {
        token: session.accessToken,
    })
}
```

Если это **новый API вне ассистента** (например, `/api/*`):

1. Использовать готовый `http` из `src/api/http.ts`:

```ts
import { http } from './http'

export async function fetchUserProfile(): Promise<UserProfile> {
    const { data } = await http.get<UserProfile>('/user/profile')
    return data
}
```

2. Ошибки от `http` приходят как `AxiosError` - обернуть в `ApiError` через `parseError` из `assistant.ts` (или вынести `parseError` в `api/errors.ts`).

<a id="recipe-payload"></a>
### Добавить поле в `AssistantMessagePayload`

Пример: бэкенд начал возвращать `extracted.credit_score`.

1. **Тип** `src/types/chat.ts`:

```ts
export interface AssistantExtracted {
    amount?: number | null
    term_months?: number | null
    purpose?: string | null
    credit_score?: number | null  // <- новое
    [key: string]: unknown
}
```

2. **Отображение** в `ChatDetails.vue`:

```ts
const extractedRows = computed<Row[]>(() => {
    const e = props.payload?.extracted
    if (!e) return []
    const rows: Row[] = []
    if (e.purpose) rows.push({ label: 'Цель', value: String(e.purpose) })
    if (e.amount != null) rows.push({ label: 'Сумма', value: formatRub(Number(e.amount)) })
    if (e.term_months != null) rows.push({ label: 'Срок', value: `${e.term_months} мес.` })
    if (e.credit_score != null) rows.push({ label: 'Скоринг', value: String(e.credit_score) })  // <-
    return rows
})
```

3. **Mock-сценарий** `src/api/assistant.mock.ts` (чтобы mock тоже возвращал новое поле):

```ts
payload: {
    extracted: { amount: 500_000, credit_score: 720, ... },
    // ...
}
```

<a id="recipe-data"></a>
### Добавить стратегию или продукт

**Новая стратегия:**

1. `src/types/company.ts`:
```ts
export type StrategyId = 'plus' | 'growth' | 'balance' | 'scale'  // <- новый
```

2. `src/data/profiles.ts`:
```ts
export const STRATEGIES: Record<StrategyId, Strategy> = {
    // ...
    scale: {
        title: 'Масштабировать',
        icon: 'fa-expand',
        desc: 'Для компаний с устойчивым ростом',
    },
}
```

3. Логика рекомендации - `src/lib/calculations.ts` -> `analyzeProfile`:
```ts
let recommendedStrategy: StrategyId
if (averageMonthlyChange >= 10 && rSquared > 0.8) {
    recommendedStrategy = 'scale'  // <- новое правило
} else if (...) {
    // ...
}
```

4. Обновить тесты в `src/lib/calculations.test.ts`.

**Новый продукт:**

1. `src/data/products.ts` -> `PRODUCTS`:
```ts
{
    id: 'new-product',
    name: 'Новый кредит',
    icon: 'fa-star',
    rate: 15.0,
    term: 24,
    revenueMultiple: 4,
    paymentCapacityShare: 0.7,
    tags: ['growth'],
    desc: 'Для быстрого роста',
}
```

2. Если продукт должен быть «рекомендуемым» для стратегии - `RECOMMENDED_PRODUCTS`:
```ts
export const RECOMMENDED_PRODUCTS: Record<StrategyId, string> = {
    // ...
    scale: 'new-product',
}
```

3. Тест в `buildCreditOffers` автоматически проверит, что оффер валидный (6 продуктов -> 7 продуктов, тест с `toHaveLength(6)` нужно обновить).

<a id="recipe-jsonld"></a>
### Добавить новый JSON-LD на страницу

1. **Написать функцию-строитель** в `src/seo/schemas.ts`:

```ts
export function faqSchema(items: { q: string; a: string }[]) {
    return {
        '@context': 'https://schema.org',
        '@type': 'FAQPage',
        mainEntity: items.map((item) => ({
        '@type': 'Question',
        name: item.q,
        acceptedAnswer: {
            '@type': 'Answer',
            text: item.a,
        },
        })),
    }
}
```

2. **Вызвать на странице:**

```ts
import { faqSchema } from '@/seo/schemas'
import { useJsonLd } from '@/seo/useJsonLd'

useJsonLd(
    faqSchema([
        { q: 'Как получить кредит?', a: 'Через ассистента...' },
        { q: 'Какие документы?', a: 'ИНН и выписка...' },
    ]),
    'faq',
)
```

3. **Проверить в валидаторе** [validator.schema.org](https://validator.schema.org/).

<a id="recipe-feature"></a>
### Добавить новый компонент фичи

1. **Создать папку** `src/features/my-feature/` (если новая фича).
2. **Создать компонент** `MyFeatureWidget.vue` в этой папке.
3. **Использовать `@use 'mixins' as *;`** в `<style scoped>`.
4. **Добавить emit-события** для коммуникации с родителем, а не лезть в стор напрямую (если это фича-«тупая»).

Пример:

```vue
<!-- src/features/calculator/PaymentTypeToggle.vue -->
<template>
    <div class="toggle">
        <button v-for="opt in options" :key="opt.value" :class="{ 'toggle__btn--active': modelValue === opt.value }" class="toggle__btn" @click="$emit('update:modelValue', opt.value)">
            {{ opt.label }}
        </button>
    </div>
</template>

<script setup lang="ts">
interface Props {
    modelValue: 'ann' | 'diff'
}
defineProps<Props>()

defineEmits<{
    'update:modelValue': [value: 'ann' | 'diff']
}>()

const options = [
    { 
        value: 'ann' as const, 
        label: 'Аннуитетный' 
    },
    { 
        value: 'diff' as const, 
        label: 'Дифференцированный' 
    },
]
</script>
```

Используется как `v-model`:

```vue
<PaymentTypeToggle v-model="paymentType" />
```

---

## Ссылки

- [README.md](./README.md) - обзор проекта, установка, скрипты
- [OPERATIONS.md](./OPERATIONS.md) - деплой, окружения, мониторинг, troubleshooting

---

_Последнее обновление: 2026-10-21_