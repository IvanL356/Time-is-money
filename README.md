# Кредитный портал предпринимателя

![Vue 3](https://img.shields.io/badge/Vue-3.5-42b883?logo=vue.js&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178c6?logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-6-646cff?logo=vite&logoColor=white)
![Pinia](https://img.shields.io/badge/Pinia-2.3-ffd859?logo=pinia&logoColor=000)
![Vitest](https://img.shields.io/badge/Vitest-2.1-6e9f18?logo=vitest&logoColor=white)

> [!WARNING]
> **Статус проекта (Интеграция с API)**
> Фронтенд полностью интегрирован с реальными эндпоинтами дашборда (`/finances`) и подбора кредитов (`/recommendations`).
> Эндпоинты для создания заявок (`/applications`), уведомлений и решений менеджера в текущей версии бэкенда отсутствуют.
> Для сквозной проверки логики реализован **Mock-режим**, сохраняющий данные в `sessionStorage`. 
> Для переключения на реальный API достаточно изменить флаг `USE_MOCK_FALLBACK = false` в `src/stores/application.ts`, когда бэкенд будет готов.

**Единый кредитный портал для малого и микробизнеса: от аналитики до выдачи кредита.**

SPA на Vue 3 с тремя ролями:
- **Клиент (Предприниматель)**: аналитика выручки, подбор кредита, создание заявки, загрузка документов, подписание.
- **Менеджер банка**: очередь ручной проверки, скоринг рисков, принятие решений.
- **Аналитик**: журнал аудита с проверкой хешей, правила скоринга.

> [!NOTE]
> Модуль заявок работает на реальном API (FastAPI). ИИ-ассистент («Виктор») временно работает в режиме фолбэка до исправления контракта ML на стороне бэкенда.

## 📋 Содержание

- [🛠️ Технологический стек](#tech-stack)
- [⚙️ Установка и запуск](#install)
- [🎭 Mock-режим](#mock)
- [🏗️ Структура проекта](#architecture)
- [🧪 Тестирование](#tests)
- [✅ Что реализовано](#done)
- [🎯 План по улучшению](#roadmap)

<a id="tech-stack"></a>
## 🛠️ Технологический стек

- **Vue 3.5** + **TypeScript** + **Vite 6**
- **Pinia** (управление состоянием), **Vue Router 4.5**
- **Axios** (интерсепторы для JWT, Idempotency-Key)
- **Chart.js** + **NumberFlow** (анимированные графики и цифры)
- **@unhead/vue** (SEO, JSON-LD)
- **Playwright** (E2E-тесты)

### HTTP и данные
- **Axios 1.7** - гостевой http-клиент для `/assistant/*`
- **@vueuse/core 12** - composables (`useOnline`, `useDebounceFn` и др.)

### UI
- **SCSS** - дизайн-токены, миксины, адаптив (mobile-first для чужих экранов, desktop-first для кабинета)
- **Font Awesome 7** - иконки (CDN)
- **Chart.js 4 + vue-chartjs 5** - графики выручки, прибыли, регрессионный прогноз
- **@unhead/vue** - управление `<head>`, OG, JSON-LD
- **Кастомная директива `pressEffect`** - физика пружин для нажатия кнопок

### Качество
- **Vitest 2.1** - unit-тесты
- **@vitest/coverage-v8** - покрытие (цели: math - 99%, форматирование - 100%, chat store - 100%)
- **Prettier** - форматирование

### SEO
- **@unhead/vue** - мета-теги на роут
- **JSON-LD** - Organization, WebSite, BreadcrumbList, LoanOrCredit, Service
- **Sitemap + robots.txt** - генерируются на `prebuild`
- **OG-изображение 1200×630**
- **Canonical + `noindex` в dev**

<a id="requirements"></a>
## 📋 Требования для запуска

- **Node.js** 20.19+ или 22.12+ (требование Vite 6)
- **npm** 10+
- Опционально: запущенный бэкенд на `http://127.0.0.1:8000` (для полной картины)

<a id="install"></a>
## ⚙️ Установка и запуск (локально)

### 1. Клонирование

```bash
git clone https://github.com/IvanL356/smart-credit-office-for-business.git
cd alfa-credit-portal
```

### 2. Установка зависимостей

```bash
npm install
```

### 3. Настройка окружения

Создать `.env.local` в корне проекта (этот файл не коммитится):

```env
# для моков
VITE_ASSISTANT_MOCK=true

# для логов
VITE_ASSISTANT_DEBUG=true

# для сео
VITE_PUBLIC_URL=http://localhost:5173
```

Полный список переменных - в разделе [🌍 Переменные окружения](#env).

### 4. Запуск dev-сервера

```bash
npm run dev
```

по ссылке http://localhost:5173 - должно перекинуть на `/cabinet/dashboard`.

### 5. Проверка сборки

```bash
npm run build
npm run preview
```

Preview поднимается на http://localhost:4173.

### 6. Подключение к реальному бэкенду

1. Запустить бэкенд на `http://127.0.0.1:8000` (см. ветку бэкенда)
2. В `.env.local`:
    ```env
    VITE_ASSISTANT_MOCK=false
    VITE_ASSISTANT_URL=
    ```
3. Перезапустить dev-сервер (`Ctrl+C` -> `npm run dev`)
4. В DevTools -> Console при первом сообщении **не должно** быть варна `[assistant] MOCK mode active`

<a id="api"></a>
## 🔌 API-контракт

Фронтенд интегрирован с реальным бэкендом по трем основным направлениям:
1. **Дашборд:** `GET /api/companies` и `GET /api/companies/{id}/finances` (реальные данные).
2. **Подбор кредита:** `POST /api/companies/{id}/recommendations` (реальный скоринг).
3. **Чат:** `POST /assistant/*` (через гостевую сессию).

> [!NOTE]
> **Модуль заявок (applications), уведомлений и решений менеджера** работает на моках (подробнее в разделе "Mock-режим").

### Гостевая сессия (без авторизации)

```text
POST /assistant/guest-session
Content-Type: application/json
Body: {}

Response 201:
{
    "access_token": "eyJhbGciOi...",
    "token_type": "bearer"
}
```

Создаётся **один раз** за сессию, кэшируется в `sessionStorage`. При 401 - клиент автоматически пересоздаёт токен и **повторяет исходный запрос один раз** (recovery).

### Создание чата

```text
POST /assistant/chats
Authorization: Bearer <token>
Content-Type: application/json
Body: { "company_id": "cafe" }

Response 201:
{ "id": "uuid-chat" }
```

### Отправка сообщения

```text
POST /assistant/chats/{id}/messages
Authorization: Bearer <token>
Content-Type: application/json
Body: { "content": "Нужен кредит на оборудование" }
Timeout: 180 сек

Response 200:
{
    "assistant_message": {
        "content": "Задача - оборудование. Обычно подходит...",
        "payload": {
        "extracted": {
            "amount": 1500000,
            "term_months": 36,
            "purpose": "покупка оборудования"
        },
        "business": null,
        "decision": { "missing": ["тип оборудования"] },
        "recommendations": {
            "items": [
                {
                    "product": { "name": "Кредит на оборудование" },
                    "estimated_rate": 16.5,
                    "monthly_payment": 53500,
                    "reasons": ["Оборудование - залог, ставка ниже"],
                    "warnings": null
                }
            ]
        },
        "agent": "ml_model"
        }
    }
}
```

### Payload-схема `assistant_message.payload`

| Поле | Тип | Обязательно | Что это |
|---|---|:---:|---|
| `extracted.amount` | `number \| null` | ⬜ | Сумма кредита, извлечённая из диалога |
| `extracted.term_months` | `number \| null` | ⬜ | Срок, месяцев |
| `extracted.purpose` | `string \| null` | ⬜ | Цель: закупка / оборудование / кассовый разрыв / рефинансирование |
| `decision.missing` | `string[] \| null` | ⬜ | Чего не хватает для подбора |
| `recommendations.items` | `array \| null` | ⬜ | Рекомендованные продукты (до 3) |
| `recommendations.items[].product.name` | `string` | ⬜ | Название продукта |
| `recommendations.items[].estimated_rate` | `number \| null` | ⬜ | Ставка, % |
| `recommendations.items[].monthly_payment` | `number \| null` | ⬜ | Платёж, ₽ |
| `recommendations.items[].reasons` | `string[] \| null` | ⬜ | Почему подходит |
| `recommendations.items[].warnings` | `string[] \| null` | ⬜ | Ограничения |
| `agent` | `string` | ⬜ | `ml_model` / `mock` / `stub` |

> [!NOTE]
> Все поля опциональны. Если сервер не вернул `recommendations` - UI просто не показывает блок «Детали подбора». Значения **не заполняются примерными числами** на клиенте - это принципиальная позиция.

### Ошибки

| Код | `kind` | Что делает клиент |
|---|---|---|
| (нет ответа) | `network` | Показывает «Не удалось связаться с сервером», кнопка retry |
| timeout | `timeout` | «Сервер не успел ответить» |
| `401` / `403` | `auth` | **Recovery**: сбрасывает сессию, пересоздаёт токен, повторяет запрос 1 раз |
| `429` | `rate-limit` | «Слишком много запросов», разбирает `Retry-After` |
| `5xx` | `server` | «Ошибка сервера» |
| `4xx` (кроме 401/403/429) | `bad-request` | Показывает `detail` от сервера |

<a id="mock"></a>
## 🎭 Mock-режим

Включается `VITE_ASSISTANT_MOCK=true` в `.env.local`. Используется, когда бэкенда нет под рукой.

### Что работает в mock

- **Полностью интерактивный чат** - с задержкой 0.9–1.8 сек, имитирующей «размышление»
- **Сценарии по ключевым словам**: закупка, оборудование, кассовый разрыв, рефинансирование
- **`payload` с извлечёнными параметрами и рекомендациями** - как от настоящего сервера
- **Спец-команды** для тестирования error-handling:

| Команда в чате | Что эмулирует |
|---|---|
| `/mock:error` | Ошибку сети |
| `/mock:network` | Ошибку сети |
| `/mock:timeout` | Timeout (3 сек) |
| `/mock:401` | 401 Unauthorized |
| `/mock:429` | 429 Too Many Requests |
| `/mock:500` | 500 Internal Server Error |

### Что **не** работает в mock

- **Recovery на 401** - в mock нет `guest-session`, поэтому 401 сразу вылетает в UI. Recovery работает только в real-режиме.

<a id="architecture"></a>
## 🏗️ Структура проекта

```text
alfa-credit-portal/
├── public/                           # Статика (favicon, og-image, sitemap, robots)
├── scripts/                          # Скрипты генерации (sitemap)
├── tests/                            # E2E тесты Playwright (happy-path.spec.ts)
├── src/
│   ├── api/
│   │   ├── assistant.ts              # HTTP-клиент чата + recovery
│   │   ├── assistant.mock.ts         # Mock-сценарии чата
│   │   ├── errors.ts                 # ApiError + типы + isRetryable
│   │   └── http.ts                   # Axios instance (JWT, Idempotency-Key)
│   ├── app/
│   │   ├── App.vue                   # <RouterView />
│   │   ├── layouts/
│   │   │   └── DefaultLayout.vue     # Умная шапка (зависит от роли) + уведомления
│   │   └── router/
│   │       └── index.ts              # Роутинг с защитой по ролям (Guards)
│   ├── assets/
│   │   └── fonts/                    # Alfa Interface Sans + Styrene UI
│   ├── data/
│   │   ├── profiles.ts               # Мок-данные старых профилей
│   │   └── products.ts               # Каталог продуктов
│   ├── directives/
│   │   └── pressEffect.ts            # Плагин пружин нажатия кнопок
│   ├── features/
│   │   ├── application/
│   │   │   └── FileUpload.vue        # Drag-and-Drop загрузка файлов
│   │   ├── calculator/
│   │   │   └── LoanCalculator.vue    # Аннуитетный + дифференцированный
│   │   ├── chat/
│   │   │   ├── ChatDetails.vue       # Детали подбора (модалка)
│   │   │   └── ChatWindow.vue        # Полный UI чата
│   │   └── dashboard/
│   │       ├── ForecastChart.vue     # График прогноза
│   │       ├── KpiCard.vue           # Карточки с NumberFlow
│   │       ├── MonthlyChangesTable.vue
│   │       ├── OffersGrid.vue
│   │       ├── RevenueChart.vue      # График выручки
│   │       └── StrategiesSection.vue
│   ├── lib/
│   │   ├── calculations.ts           # Регрессия, скоринг, платежи
│   │   └── format.ts                 # Форматирование чисел
│   ├── pages/
│   │   ├── analyst/
│   │   │   └── AuditView.vue         # Журнал аудита
│   │   ├── auth/
│   │   │   └── LoginPage.vue         # Экран входа
│   │   ├── cabinet/
│   │   │   ├── ApplicationView.vue   # Карточка заявки клиента
│   │   │   ├── DashboardView.vue     # Дашборд с графиками
│   │   │   └── ProductsView.vue      # Подбор кредита + чат
│   │   ├── manager/
│   │   │   ├── DecisionModal.vue     # Модалка решения менеджера
│   │   │   ├── ManagerApplicationView.vue
│   │   │   └── QueueView.vue         # Очередь заявок
│   │   ├── not-found/
│   │   │   └── NotFoundPage.vue
│   │   └── shared/
│   │       └── RulesView.vue         # Правила скоринга
│   ├── seo/
│   │   ├── config.ts
│   │   ├── schemas.ts
│   │   ├── useJsonLd.ts
│   │   └── usePageMeta.ts
│   ├── stores/
│   │   ├── application.ts            # Заявки + Mock-логика
│   │   ├── auth.ts                   # JWT и роли
│   │   ├── cabinet.ts                # Старый стор профилей
│   │   ├── chat.ts                   # Стор чата
│   │   ├── company.ts                # Список компаний из API
│   │   ├── finances.ts               # Финансы из API с кешем
│   │   ├── notification.ts           # Уведомления
│   │   └── theme.ts                  # Темная/светлая тема
│   ├── styles/
│   │   ├── _base.scss
│   │   ├── _fonts.scss
│   │   ├── _mixins.scss
│   │   ├── _variables.scss
│   │   └── main.scss
│   ├── types/
│   │   ├── chat.ts
│   │   └── company.ts
│   ├── env.d.ts
│   └── main.ts
├── .env.example
├── .gitignore
├── .prettierrc.json
├── index.html
├── package.json
├── playwright.config.ts              # Конфиг E2E тестов
├── tsconfig.json
├── vite.config.ts
├── vitest.config.ts
├── ARCHITECTURE.md
├── BACKEND_TASKS.md                  # Задачи для бэкенд-разработчика
├── BACKLOG.md
├── OPERATIONS.md
└── README.md
```

### Слои (упрощённый FSD)

Проект использует **3-уровневую архитектуру** без жёсткой feature-sliced:

| Слой | Что внутри | Зависит от |
|---|---|---|
| **`pages/`** | Страницы (тонкий слой) | `features/`, `stores/`, `seo/` |
| **`features/`** | Фичи (компоненты + своя логика) | `lib/`, `stores/`, `types/` |
| **`data/`** + **`lib/`** + **`types/`** | Чистые данные, математика, типы | друг от друга, без UI |
| **`api/`** | HTTP-слой | `types/`, `lib/` |
| **`stores/`** | Глобальное состояние (Pinia) | `api/`, `data/`, `lib/` |
| **`seo/`** | Мета + JSON-LD | `@unhead/vue` |

Подробнее - в [ARCHITECTURE.md](./ARCHITECTURE.md).

<a id="seo"></a>
## 🔍 SEO

Проект - SPA, но с полноценным SEO-слоем:

### Мета-теги на каждом роуте

Через composable `usePageMeta()`:

```ts
usePageMeta({
    title: 'Финансовая сводка',
    description: 'Аналитика выручки и прибыли по 6 месяцам...',
    path: '/cabinet/dashboard',
})
```

Что ставится:
- `<title>`
- `<meta name="description">`
- `<meta name="robots">` - `noindex` в dev, `index` в prod
- `<link rel="canonical">`
- **Open Graph**: `og:type`, `og:title`, `og:description`, `og:url`, `og:image`, `og:locale`
- **Twitter Card**: `summary_large_image`

### JSON-LD

Структурированные данные по страницам:

| Страница | Схемы |
|---|---|
| `/cabinet/dashboard` | `Organization`, `WebSite`, `BreadcrumbList` |
| `/cabinet/products` | `BreadcrumbList`, `LoanOrCredit` |
| `/assistant` | `BreadcrumbList`, `Service` |

Валидируется через [validator.schema.org](https://validator.schema.org/).

### Sitemap + robots

Генерируются на `prebuild` скриптом `scripts/generate-sitemap.mjs` из `src/seo/config.ts` -> `SITEMAP_ROUTES`. Список роутов - **единый источник правды**: один раз поправил - обновилось везде.

### OG-изображение

`public/og-image.png` (1200×630). Используется VK, Telegram, Facebook, Twitter для превью ссылок.

### Ограничения (осознанные)

- **Не SSR**: `vite build` создаёт SPA, весь контент рендерится в JS. Googlebot и Яндекс-бот справляются, но для максимума можно добавить prerender через puppeteer (см. Roadmap).
- **Нет `hreflang`**: приложение только на русском.
- **`noindex` на dev**: все страницы получают `<meta name="robots" content="noindex, nofollow">` пока `import.meta.env.DEV === true`.

<a id="tests"></a>
## 🧪 Тестирование

```bash
npm test           # одноразовый прогон
npm run test:watch # watch-режим
npm run test:cov   # с покрытием
```

### Текущее покрытие

| Файл | Stmts | Branch | Funcs |
|---|---:|---:|---:|
| `lib/calculations.ts` | **99%** | 83% | 100% |
| `lib/format.ts` | **100%** | 100% | 100% |
| `stores/chat.ts` | **100%** | 93% | 100% |
| `api/errors.ts` | **92%** | 75% | 75% |

### Что **не** покрыто (осознанно)

- `api/assistant.ts` - интеграционный слой, требует мока axios + sessionStorage + AbortController. Тестируется E2E в будущем.
- `api/http.ts` - тестирование axios-инстанса бессмысленно.
- `stores/cabinet.ts` - три `computed` поверх уже покрытых `calculate*`. Сеттеры `setProfile` / `setStrategy` не представляют риска.

### Запуск отдельного файла

```bash
npx vitest run src/lib/calculations.test.ts
```

<a id="scripts"></a>
## 📦 Скрипты

| Команда | Что делает |
|---|---|
| `npm run dev` | Dev-сервер на `:5173` с HMR |
| `npm run build` | Type-check (`vue-tsc -b`) + prod-сборка в `dist/` |
| `npm run build:analyze` | Сборка + `dist/stats.html` (bundle-analyzer) |
| `npm run preview` | Preview prod-сборки на `:4173` |
| `npm test` | Vitest (одноразово) |
| `npm run test:watch` | Vitest в watch-режиме |
| `npm run test:cov` | Vitest с покрытием -> `coverage/index.html` |
| `npm run type-check` | `vue-tsc --noEmit` |
| `npm run sitemap` | Пересобрать `public/sitemap.xml` + `public/robots.txt` |
| `npm run og` | Пересобрать `public/og-image.png` (требует `sharp`) |

`prebuild` автоматически вызывает `sitemap` (и `og`, если установлен `sharp`).

<a id="env"></a>
## 🌍 Переменные окружения

| Переменная | Обязательна | По умолчанию | Что делает |
|---|:---:|---|---|
| `VITE_API_URL` | ⬜ | `/api` | Base URL для `/api/*` (Axios) |
| `VITE_ASSISTANT_URL` | ⬜ | `''` | Base URL для `/assistant/*`. Пустая строка -> относительные пути через proxy |
| `VITE_ASSISTANT_MOCK` | ⬜ | `false` | `true` - mock-режим (без бэкенда) |
| `VITE_ASSISTANT_DEBUG` | ⬜ | `false` | `true` - debug-логи в консоль |
| `VITE_PUBLIC_URL` | ✅ (prod) | `http://localhost:5173` | Публичный URL для canonical, OG, sitemap |

### Пример `.env.local`

```env
VITE_ASSISTANT_MOCK=true
VITE_ASSISTANT_DEBUG=true
VITE_PUBLIC_URL=http://localhost:5173
```

### `.env.example` (коммитится)

```env
VITE_API_URL=/api
VITE_ASSISTANT_URL=
VITE_ASSISTANT_MOCK=false
VITE_ASSISTANT_DEBUG=false
VITE_PUBLIC_URL=http://localhost:5173
```

> [!WARNING]
> Никогда не коммить `.env.local` и `.env.production`. `.gitignore` уже настроен, но проверять `git status` перед `git add .`.

<a id="done"></a>
## ✅ Что реализовано

### Инфраструктура
- [x] Vue 3.5 + TS strict + Vite 6
- [x] Pinia setup-stores
- [x] Vue Router 4.5 с lazy-loading
- [x] SCSS с дизайн-токенами Альфа-Банка
- [x] Шрифты Alfa Interface Sans + Styrene UI (self-hosted)
- [x] Prettier + `vue-tsc` type-check
- [x] Git-ready `.gitignore`

### Функциональность
- [x] **Дашборд**: реальные данные (`/finances`), графики (Chart.js), анимации цифр (NumberFlow).
- [x] **Продукты**: 6 предодобренных кредитных офферов с нагрузкой на прибыль, калькулятор (аннуитет + дифференцированный), интеграция «калькулятор -> чат»
- [x] **Ассистент**: лендинг + чат + калькулятор
- [x] **Чат**: восстановление после 401, retry, офлайн-детект, errorKind + hint, bottom-sheet «Детали подбора», авто-скролл, стрелка вниз со счётчиком новых, пружинная физика кнопок
- [x] **Смена компании** - пересоздаёт чат с правильным `company_id`
- [x] **Mock-режим** со сценариями + спец-команды для тестирования ошибок
- [x] **Кабинет Менеджера**: Очередь заявок, карточка риска, модалка принятия решения.
- [x] **Кабинет Аналитика**: Журнал аудита с проверкой хешей.
- [x] **Заявки**: Полный цикл E2E (создание -> отправка -> менеджер -> подписание -> выдача).
- [x] **Авторизация**: JWT-токены, защита роутов по ролям (`client`, `manager`, `analyst`).
- [x] **Дашборд**: реальные данные (`/finances`), графики (Chart.js), анимации цифр (NumberFlow).
- [x] **Подбор кредита**: интеграция с `/recommendations`, расчет нагрузки и профилей риска.
- [x] **Графики**: Радар (5 осей) и Торнадо (Было/Стало), синхронизированные с калькулятором.
- [x] **Загрузка документов**: Multipart-загрузка файлов и удаление.
- [x] **Уведомления**: Колокольчик с лентой событий и статусом прочтения.
- [x] **Интеграция с реальным API**: Axios-интерсепторы, обработка `Idempotency-Key`, `ETag`.

### Качество
- [x] Vitest: 52+ теста, 99% математики, 100% форматирования, 100% chat store
- [x] Разделение бандла: `vue-vendor`, `charts-vendor`, `http-vendor`, `unhead-vendor` + отдельные чанки страниц
- [x] Lazy-loading: `/assistant` не тянет chart.js
- [x] Debug-логи ассистента (opt-in)
- [x] Обработка всех типов ошибок API

### SEO
- [x] `usePageMeta` на всех страницах
- [x] JSON-LD (Organization, WebSite, BreadcrumbList, LoanOrCredit, Service)
- [x] `sitemap.xml` + `robots.txt` с генерацией на `prebuild`
- [x] OG-изображение 1200×630
- [x] Favicon
- [x] Canonical
- [x] `noindex` в dev
- [x] Fallback-мета в `index.html` для краулеров без JS

<a id="roadmap"></a>
## 🎯 План по улучшению

> [!IMPORTANT]
> Приоритеты могут пересматриваться. Список синхронизируется с ветками разработки.

### 🔴 Высокий приоритет
- [ ] **Prerender через puppeteer** - для идеального SEO без JS
- [ ] **E2E-тесты** (Playwright) на критические сценарии: чат, отправка калькулятора, recovery на 401
- [ ] **Realtime-обновление** - WebSocket/SSE для стриминга ответов ассистента (сейчас - полный ответ одним куском)
- [ ] **Auth-flow** - реальная авторизация вместо guest-session
- [ ] **Rate-limit на клиенте** - предотвратить спам отправки (сейчас только серверный)
- [ ] **`noindex`-политика** - вынести список приватных страниц в конфиг

### 🟡 Средний приоритет
- [ ] **i18n** - ru + en через `vue-i18n`
- [ ] **Тёмная тема** - через CSS-переменные + `prefers-color-scheme`
- [ ] **Sentry / мониторинг** - отлов реальных ошибок в продакшене
- [ ] **Web Vitals** - `web-vitals` + отчёт в аналитику
- [ ] **Skeleton-состояния** - при переходах между страницами
- [ ] **Offline-first** - SW через `vite-plugin-pwa`
- [ ] **CI/CD** - GitHub Actions: `type-check + test + build + prerender`

### 🟢 Низкий приоритет
- [ ] **Storybook** - изолированная разработка UI-компонентов
- [ ] **Visual regression** - скриншот-тесты
- [ ] **Dark mode toggle** - с сохранением в localStorage
- [ ] **PDF-экспорт** финансовой сводки
- [ ] **Голосовой ввод** в чате (Web Speech API)
- [ ] **Анимации переходов** между страницами (Lenis)

<a id="docs"></a>
## 📚 Документация

| Документ | О чём |
|---|---|
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Слои, потоки данных, соглашения, как добавить фичу |
| [OPERATIONS.md](./OPERATIONS.md) | Деплой, окружения, мониторинг, troubleshooting |

<a id="contacts"></a>
## 📬 Контакты

- **Разработчик**: _[Огородников Максим Витальевич]_, _[ученик второго курса РТУ МИРЭА, кафедра КиИБ]_
- **Email**: _[gamemomaxdok@gmail.com]_
- **Telegram**: _[@martinipoursongucci]_

---

_Последнее обновление: 2026-10-21_